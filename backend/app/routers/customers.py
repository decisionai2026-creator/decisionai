from __future__ import annotations

import pandas as pd
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, latest_run
from ..ml.segmentation import ORDER, PLAYBOOK
from ..models import Customer, CustomerSegment, User
from .inventory import _xlsx

router = APIRouter(prefix="/api/customers", tags=["customers"])


@router.get("")
def customers(segment: str | None = Query(None), limit: int = Query(25, ge=1, le=500),
              user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = latest_run(db, user.store_id)
    counts = dict(db.execute(select(CustomerSegment.segment, func.count()).where(CustomerSegment.run_id == run.id)
                             .group_by(CustomerSegment.segment)).all())
    spend = dict(db.execute(select(CustomerSegment.segment, func.sum(CustomerSegment.monetary_egp)).where(CustomerSegment.run_id == run.id)
                            .group_by(CustomerSegment.segment)).all())
    cond = [CustomerSegment.run_id == run.id]
    if segment:
        cond.append(CustomerSegment.segment == segment)
    rows = db.scalars(select(CustomerSegment).where(*cond).order_by(CustomerSegment.alert_high_value_lapsed.desc(),
                                                                    CustomerSegment.priority_egp.desc()).limit(limit)).all()
    channel = dict(db.execute(select(Customer.customer_id, Customer.preferred_channel).where(Customer.store_id == user.store_id)).all())
    lapsed = db.scalar(select(func.count()).select_from(CustomerSegment).where(CustomerSegment.run_id == run.id,
                                                                               CustomerSegment.alert_high_value_lapsed.is_(True)))
    return {
        "data_up_to": str(run.today), "total": sum(counts.values()), "high_value_lapsed": lapsed,
        "segments": [{"segment": s, "customers": counts.get(s, 0), "past_spend_egp": round(spend.get(s) or 0, 2),
                      "action": PLAYBOOK[s][0], "message": PLAYBOOK[s][1]} for s in ORDER],
        "contacts": [{"customer_id": r.customer_id, "segment": r.segment, "alert_high_value_lapsed": r.alert_high_value_lapsed,
                      "recency_days": r.recency_days, "frequency": r.frequency, "monetary_egp": r.monetary_egp,
                      "favourite_category": r.favourite_category, "action": r.action, "message": r.message,
                      "suggested_products": r.suggested_products, "preferred_channel": channel.get(r.customer_id, "")} for r in rows],
    }


@router.get("/export")
def export(user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = latest_run(db, user.store_id)
    df = pd.read_sql(select(CustomerSegment).where(CustomerSegment.run_id == run.id).order_by(CustomerSegment.priority_egp.desc()),
                     db.connection()).drop(columns=["id", "run_id"])
    return _xlsx({"Customers to contact": df}, f"decisionai_customers_{run.today}.xlsx")
