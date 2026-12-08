"""Profit leakage detector: where the shop is losing money and what to do about it."""
from __future__ import annotations

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, latest_run
from ..models import ProductRecommendation, User
from ..services.credit import summary as credit_summary
from ..services.data import products_frame, sales_frame
from ..services.leakage import detect

router = APIRouter(prefix="/api/leakage", tags=["profit leakage"])


@router.get("")
def leakage(days: int = Query(90, ge=7, le=365), user: User = Depends(current_user), db: Session = Depends(get_db)):
    sales = sales_frame(db, user.store_id)
    if sales.empty:
        raise HTTPException(status.HTTP_409_CONFLICT, "No sales yet. Upload your sales data first.")
    run = latest_run(db, user.store_id)
    recs = pd.read_sql(select(ProductRecommendation).where(ProductRecommendation.run_id == run.id), db.connection())
    book = credit_summary(db, user.store_id)
    late = {"overdue_egp": book["owed_to_you"]["overdue_egp"], "people_overdue": book["owed_to_you"]["people_overdue"],
            "items": [{"name": a["name"], "overdue_egp": a["overdue_egp"], "days_overdue": a["days_overdue"]}
                      for a in book["accounts"] if a["side"] == "receivable" and a["overdue_egp"] > 0.005]}
    return detect(sales, products_frame(db, user.store_id), recs, late, days)
