"""File uploads: sales exports (cleaned automatically) and master data (products, suppliers, stock, customers).
After an upload the AI pipeline runs in the background and the dashboard updates when it finishes."""
from __future__ import annotations

import hashlib
import json

import pandas as pd
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import db as dbmod
from ..config import settings
from ..db import get_db
from ..deps import require_roles
from ..ml.cleaning import CleaningError
from ..ml.flexible import MappingNeeded, clean_any, clean_generic, norm, prepare
from ..services.ai_reader import (MASTER_FIELDS, ai_enabled, ai_extract, ai_map_columns, ai_note, document_type,
                                  extracted_sales_frame, file_insights, pdf_tables)
from ..models import ColumnMapping, ModelRun, SalesLine, Upload, User
from ..services.data import (add_new_products, import_master, import_sales, master_kind, products_frame,
                             standardise_master_columns)
from ..services.runner import run_for_store
from ..services.undo import UndoError, backup_master, backup_sales
from ..services.undo import preview as undo_preview
from ..services.undo import undo as undo_upload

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
        up = db.get(Upload, upload_id) if upload_id else None
        if up is not None and up.status != "undone":     # undone while the analysis was running: keep it undone
            up.status = "analysed" if run.status == "done" else "failed"
            if run.status != "done":
                up.error = run.error
            db.commit()
    finally:
        db.close()


def _peek(content: bytes, name: str) -> pd.DataFrame | None:
    """Any file type or layout: find the header row and give master-data columns their template names."""
    try:
        df, _, _ = prepare(content, name)
    except Exception:  # noqa: BLE001
        return None
    df = standardise_master_columns(df)
    return df.astype(object).where(df.notna(), None)


def _parse_mapping(mapping: str | None) -> dict | None:
    if not mapping:
        return None
    try:
        m = json.loads(mapping)
    except json.JSONDecodeError as e:
        raise HTTPException(422, "The column match could not be read.") from e
    if not isinstance(m, dict):
        raise HTTPException(422, "The column match could not be read.")
    return {str(k): str(v) for k, v in m.items() if v}


def _remember_layout(db: Session, store_id: int, sig: str, name: str, roles: dict) -> None:
    old = db.scalar(select(ColumnMapping).where(ColumnMapping.store_id == store_id, ColumnMapping.signature == sig))
    if old is None:
        db.add(ColumnMapping(store_id=store_id, signature=sig, file_name=name, mapping=roles))
    else:
        old.mapping, old.file_name = roles, name


def _save_sales(db: Session, user: User, up: Upload, clean, rep, new) -> None:
    before = set(products_frame(db, user.store_id).product_id.astype(str))
    new_ids = [] if new is None or new.empty else [str(p)[:40] for p in new.product_id if str(p)[:40] not in before]
    backup_sales(db, user.store_id, up.id, clean, new_ids)         # so the upload can be undone
    added = add_new_products(db, user.store_id, new)
    products = products_frame(db, user.store_id)
    if added:
        rep.checks["new_products"] = added
    n = import_sales(db, user.store_id, up.id, clean, products)
    report = rep.as_dict()
    report["insights"] = file_insights(clean)
    note = ai_note({**report["insights"], "fixed": report["issues"], "new_products": added})
    if note:
        report["ai_note"] = note
    up.kind, up.detected_format, up.lines = "sales", rep.detected_format[:40], n
    up.net_sales_egp, up.report, up.status = rep.net_sales_egp, report, "processing"


def _save_master(db: Session, user: User, up: Upload, kind: str, df: pd.DataFrame, how: str, replace_all: bool = True,
                 extra: dict | None = None) -> None:
    backup_master(db, user.store_id, up.id, kind, df, replace_all)  # so the upload can be undone
    n = import_master(db, user.store_id, kind, df, replace_all=replace_all)
    up.kind, up.detected_format, up.lines, up.status = kind, how[:40], n, "saved"
    up.report = {"rows_saved": n, **(extra or {})}


def _photo_master(db: Session, store_id: int, kind: str, rows: list[dict]) -> tuple[pd.DataFrame, int]:
    """Products or stock read from a photo: give every row a product code (matched by name, or a new one)."""
    df = pd.DataFrame(rows).replace({"": None})
    known = products_frame(db, store_id)
    by_name = {norm(d): p for p, d in zip(known.product_id, known.description)}
    if "product_id" not in df:
        df["product_id"] = None
    skipped = 0
    ids = []
    for pid, desc in zip(df.product_id, df.get("description", pd.Series(None, index=df.index))):
        if pid not in (None, "") and str(pid) != "nan":
            ids.append(str(pid).strip())
        elif desc and norm(desc) in by_name:
            ids.append(by_name[norm(desc)])
        elif kind == "products" and desc:
            ids.append("N-" + hashlib.sha1(norm(desc).encode()).hexdigest()[:8].upper())
        else:
            ids.append(None)
            skipped += 1
    df["product_id"] = ids
    df = df[df.product_id.notna()]
    if kind == "products" and "description" in df:
        df["description"] = df.description.fillna(df.product_id)
    return df, skipped


