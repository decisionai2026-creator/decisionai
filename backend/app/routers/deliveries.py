"""Deliveries: refused cash-on-delivery orders, their cost, and which waiting orders to call first."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user, require_roles
from ..models import Delivery, User
from ..services.connect.sync import forget_refused
from ..services.data import products_frame, table_frame
from ..services.deliveries import analyse, read_file, template
from .profit import costs_of
from .uploads import _background_run

router = APIRouter(prefix="/api/deliveries", tags=["deliveries"])


@router.get("")
def deliveries(days: int = Query(180, ge=30, le=730), user: User = Depends(current_user), db: Session = Depends(get_db)):
    p = products_frame(db, user.store_id)
    return analyse(table_frame(db, Delivery, user.store_id), dict(zip(p.product_id, p.description)), costs_of(db, user.store_id), days)


@router.get("/template", response_class=PlainTextResponse)
def delivery_template():
    return PlainTextResponse(template(), headers={"Content-Disposition": 'attachment; filename="decisionai_deliveries_template.csv"'})


@router.post("", status_code=201)
async def upload(background: BackgroundTasks, file: UploadFile = File(...), user: User = Depends(require_roles("owner", "manager", "staff", "admin")),
                 db: Session = Depends(get_db)):
    """The courier's export (Bosta, Aramex or any other): how each order ended. It wins over what the online store says."""
    content = await file.read()
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"The file is larger than {settings.max_upload_mb} MB.")
    try:
        rows, report = read_file(content, file.filename or "deliveries")
    except (ValueError, KeyError) as e:
        raise HTTPException(422, str(e)) from e
    for r in rows:
        old = db.get(Delivery, (user.store_id, r["order_id"]))
        if old is not None:                 # keep what the store knows and the courier does not
            if r["status"] == "pending" and old.status != "pending":
                continue
            r = {**r, "items": r["items"] or old.items, "customer_id": r["customer_id"] or old.customer_id, "order_date": old.order_date,
                 "governorate": r["governorate"] or old.governorate, "value_egp": r["value_egp"] or old.value_egp}
        db.merge(Delivery(store_id=user.store_id, **r))
    removed = forget_refused(db, user.store_id, [r["order_id"] for r in rows if r["status"] == "refused"])
    db.commit()
    if removed:
        background.add_task(_background_run, user.store_id, None)      # refused orders are no longer counted as sales
    return report
