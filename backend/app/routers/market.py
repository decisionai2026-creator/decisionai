"""Market data for every shop: dollar, gold, EGX 30, fuel, inflation and interest rates (services/market_data.py)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, latest_run
from ..models import Store, User
from ..services import business_impact, market_data

router = APIRouter(prefix="/api/market", tags=["market"])


@router.get("")
def market(_: User = Depends(current_user), db: Session = Depends(get_db)):
    """Latest value of each indicator, its date, where it came from and its change."""
    return market_data.payload(db)


@router.get("/impact")
def impact(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """What the latest market changes mean for this shop, from its business type and its own numbers."""
    store = db.get(Store, user.store_id)
    run = latest_run(db, user.store_id, required=False)
    kpis = run.info.get("kpis", {}) if run else {}
    return business_impact.impact(store.business_type if store else None, market_data.payload(db), kpis)
