"""'What if' simulator data: every product's expected sales, stock, cost and price from the latest analysis, and how
strongly each category reacts to price. The website does the arithmetic as the sliders move, so it answers at once."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, latest_run
from ..ml.whatif import DEFAULT_E, price_sensitivity
from ..models import ProductRecommendation, User
from ..services.data import sales_frame

router = APIRouter(prefix="/api/whatif", tags=["what-if"])
_cache: dict[tuple[int, int], dict] = {}
COLS = ["product_id", "description", "category", "abc", "fc_4w", "fc_13w", "price_egp", "cost_egp", "stock", "on_order", "case_size"]


def build(db: Session, store_id: int, run) -> dict:
    recs = db.scalars(select(ProductRecommendation).where(ProductRecommendation.run_id == run.id)).all()
    sens = price_sensitivity(sales_frame(db, store_id))
    cats = sorted({r.category for r in recs})
    rows = [[r.product_id, r.description, r.category, r.abc, round(r.fc_4w, 2), round(r.fc_13w, 2),
             round(r.wholesale_price_egp, 2), round(r.unit_cost_egp, 2), round(r.stock_on_hand, 1), round(r.on_order_qty, 1),
             int(r.case_size or 1)] for r in recs if r.fc_13w > 0 or r.stock_on_hand > 0]
    return {"run_id": run.id, "today": run.today.isoformat() if run.today else None,
            "cols": COLS, "products": rows,
            "categories": [{"name": c, **sens.get(c, {"elasticity": DEFAULT_E, "source": "typical", "observations": 0})} for c in cats]}


@router.get("/data")
def data(user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = latest_run(db, user.store_id)
    key = (user.store_id, run.id)
    if key not in _cache:
        if len(_cache) > 50:
            _cache.clear()
        _cache[key] = build(db, user.store_id, run)
    return _cache[key]
