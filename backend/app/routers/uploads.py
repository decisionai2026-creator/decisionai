"""File uploads: sales exports (cleaned automatically) and master data (products, suppliers, stock, customers).
After an upload the AI pipeline runs in the background and the dashboard updates when it finishes."""
from __future__ import annotations

import io

import pandas as pd
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import db as dbmod
from ..config import settings
from ..db import get_db
from ..deps import require_roles
from ..ml.cleaning import CleaningError, clean_upload
from ..models import ModelRun, SalesLine, Upload, User
from ..services.data import import_master, import_sales, master_kind, products_frame
from ..services.runner import run_for_store

router = APIRouter(prefix="/api/uploads", tags=["uploads"])
UPLOADERS = require_roles("owner", "manager", "staff", "admin")
TEMPLATES = {
    "sales": "invoice_id,invoice_datetime,product_id,quantity,unit_price_egp,customer_id,channel,payment_method,governorate\n"
             "100001,2025-11-29 14:13:00,16219,4,15.50,17920,Website,Card,Giza\n",
    "products": "product_id,description,category,supplier_id,case_size,lead_time_days,unit_cost_egp,wholesale_price_egp,retail_price_egp,status\n"
                "16219,HOUSE SHAPE PENCIL SHARPENER,Stationery and paper,SUP03,24,40,3.32,15.50,25.00,Active\n",
    "suppliers": "supplier_id,supplier_name,city,supplier_type,lead_time_days,order_day\nSUP01,Delta Kitchenware Factory,10th of Ramadan City,Local manufacturer,10,Saturday\n",
    "stock": "snapshot_date,product_id,stock_on_hand,on_order_qty\n2025-11-30,16219,120,0\n",
    "customers": "customer_id,customer_type,governorate,preferred_channel\n17920,Online reseller,Giza,Website\n",
}


def upload_out(u: Upload) -> dict:
    return {"id": u.id, "file_name": u.file_name, "kind": u.kind, "detected_format": u.detected_format, "status": u.status,
            "lines": u.lines, "net_sales_egp": u.net_sales_egp, "report": u.report, "error": u.error, "created_at": str(u.created_at)}


def _background_run(store_id: int, upload_id: int | None) -> None:
    db = dbmod.SessionLocal()
    try:
        run = run_for_store(db, store_id, trigger="upload")
        if upload_id:
            up = db.get(Upload, upload_id)
            up.status = "analysed" if run.status == "done" else "failed"
            if run.status != "done":
                up.error = run.error
            db.commit()
    finally:
        db.close()


def _peek(content: bytes, name: str) -> pd.DataFrame | None:
    try:
        if name.lower().endswith((".xlsx", ".xlsm", ".xls")):
            return pd.read_excel(io.BytesIO(content), dtype=str)
        return pd.read_csv(io.StringIO(content.decode("utf-8-sig", errors="replace")), dtype=str, keep_default_na=False)
    except Exception:  # noqa: BLE001
        return None


@router.post("", status_code=201)
async def upload(background: BackgroundTasks, file: UploadFile = File(...), user: User = Depends(UPLOADERS),
                 db: Session = Depends(get_db)):
    content = await file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"The file is larger than {settings.max_upload_mb} MB.")
    name = file.filename or "upload"
    up = Upload(store_id=user.store_id, user_id=user.id, file_name=name)
    db.add(up)
    db.commit()
    peek = _peek(content, name)
    kind = master_kind(peek.columns) if peek is not None else None
    try:
        if kind:
            n = import_master(db, user.store_id, kind, peek)
            up.kind, up.detected_format, up.lines, up.status = kind, f"{kind} list", n, "saved"
            up.report = {"rows_saved": n}
        else:
            products = products_frame(db, user.store_id)
            if products.empty:
                raise CleaningError("Upload your product list first (Upload data > Templates > products).")
            clean, rep = clean_upload(content, name, products.set_index("product_id"))
            n = import_sales(db, user.store_id, up.id, clean, products)
            up.kind, up.detected_format, up.lines = "sales", rep.detected_format, n
            up.net_sales_egp, up.report, up.status = rep.net_sales_egp, rep.as_dict(), "processing"
        db.commit()
    except (CleaningError, KeyError, ValueError) as e:
        db.rollback()
        up = db.get(Upload, up.id)
        up.status, up.error = "failed", str(e)
        db.commit()
        raise HTTPException(422, str(e))
    has_sales = db.scalar(select(func.count()).select_from(SalesLine).where(SalesLine.store_id == user.store_id)) > 0
    if has_sales and (up.kind == "sales" or up.kind in ("products", "stock", "suppliers")):
        background.add_task(_background_run, user.store_id, up.id if up.kind == "sales" else None)
    return upload_out(up)


@router.get("")
def list_uploads(user: User = Depends(UPLOADERS), db: Session = Depends(get_db)):
    ups = db.scalars(select(Upload).where(Upload.store_id == user.store_id).order_by(Upload.id.desc()).limit(50)).all()
    running = db.scalars(select(ModelRun).where(ModelRun.store_id == user.store_id).order_by(ModelRun.id.desc()).limit(1)).first()
    return {"uploads": [upload_out(u) for u in ups], "analysis_status": running.status if running else "none"}


@router.get("/templates/{kind}", response_class=PlainTextResponse)
def template(kind: str):
    if kind not in TEMPLATES:
        raise HTTPException(404, "Unknown template.")
    return PlainTextResponse(TEMPLATES[kind], headers={"Content-Disposition": f'attachment; filename="decisionai_{kind}_template.csv"'})


@router.get("/{upload_id}")
def get_upload(upload_id: int, user: User = Depends(UPLOADERS), db: Session = Depends(get_db)):
    up = db.get(Upload, upload_id)
    if up is None or up.store_id != user.store_id:
        raise HTTPException(404, "Upload not found.")
    return upload_out(up)
