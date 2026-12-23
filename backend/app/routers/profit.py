"""Real profit per product, after every cost of selling it."""
from __future__ import annotations

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, require_roles
from ..models import Delivery, SalesLine, StoreCost, User
from ..services.data import products_frame, sales_frame, table_frame
from ..services.profit import FIELDS, calculate, clean_costs

router = APIRouter(prefix="/api/profit", tags=["real profit"])


def costs_of(db: Session, store_id: int) -> dict:
    row = db.get(StoreCost, store_id)
    return clean_costs(row.data if row else None)


@router.get("")
def profit(days: int = Query(90, ge=7, le=365), user: User = Depends(current_user), db: Session = Depends(get_db)):
    sales = sales_frame(db, user.store_id)
    if sales.empty:
        raise HTTPException(409, "No sales yet. Upload your sales data first.")
    extra = pd.DataFrame(db.execute(select(SalesLine.line_type, SalesLine.line_total_egp, SalesLine.invoice_datetime).where(
        SalesLine.store_id == user.store_id, SalesLine.line_type.in_(["shipping", "discount"]))).all(),
        columns=["line_type", "line_total_egp", "invoice_datetime"])
    return calculate(sales, products_frame(db, user.store_id), extra, table_frame(db, Delivery, user.store_id), costs_of(db, user.store_id), days)


@router.put("/costs")
def save_costs(body: dict[str, float], user: User = Depends(require_roles("owner", "manager", "admin")), db: Session = Depends(get_db)):
    for k, v in body.items():
        if k not in FIELDS:
            raise HTTPException(422, f"Unknown cost: {k}")
        if not 0 <= v <= FIELDS[k][0]:
            raise HTTPException(422, f"{FIELDS[k][1]}: enter a number from 0 to {FIELDS[k][0]:,}.")
    row = db.get(StoreCost, user.store_id)
    if row is None:
        db.add(row := StoreCost(store_id=user.store_id, data={}))
    row.data = {**(row.data or {}), **body}
    db.commit()
    return clean_costs(row.data)