@router.post("", status_code=201)
async def upload(background: BackgroundTasks, file: UploadFile = File(...), mapping: str | None = Form(None),
                 replace_id: int | None = Form(None), user: User = Depends(UPLOADERS), db: Session = Depends(get_db)):
    """Upload anything: Excel, CSV, a PDF report or a photo of a receipt, a sales notebook or a stock count.
    Known layouts and recognisable columns are read by rules; unclear columns, photos and scanned PDFs are read by the
    AI (when ANTHROPIC_API_KEY is set). Without the AI, an unclear spreadsheet comes back as 'needs_mapping' with the
    columns to match; send the same file again with `mapping` (JSON {role: column})."""
    content = await file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"The file is larger than {settings.max_upload_mb} MB.")
    name = file.filename or "upload"
    roles = _parse_mapping(mapping)
    if replace_id:                                  # the earlier "needs matching" record of the same file
        old = db.get(Upload, replace_id)
        if old is not None and old.store_id == user.store_id and old.status == "needs_mapping":
            db.delete(old)
    up = Upload(store_id=user.store_id, user_id=user.id, file_name=name)
    db.add(up)
    db.commit()
    try:
        doc = document_type(content)
        read_name = name
        if doc == "pdf":                            # a PDF exported from a system usually has real text tables
            grid = pdf_tables(content)
            if grid is not None:
                content, read_name, doc = grid.to_csv(index=False, header=False).encode(), name + ".csv", None
        products = products_frame(db, user.store_id)
        if doc:                                     # photo or scanned PDF: OCR + understanding by the AI
            ext = ai_extract(content, doc, name)
            how = "read by AI (" + ("PDF" if doc == "pdf" else "photo") + ")"
            if ext["kind"] == "sales":
                df, r, undated = extracted_sales_frame(ext["rows"])
                clean, rep, new = clean_generic(df, products.set_index("product_id"), name, r, label=how)
                if undated:
                    rep.issues["No date on the document: upload date used"] += undated
                rep.checks["ai_reader_note"] = ext.get("note", "")
                _save_sales(db, user, up, clean, rep, new)
            else:
                df, skipped = _photo_master(db, user.store_id, ext["kind"], ext["rows"])
                if df.empty:
                    raise CleaningError("The AI reader found no product codes or names it could use.")
                _save_master(db, user, up, ext["kind"], df, how, replace_all=False,
                             extra={"ai_reader_note": ext.get("note", ""), "rows_skipped": skipped})
        else:
            peek = None if roles else _peek(content, read_name)
            kind = master_kind(peek.columns) if peek is not None else None
            if kind:
                _save_master(db, user, up, kind, peek, f"{kind} list")
            else:
                saved = {m.signature: m.mapping for m in db.scalars(
                    select(ColumnMapping).where(ColumnMapping.store_id == user.store_id)).all()}
                try:
                    clean, rep, new, sig = clean_any(content, read_name, products.set_index("product_id"), mapping=roles, saved=saved)
                    if roles:
                        _remember_layout(db, user.store_id, sig, name, roles)
                    _save_sales(db, user, up, clean, rep, new)
                except MappingNeeded as e:
                    if roles or not ai_enabled():
                        raise
                    _ai_columns(db, user, up, content, read_name, name, products, e)
        db.commit()
    except MappingNeeded as e:
        db.rollback()
        up = db.get(Upload, up.id)
        up.kind, up.status, up.detected_format, up.report = "sales", "needs_mapping", "unknown layout", e.payload
        db.commit()
        return upload_out(up)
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


