"""Market data for every shop: dollar, gold, EGX 30, fuel, inflation and interest rates (services/market_data.py)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..models import User
from ..services import market_data

router = APIRouter(prefix="/api/market", tags=["market"])


@router.get("")
def market(_: User = Depends(current_user), db: Session = Depends(get_db)):
    """Latest value of each indicator, its date, where it came from and its change."""
    return market_data.payload(db)
