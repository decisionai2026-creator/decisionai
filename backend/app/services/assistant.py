"""AI assistant. Answers questions about the store from the latest analysis.

With ANTHROPIC_API_KEY set, a Claude model writes the answer from a compact summary of the store's own data
(it is told to use only those numbers). Without a key, or if the call fails, built-in answers cover the most
common questions, in Arabic or English. Either way the answer lists the data it came from.
"""
from __future__ import annotations

import json
import logging

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..ml import calendar_eg as cal
from ..models import CustomerSegment, ModelRun, ProductRecommendation, PurchasePlanRow, Store
from .answers import _fmt_egp, _rule_answer, is_arabic  # noqa: F401

log = logging.getLogger(__name__)


def build_context(db: Session, run: ModelRun) -> dict:
    recs = lambda action, n: db.scalars(select(ProductRecommendation).where(ProductRecommendation.run_id == run.id,
                                        ProductRecommendation.action == action).order_by(ProductRecommendation.priority_egp.desc()).limit(n)).all()
    plan = db.scalars(select(PurchasePlanRow).where(PurchasePlanRow.run_id == run.id).order_by(PurchasePlanRow.order_value_egp.desc())).all()
    lapsed = db.scalars(select(CustomerSegment).where(CustomerSegment.run_id == run.id, CustomerSegment.alert_high_value_lapsed.is_(True))
                        .order_by(CustomerSegment.monetary_egp.desc())).all()
    seg_rows = db.execute(select(CustomerSegment.segment, CustomerSegment.id).where(CustomerSegment.run_id == run.id)).all()
    segs: dict[str, int] = {}
    for s, _ in seg_rows:
        segs[s] = segs.get(s, 0) + 1
    k = run.info.get("kpis", {})
    item = lambda r: {"product_id": r.product_id, "name": r.description.title(), "category": r.category, "reason": r.reason,
                      "order_qty": r.order_qty, "supplier": r.supplier_name, "order_day": r.order_day,
                      "weeks_of_cover": None if r.weeks_of_cover is None else round(r.weeks_of_cover, 1),
                      "cash_tied_egp": r.cash_tied_egp, "discount_pct": r.suggested_discount_pct}
    return {
        "data_up_to": str(run.today), "kpis": {x: k.get(x) for x in ("period_label", "sales_ytd_egp", "sales_growth_pct", "units_growth_pct",
                                                                    "gross_margin_pct", "stock_value_egp", "dead_stock_share_pct")},
        "actions": k.get("actions", {}),
        "purchase_plan": [{"supplier": p.supplier_name, "order_date": str(p.order_date), "products": p.products, "urgent": p.urgent,
                           "order_value_egp": round(p.order_value_egp)} for p in plan],
        "restock_urgent_top": [item(r) for r in recs("Restock – urgent", 5)],
        "discount_top": [item(r) for r in recs("Discount – overstock", 5)],
        "dead_stock_top": [item(r) for r in recs("Clear – dead stock", 5)],
        "promote_top": [item(r) for r in recs("Promote", 5)],
        "rising_categories_pct": run.info.get("rising_categories", {}),
        "upcoming_events": cal.upcoming_events(run.today)[:5],
        "segments": segs,
        "high_value_lapsed_customers": [{"customer_id": c.customer_id, "days_since_order": c.recency_days, "spend_egp": round(c.monetary_egp),
                                         "favourite_category": c.favourite_category} for c in lapsed[:5]],
        "model_accuracy": run.backtest,
        "market_impact": _market_impact(db, run, k),
    }


def _market_impact(db: Session, run: ModelRun, kpis: dict) -> dict:
    """The market changes and what they mean for this shop's type (services/business_impact.py)."""
    from . import business_impact, market_data
    try:
        store = db.get(Store, run.store_id)
        imp = business_impact.impact(store.business_type if store else None, market_data.payload(db), kpis)
        return {"business_type": imp["profile"]["business_type"], "profile": {k: imp["profile"][k] for k in
                ("usd", "fuel", "gold", "capped", "wait", "credit", "lag_weeks")}, "effects": [i["en"] for i in imp["items"]]}
    except Exception:  # noqa: BLE001 - the assistant works without it
        log.exception("market impact for the assistant")
        return {}


def _llm_answer(q: str, ctx: dict) -> str | None:
    if not settings.anthropic_api_key:
        return None
    system = ("You are the Decisionai assistant for an Egyptian retail SME. Answer the manager's question using ONLY the JSON "
              "data provided. Never invent numbers. Be short and practical (2-4 sentences), give the concrete action, and "
              "mention the numbers behind it. For questions about the dollar, gold, fuel, inflation or interest rates, use "
              "market_impact, which already says what the changes mean for this kind of shop. Answer in the same language as the question; for Arabic use simple Egyptian Arabic.")
    try:
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=30,
                       headers={"x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                       json={"model": settings.anthropic_model, "max_tokens": 500, "system": system,
                             "messages": [{"role": "user", "content": f"Store data:\n{json.dumps(ctx, default=str)}\n\nQuestion: {q}"}]})
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json().get("content", [])).strip() or None
    except Exception:  # noqa: BLE001 - fall back to built-in answers
        log.exception("assistant LLM call failed")
        return None


def answer(db: Session, run: ModelRun, question: str) -> dict:
    ctx = build_context(db, run)
    text, source = _rule_answer(question, ctx)
    llm = _llm_answer(question, ctx)
    return {"answer": llm or text, "sources": source or "Latest Decisionai analysis", "engine": "claude" if llm else "built-in",
            "data_up_to": ctx["data_up_to"]}
