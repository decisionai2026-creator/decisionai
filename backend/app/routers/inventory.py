from __future__ import annotations

import io

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, latest_run
from ..models import ProductRecommendation, PurchasePlanRow, User

router = APIRouter(prefix="/api/inventory", tags=["inventory"])
ACTION_SLUGS = {"urgent": "Restock – urgent", "restock": "Restock", "promote": "Promote", "discount": "Discount – overstock",
                "clear": "Clear – dead stock", "none": "No action"}
COLUMNS = ["product_id", "description", "category", "abc", "action", "reason", "stock_on_hand", "on_order_qty", "fc_4w", "fc_13w",
           "weeks_of_cover", "lead_time_days", "safety_stock", "reorder_point", "order_qty", "case_size", "order_value_egp",
           "supplier_id", "supplier_name", "order_day", "lost_units_if_ignored", "margin_at_risk_egp", "excess_units",
           "cash_tied_egp", "suggested_discount_pct", "wholesale_price_egp", "discounted_price_egp", "unit_cost_egp"]


def _row(r: ProductRecommendation) -> dict:
    return {c: getattr(r, c) for c in COLUMNS}


def _xlsx(sheets: dict[str, pd.DataFrame], name: str) -> StreamingResponse:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="openpyxl") as w:
        for sheet, df in sheets.items():
            df.to_excel(w, sheet_name=sheet[:31], index=False)
    buf.seek(0)
    return StreamingResponse(buf, media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{name}"'})


@router.get("/actions")
def actions(action: str = Query("urgent"), q: str = Query(""), page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200),
            user: User = Depends(current_user), db: Session = Depends(get_db)):
    if action not in ACTION_SLUGS:
        raise HTTPException(422, f"action must be one of {', '.join(ACTION_SLUGS)}")
    run = latest_run(db, user.store_id)
    counts = dict(db.execute(select(ProductRecommendation.action, func.count()).where(ProductRecommendation.run_id == run.id)
                             .group_by(ProductRecommendation.action)).all())
    cond = [ProductRecommendation.run_id == run.id, ProductRecommendation.action == ACTION_SLUGS[action]]
    if q:
        like = f"%{q.strip()}%"
        cond.append(or_(ProductRecommendation.description.ilike(like), ProductRecommendation.product_id.ilike(like),
                        ProductRecommendation.category.ilike(like)))
    total = db.scalar(select(func.count()).select_from(ProductRecommendation).where(*cond))
    rows = db.scalars(select(ProductRecommendation).where(*cond).order_by(ProductRecommendation.priority_egp.desc())
                      .offset((page - 1) * page_size).limit(page_size)).all()
    tips = {}
    for slug in ("discount", "clear", "promote"):
        t = db.scalars(select(ProductRecommendation).where(ProductRecommendation.run_id == run.id,
                       ProductRecommendation.action == ACTION_SLUGS[slug]).order_by(ProductRecommendation.priority_egp.desc()).limit(1)).first()
        tips[slug] = _row(t) if t else None
    return {"data_up_to": str(run.today), "action": action,
            "counts": {slug: counts.get(name, 0) for slug, name in ACTION_SLUGS.items()},
            "total": total, "page": page, "page_size": page_size, "items": [_row(r) for r in rows], "highlights": tips}


@router.get("/purchase-plan")
def purchase_plan(user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = latest_run(db, user.store_id)
    plan = db.scalars(select(PurchasePlanRow).where(PurchasePlanRow.run_id == run.id).order_by(PurchasePlanRow.order_date)).all()
    owed = _owed_to_suppliers(db, user.store_id)
    return {"data_up_to": str(run.today), "total_egp": round(sum(p.order_value_egp for p in plan), 2),
            "suppliers": [{**{c.key: (str(getattr(p, c.key)) if c.key in ("order_date", "expected_delivery") else getattr(p, c.key))
                              for c in PurchasePlanRow.__table__.columns if c.key not in ("id", "run_id")},
                           "owed_egp": owed.get(p.supplier_id, {}).get("balance_egp", 0),
                           "owed_overdue_egp": owed.get(p.supplier_id, {}).get("overdue_egp", 0)} for p in plan]}


def _owed_to_suppliers(db: Session, store_id: int) -> dict[str, dict]:
    """What the shop still owes each supplier in the credit book (You owe side)."""
    from datetime import date
    from ..models import CreditAccount, CreditEntry
    from ..services.credit import account_status
    accs = db.scalars(select(CreditAccount).where(CreditAccount.store_id == store_id, CreditAccount.side == "payable",
                                                  CreditAccount.supplier_id != "", CreditAccount.archived.is_(False))).all()
    out: dict[str, dict] = {}
    for a in accs:
        st = account_status(db.scalars(select(CreditEntry).where(CreditEntry.account_id == a.id)).all(), date.today())
        cur = out.setdefault(a.supplier_id, {"balance_egp": 0.0, "overdue_egp": 0.0})
        cur["balance_egp"] = round(cur["balance_egp"] + st["balance_egp"], 2)
        cur["overdue_egp"] = round(cur["overdue_egp"] + st["overdue_egp"], 2)
    return out


@router.get("/purchase-plan/export")
def export_plan(user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = latest_run(db, user.store_id)
    plan = pd.read_sql(select(PurchasePlanRow).where(PurchasePlanRow.run_id == run.id), db.connection()).drop(columns=["id", "run_id"])
    lines = pd.read_sql(select(ProductRecommendation).where(ProductRecommendation.run_id == run.id, ProductRecommendation.order_qty > 0)
                        .order_by(ProductRecommendation.supplier_name, ProductRecommendation.priority_egp.desc()), db.connection())
    return _xlsx({"Purchase plan": plan, "Order lines": lines[COLUMNS]}, f"decisionai_purchase_plan_{run.today}.xlsx")


@router.get("/export")
def export_actions(user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = latest_run(db, user.store_id)
    df = pd.read_sql(select(ProductRecommendation).where(ProductRecommendation.run_id == run.id)
                     .order_by(ProductRecommendation.priority_egp.desc()), db.connection())
    return _xlsx({"Recommendations": df[COLUMNS]}, f"decisionai_recommendations_{run.today}.xlsx")
