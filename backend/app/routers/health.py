"""Business health score for the Overview: a score out of 100 with the reasons behind it."""
from __future__ import annotations

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, latest_run
from ..models import ProductRecommendation, User
from ..services.credit import summary as credit_summary
from ..services.data import products_frame, sales_frame
from ..services.health import score
from ..services.leakage import detect

router = APIRouter(prefix="/api/health-score", tags=["health score"])


@router.get("")
def health_score(user: User = Depends(current_user), db: Session = Depends(get_db)):
    sales = sales_frame(db, user.store_id)
    if sales.empty:
        raise HTTPException(status.HTTP_409_CONFLICT, "No sales yet. Upload your sales data first.")
    run = latest_run(db, user.store_id, required=False)
    recs = (pd.read_sql(select(ProductRecommendation).where(ProductRecommendation.run_id == run.id), db.connection())
            if run else None)
    book = credit_summary(db, user.store_id)
    late = {"overdue_egp": book["owed_to_you"]["overdue_egp"], "people_overdue": book["owed_to_you"]["people_overdue"], "items": []}
    leak = detect(sales, products_frame(db, user.store_id), recs, late, 90)
    return score(sales, recs, leak, book)
