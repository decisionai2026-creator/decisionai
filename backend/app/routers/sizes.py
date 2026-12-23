"""Sizes and colours: how many of each size to buy, and when to start the end-of-season sale."""
from __future__ import annotations

from datetime import date

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, latest_run
from ..ml.whatif import price_sensitivity
from ..models import ProductRecommendation, ProductVariant, Stock, Store, User
from ..services.business_impact import GROUP_OF
from ..services.data import products_frame, sales_frame, table_frame
from ..services.sizes import analyse

router = APIRouter(prefix="/api/sizes", tags=["sizes and colours"])


def sizes_of(db: Session, store_id: int, run, sales: pd.DataFrame, season_end: date | None = None) -> dict:
    p = ProductRecommendation
    recs = pd.read_sql(select(p.product_id, p.order_qty, p.on_order_qty).where(p.run_id == run.id), db.connection())
    return analyse(sales, products_frame(db, store_id), table_frame(db, ProductVariant, store_id), table_frame(db, Stock, store_id), recs,
                   price_sensitivity(sales), run.today, season_end, seasonal=GROUP_OF.get(db.get(Store, store_id).business_type) == "Fashion")


@router.get("")
def sizes(season_end: date | None = None, q: str = "", page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
          user: User = Depends(current_user), db: Session = Depends(get_db)):
    sales = sales_frame(db, user.store_id)
    if sales.empty:
        raise HTTPException(409, "No sales yet. Upload your sales data first.")
    run = latest_run(db, user.store_id)
    if season_end is not None and season_end <= run.today:
        raise HTTPException(422, "Choose a season end after the last day of your data.")
    r = sizes_of(db, user.store_id, run, sales, season_end)
    rows = [s for s in r["styles"] if q.strip().lower() in f"{s['style']} {s['category']}".lower()]
    return {**r, "styles": rows[(page - 1) * page_size:page * page_size], "total": len(rows), "page": page, "page_size": page_size}
