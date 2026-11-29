"""Headline numbers for the Overview and Sales screens, computed once per pipeline run."""
from __future__ import annotations

import pandas as pd


def _pct(a: float, b: float) -> float | None:
    return round((a / b - 1) * 100, 1) if b else None


def compute_kpis(sales: pd.DataFrame, products: pd.DataFrame, stock: pd.DataFrame, recs: pd.DataFrame,
                 plan: pd.DataFrame, today) -> dict:
    today = pd.Timestamp(today).normalize()
    s = sales.copy()
    s["cost"] = s.quantity * s.unit_cost_egp
    ytd_start = pd.Timestamp(year=today.year, month=1, day=1)
    cur = s[(s.invoice_datetime >= ytd_start) & (s.invoice_datetime < today + pd.Timedelta(days=1))]
    prev = s[(s.invoice_datetime >= ytd_start - pd.DateOffset(years=1)) & (s.invoice_datetime < today - pd.DateOffset(years=1) + pd.Timedelta(days=1))]
    last12 = s[s.invoice_datetime > today - pd.Timedelta(days=365)]
    rev12, cost12 = float(last12.line_total_egp.sum()), float(last12.cost.sum())

    cost = products.set_index("product_id").unit_cost_egp
    st = stock.copy()
    st["value"] = st.stock_on_hand * st.product_id.map(cost).fillna(0)
    stock_value = float(st.value.sum())
    acts = recs.groupby("action").agg(products=("product_id", "size"), order_value_egp=("order_value_egp", "sum"),
                                      margin_at_risk_egp=("margin_at_risk_egp", "sum"), cash_tied_egp=("cash_tied_egp", "sum"))
    dead_cash = float(acts.cash_tied_egp.get("Clear – dead stock", 0.0))

    monthly = (s.set_index("invoice_datetime").line_total_egp.resample("MS").sum().iloc[-24:])
    by_cat = last12.groupby("category").line_total_egp.sum().sort_values(ascending=False)
    by_channel = last12.groupby("channel").line_total_egp.sum().sort_values(ascending=False)
    registered = last12.customer_id.astype(str).str.len() > 0
    return {
        "today": today.date().isoformat(),
        "period_label": f"Jan–{today.strftime('%b')} {today.year}",
        "sales_ytd_egp": round(float(cur.line_total_egp.sum()), 2),
        "sales_growth_pct": _pct(cur.line_total_egp.sum(), prev.line_total_egp.sum()),
        "units_growth_pct": _pct(cur.loc[cur.quantity < 500, "quantity"].sum(), prev.loc[prev.quantity < 500, "quantity"].sum()),
        "revenue_12m_egp": round(rev12, 2),
        "gross_margin_pct": round((rev12 - cost12) / rev12 * 100, 1) if rev12 else None,
        "stock_value_egp": round(stock_value, 2),
        "dead_stock_share_pct": round(dead_cash / stock_value * 100, 1) if stock_value else None,
        "purchase_plan_egp": round(float(plan.order_value_egp.sum()), 2) if len(plan) else 0.0,
        "products_to_order": int((recs.order_qty > 0).sum()),
        "suppliers_to_order": int(len(plan)),
        "actions": {a: {k: round(float(v), 2) for k, v in row.items()} for a, row in acts.iterrows()},
        "monthly_sales": [{"month": d.strftime("%Y-%m"), "sales_egp": round(float(v), 2)} for d, v in monthly.items()],
        "sales_by_category": [{"category": c, "sales_egp": round(float(v), 2)} for c, v in by_cat.items()],
        "sales_by_channel": [{"channel": c, "sales_egp": round(float(v), 2)} for c, v in by_channel.items()],
        "registered_sales_share_pct": round(float(last12[registered].line_total_egp.sum() / rev12 * 100), 1) if rev12 else None,
        "products": int(len(products)), "customers_12m": int(last12.loc[registered, "customer_id"].nunique()),
        "invoices_12m": int(last12.invoice_id.nunique()),
    }
