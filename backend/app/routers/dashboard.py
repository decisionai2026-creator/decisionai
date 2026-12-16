"""Overview and Sales screens."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, latest_run
from ..ml import calendar_eg as cal
from ..models import ForecastRow, ProductRecommendation, User

router = APIRouter(prefix="/api", tags=["dashboard"])
CARD_ORDER = ["Restock – urgent", "Restock", "Promote", "Discount – overstock", "Clear – dead stock"]


def store_series(db: Session, run_id: int) -> dict:
    rows = db.scalars(select(ForecastRow).where(ForecastRow.run_id == run_id, ForecastRow.level == "Store total")
                      .order_by(ForecastRow.week_end)).all()
    return {"history": [{"week_end": str(r.week_end), "units": r.units} for r in rows if r.kind == "history"],
            "forecast": [{"week_end": str(r.week_end), "units": r.units} for r in rows if r.kind == "forecast"],
            "model": next((r.model for r in rows if r.kind == "forecast"), "")}


@router.get("/overview")
def overview(user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = latest_run(db, user.store_id)
    k = run.info.get("kpis", {})
    acts = k.get("actions", {})
    urgent = db.scalars(select(ProductRecommendation).where(ProductRecommendation.run_id == run.id,
                        ProductRecommendation.action == "Restock – urgent").order_by(ProductRecommendation.priority_egp.desc()).limit(5)).all()
    events = cal.upcoming_events(run.today)        # live, so corrected season dates show at once
    watch = (run.info.get("rules") or {}).get("seasons") or ["Pre-Ramadan", "Back to school", "White Friday", "Pre-Eid al-Adha"]
    season = next((e for e in events if e["event"] in watch), None)          # the seasons that matter to this trade
    return {
        "data_up_to": str(run.today), "forecast_weeks": run.info.get("forecast_weeks", []),
        "kpis": {x: k.get(x) for x in ("period_label", "sales_ytd_egp", "sales_growth_pct", "units_growth_pct", "gross_margin_pct",
                                       "revenue_12m_egp", "stock_value_egp", "dead_stock_share_pct", "purchase_plan_egp",
                                       "products_to_order", "suppliers_to_order")},
        "actions": [{"action": a, **acts.get(a, {"products": 0, "order_value_egp": 0, "margin_at_risk_egp": 0, "cash_tied_egp": 0})}
                    for a in CARD_ORDER],
        "season_alert": season, "rising_categories": run.info.get("rising_categories", {}),
        "chart": store_series(db, run.id),
        "restock_urgent": [{"product_id": r.product_id, "description": r.description, "category": r.category,
                            "weeks_of_cover": r.weeks_of_cover, "lead_time_days": r.lead_time_days, "order_qty": r.order_qty,
                            "supplier_name": r.supplier_name, "order_day": r.order_day} for r in urgent],
    }


@router.get("/sales")
def sales_summary(user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = latest_run(db, user.store_id)
    k = run.info.get("kpis", {})
    return {"data_up_to": str(run.today), **{x: k.get(x) for x in (
        "period_label", "sales_ytd_egp", "sales_growth_pct", "units_growth_pct", "revenue_12m_egp", "gross_margin_pct",
        "monthly_sales", "sales_by_category", "sales_by_channel", "registered_sales_share_pct", "customers_12m", "invoices_12m")}}
