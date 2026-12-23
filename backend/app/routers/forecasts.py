from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, latest_run
from ..ml import calendar_eg as cal
from ..models import ForecastRow, User
from ..services.proof import summary

router = APIRouter(prefix="/api/forecasts", tags=["forecasts"])


@router.get("/proof")
def proof(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The forecast tested on the shop's own last 13 weeks, which the models did not see."""
    return summary(latest_run(db, user.store_id).info.get("proof"))


@router.get("")
def forecasts(series: str = Query("Store total"), user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = latest_run(db, user.store_id)
    rows = db.scalars(select(ForecastRow).where(ForecastRow.run_id == run.id).order_by(ForecastRow.week_end)).all()
    cats = sorted({r.series for r in rows if r.level == "Categories"})
    chosen = [r for r in rows if r.series == series and r.level in ("Categories", "Store total")]
    table = []
    for c in cats:
        hist = [r.units for r in rows if r.series == c and r.kind == "history"][-13:]
        fut = [r.units for r in rows if r.series == c and r.kind == "forecast"]
        last, nxt = sum(hist), sum(fut)
        table.append({"category": c, "last_13_weeks": round(last), "next_13_weeks": round(nxt),
                      "change_pct": round((nxt / last - 1) * 100, 1) if last else None,
                      "model": next((r.model for r in rows if r.series == c and r.kind == "forecast"), "")})
    table.sort(key=lambda t: -t["next_13_weeks"])
    accuracy = {b["level"]: b for b in run.backtest}
    level = "Store total" if series == "Store total" else "Categories"
    return {
        "data_up_to": str(run.today), "series": series, "series_options": ["Store total", *cats],
        "history": [{"week_end": str(r.week_end), "units": r.units} for r in chosen if r.kind == "history"],
        "forecast": [{"week_end": str(r.week_end), "units": r.units} for r in chosen if r.kind == "forecast"],
        "model": run.models.get(level, ""), "accuracy": accuracy.get(level), "by_category": table,
        "top_products": [{"series": s, "next_13_weeks": round(sum(r.units for r in rows if r.series == s and r.kind == "forecast"))}
                         for s in sorted({r.series for r in rows if r.level == "Top products"})],
        "upcoming_events": cal.upcoming_events(run.today),
    }
