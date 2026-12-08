"""Business health score: one number out of 100 for how the shop is doing, with the reasons behind it.

Six parts, each scored 0–100 from the shop's own data, then weighted:
  sales trend 20 · profit margin 20 · stock health 20 · money leaks 15 · returning customers 15 · collections 10.
A part the shop has no data for (no costs, no registered customers, nothing on credit) is left out and the
others are re-weighted, so a shop is never marked down for something it does not track.
Each part says what it measured, why it scored that way and what to do next (the text keys are translated
in the app).
"""
from __future__ import annotations

import pandas as pd

WEIGHTS = {"sales_trend": 20, "margin": 20, "stock": 20, "leaks": 15, "customers": 15, "collections": 10}
LINKS = {"sales_trend": "/reports", "margin": "/whatif", "stock": "/inventory", "leaks": "/leaks",
         "customers": "/customers", "collections": "/credit"}


def _scale(v: float, lo: float, hi: float) -> float:
    """lo or less scores 0, hi or more scores 100, straight line between."""
    if hi == lo:
        return 100.0
    return float(min(100.0, max(0.0, (v - lo) / (hi - lo) * 100)))


def _level(score: float) -> str:
    return "strong" if score >= 80 else "good" if score >= 60 else "attention" if score >= 40 else "risk"


def _part(key: str, score: float | None, value, **facts) -> dict:
    if score is None:
        return {"key": key, "score": None, "level": "none", "value": value, "weight": WEIGHTS[key], "link": LINKS[key], **facts}
    s = round(score)
    return {"key": key, "score": s, "level": _level(s), "value": value, "weight": WEIGHTS[key], "link": LINKS[key], **facts}


def sales_trend(s: pd.DataFrame, end: pd.Timestamp) -> dict:
    """Last 90 days against the same 90 days a year earlier (or the 90 days before, for a shop with under a year)."""
    cur = s[(s.invoice_datetime > end - pd.Timedelta(days=90))].line_total_egp.sum()
    if s.invoice_datetime.min() <= end - pd.Timedelta(days=455):
        base = s[(s.invoice_datetime > end - pd.Timedelta(days=455)) & (s.invoice_datetime <= end - pd.Timedelta(days=365))]
        compare = "last_year"
    else:
        base = s[(s.invoice_datetime > end - pd.Timedelta(days=180)) & (s.invoice_datetime <= end - pd.Timedelta(days=90))]
        compare = "previous"
    prev = float(base.line_total_egp.sum())
    if prev <= 0 or s.invoice_datetime.min() > end - pd.Timedelta(days=150):
        return _part("sales_trend", None, None, reason="too_short")
    g = (cur / prev - 1) * 100
    # -20% or worse scores 0, flat scores 60, +15% or better scores 100
    score = _scale(g, -20, 0) * 0.6 if g < 0 else 60 + _scale(g, 0, 15) * 0.4
    return _part("sales_trend", score, round(float(g), 1), compare=compare, reason="up" if g >= 3 else "flat" if g > -3 else "down")


def margin(s: pd.DataFrame, end: pd.Timestamp) -> dict:
    last = s[s.invoice_datetime > end - pd.Timedelta(days=365)]
    rev = float(last.line_total_egp.sum())
    with_cost = last[last.unit_cost_egp.fillna(0) > 0]
    if rev <= 0 or with_cost.line_total_egp.sum() < 0.5 * rev:      # costs missing for most of the sales
        return _part("margin", None, None, reason="no_costs")
    r = float(with_cost.line_total_egp.sum())
    m = (r - float((with_cost.quantity * with_cost.unit_cost_egp).sum())) / r * 100
    return _part("margin", _scale(m, 0, 30), round(m, 1), reason="healthy" if m >= 25 else "thin" if m >= 10 else "low")


