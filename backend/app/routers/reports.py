"""Weekly, monthly and annual sales reports, on screen and as Excel."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user
from ..models import Product, User
from ..services.data import sales_frame, table_frame
from ..services.reports import PERIODS, build_report, report_sheets
from .inventory import _xlsx

router = APIRouter(prefix="/api/reports", tags=["reports"])


def _report(db: Session, user: User, period: str, start: date | None) -> dict:
    if period not in PERIODS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Period must be week, month or year.")
    sales = sales_frame(db, user.store_id)
    if sales.empty:
        raise HTTPException(status.HTTP_409_CONFLICT, "No sales yet. Upload your sales data to see reports.")
    return build_report(sales, table_frame(db, Product, user.store_id), period, start)


@router.get("")
def get_report(period: str = Query("month"), start: date | None = None, user: User = Depends(current_user),
               db: Session = Depends(get_db)):
    return _report(db, user, period, start)


@router.get("/export")
def export_report(period: str = Query("month"), start: date | None = None, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    r = _report(db, user, period, start)
    return _xlsx(report_sheets(r), f"decisionai_{r['period']}ly_report_{r['start']}.xlsx")