def _ai_columns(db: Session, user: User, up: Upload, content: bytes, read_name: str, name: str, products, need: MappingNeeded):
    """The rules were unsure: let the AI match the columns. If the AI is unsure too, ask the user with its guesses filled in."""
    p = need.payload
    ai = ai_map_columns(p["columns"], p["sample"])
    if ai["kind"] == "sales" and ai["confidence"] >= 0.6:
        try:
            clean, rep, new, sig = clean_any(content, read_name, products.set_index("product_id"), mapping=ai["mapping"],
                                             mapping_label="columns read by AI")
        except MappingNeeded:
            pass
        else:
            rep.checks["ai_reader_note"] = ai["note"]
            _remember_layout(db, user.store_id, sig, name, ai["mapping"])
            _save_sales(db, user, up, clean, rep, new)
            return
    elif ai["kind"] in MASTER_FIELDS and ai["confidence"] >= 0.6:
        df, _, _ = prepare(content, read_name)
        df = df.rename(columns={col: field for field, col in ai["mapping"].items()})
        need_cols = {"products": {"product_id", "description"}, "stock": {"product_id", "stock_on_hand"},
                     "suppliers": {"supplier_id", "supplier_name"}, "customers": {"customer_id", "customer_type"}}[ai["kind"]]
        if need_cols <= set(df.columns):
            _save_master(db, user, up, ai["kind"], df.astype(object).where(df.notna(), None), f"{ai['kind']} list (read by AI)",
                         extra={"ai_reader_note": ai["note"]})
            return
    p["guesses"] = {**p["guesses"], **{k: v for k, v in ai["mapping"].items() if k in p["guesses"] or k in
                                       [r["role"] for r in p["roles"]]}}
    p["ai_note"] = ai["note"]
    raise MappingNeeded(p)


@router.get("")
def list_uploads(user: User = Depends(UPLOADERS), db: Session = Depends(get_db)):
    ups = db.scalars(select(Upload).where(Upload.store_id == user.store_id).order_by(Upload.id.desc()).limit(50)).all()
    running = db.scalars(select(ModelRun).where(ModelRun.store_id == user.store_id).order_by(ModelRun.id.desc()).limit(1)).first()
    return {"uploads": [upload_out(u) for u in ups], "analysis_status": running.status if running else "none"}


@router.get("/mappings")
def list_mappings(user: User = Depends(UPLOADERS), db: Session = Depends(get_db)):
    """File layouts this store matched before."""
    rows = db.scalars(select(ColumnMapping).where(ColumnMapping.store_id == user.store_id).order_by(ColumnMapping.id.desc())).all()
    return {"mappings": [{"id": m.id, "file_name": m.file_name, "mapping": m.mapping, "created_at": str(m.created_at)} for m in rows]}


@router.delete("/mappings/{mapping_id}", status_code=204)
def delete_mapping(mapping_id: int, user: User = Depends(UPLOADERS), db: Session = Depends(get_db)):
    m = db.get(ColumnMapping, mapping_id)
    if m is None or m.store_id != user.store_id:
        raise HTTPException(404, "Saved layout not found.")
    db.delete(m)
    db.commit()


@router.get("/templates/{kind}", response_class=PlainTextResponse)
def template(kind: str):
    if kind not in TEMPLATES:
        raise HTTPException(404, "Unknown template.")
    return PlainTextResponse(TEMPLATES[kind], headers={"Content-Disposition": f'attachment; filename="decisionai_{kind}_template.csv"'})


def _own_upload(db: Session, user: User, upload_id: int) -> Upload:
    up = db.get(Upload, upload_id)
    if up is None or up.store_id != user.store_id:
        raise HTTPException(404, "Upload not found.")
    if user.role == "staff" and up.user_id != user.id:
        raise HTTPException(403, "Staff can only undo their own uploads.")
    return up


@router.get("/{upload_id}/undo")
def undo_check(upload_id: int, user: User = Depends(UPLOADERS), db: Session = Depends(get_db)):
    """What undoing this upload would remove and put back (shown before asking the user to confirm)."""
    return undo_preview(db, _own_upload(db, user, upload_id))


class UndoIn(BaseModel):
    confirm: bool = False


@router.post("/{upload_id}/undo")
def undo(upload_id: int, body: UndoIn, background: BackgroundTasks, user: User = Depends(UPLOADERS),
         db: Session = Depends(get_db)):
    """Undo an upload: remove what it added and restore what it replaced. Needs confirm=true."""
    if not body.confirm:
        raise HTTPException(400, "Confirm the undo first.")
    up = _own_upload(db, user, upload_id)
    kind = up.kind
    try:
        result = undo_upload(db, up)
    except UndoError as e:
        raise HTTPException(409, str(e)) from e
    has_sales = db.scalar(select(func.count()).select_from(SalesLine).where(SalesLine.store_id == user.store_id)) > 0
    if not result.get("deleted_record") and has_sales and kind in ("sales", "products", "stock", "suppliers"):
        background.add_task(_background_run, user.store_id, None)     # the plan is worked out again without the file
    return {"undone": True, **result}


@router.get("/{upload_id}")
def get_upload(upload_id: int, user: User = Depends(UPLOADERS), db: Session = Depends(get_db)):
    up = db.get(Upload, upload_id)
    if up is None or up.store_id != user.store_id:
        raise HTTPException(404, "Upload not found.")
    return upload_out(up)