def stock(recs: pd.DataFrame | None) -> dict:
    """Products running out, plus cash sitting in stock that does not sell."""
    if recs is None or recs.empty:
        return _part("stock", None, None, reason="no_analysis")
    active = recs[(recs.fc_13w > 0) | (recs.stock_on_hand > 0)]
    if active.empty:
        return _part("stock", None, None, reason="no_analysis")
    urgent = int((active.action == "Restock – urgent").sum())
    urgent_share = urgent / len(active) * 100
    value = float((active.stock_on_hand.clip(lower=0) * active.unit_cost_egp).sum())
    slow = active[active.action.isin(["Clear – dead stock", "Discount – overstock"])]
    slow_share = float(slow.cash_tied_egp.sum()) / value * 100 if value > 0 else 0.0
    # 0% running out scores 100 down to 0 at 25%; no slow cash 100 down to 0 at 40% of stock value
    score = 0.5 * (100 - _scale(urgent_share, 0, 25)) + 0.5 * (100 - _scale(slow_share, 0, 40))
    reason = "running_out" if urgent_share >= 8 and urgent_share * 1.6 >= slow_share else "slow_cash" if slow_share >= 15 else "balanced"
    return _part("stock", score, round(urgent_share, 1), urgent=urgent, products=int(len(active)),
                 slow_share_pct=round(slow_share, 1), slow_cash_egp=round(float(slow.cash_tied_egp.sum()), 2), reason=reason)


def leaks(leak: dict | None) -> dict:
    if not leak or leak.get("sales_egp", 0) <= 0:
        return _part("leaks", None, None, reason="no_sales")
    p = float(leak["lost_pct_of_sales"])
    top = next((lk["key"] for lk in leak["leaks"] if lk["kind"] == "lost"), None)
    return _part("leaks", 100 - _scale(p, 0, 8), round(p, 2), lost_egp=leak["lost_egp"], top=top,
                 reason="small" if p < 1.5 else "some" if p < 4 else "large")


def customers(s: pd.DataFrame, end: pd.Timestamp) -> dict:
    """Of the registered customers who bought in the last 12 months, how many bought more than once."""
    last = s[(s.invoice_datetime > end - pd.Timedelta(days=365)) & (s.quantity > 0)]
    reg = last[last.customer_id.astype(str).str.strip().replace({"nan": "", "None": ""}).str.len() > 0]
    if reg.customer_id.nunique() < 20:
        return _part("customers", None, None, reason="few_registered")
    visits = reg.groupby("customer_id").invoice_id.nunique()
    rep = float((visits > 1).mean() * 100)
    return _part("customers", _scale(rep, 5, 40), round(rep, 1), customers=int(len(visits)),
                 reason="loyal" if rep >= 30 else "some" if rep >= 15 else "few")


def collections(book: dict | None) -> dict:
    side = (book or {}).get("owed_to_you") or {}
    owed = float(side.get("total_egp", 0) or 0)
    if owed <= 0:
        return _part("collections", None, None, reason="nothing_owed")
    late = float(side.get("overdue_egp", 0) or 0)
    p = late / owed * 100
    return _part("collections", 100 - _scale(p, 0, 50), round(p, 1), owed_egp=round(owed, 2), overdue_egp=round(late, 2),
                 people_overdue=int(side.get("people_overdue", 0) or 0), reason="on_time" if p < 10 else "some_late" if p < 30 else "late")


def score(sales: pd.DataFrame, recs: pd.DataFrame | None, leak: dict | None, book: dict | None) -> dict:
    s = sales.copy()
    s["invoice_datetime"] = pd.to_datetime(s.invoice_datetime)
    end = s.invoice_datetime.max()
    parts = [sales_trend(s, end), margin(s, end), stock(recs), leaks(leak), customers(s, end), collections(book)]
    used = [p for p in parts if p["score"] is not None]
    if not used:
        return {"score": None, "level": "none", "as_of": end.date().isoformat(), "parts": parts, "strongest": None, "weakest": None}
    w = sum(p["weight"] for p in used)
    total = round(sum(p["score"] * p["weight"] for p in used) / w)
    ranked = sorted(used, key=lambda p: p["score"])
    return {"score": total, "level": _level(total), "as_of": end.date().isoformat(), "parts": parts,
            "parts_used": len(used), "strongest": ranked[-1]["key"], "weakest": ranked[0]["key"] if ranked[0]["score"] < 80 else None}
