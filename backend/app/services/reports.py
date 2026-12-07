"""Weekly, monthly and annual sales reports.

A report covers one calendar period:
  * week  - Saturday to Friday (the same weeks the forecasts use)
  * month - a calendar month
  * year  - a calendar year
It compares the period with the one before and with the same period last year. When the period is still running
(the data stops before it ends), both comparisons use the same number of days, so a half-finished month is never
compared with a whole one. Highlights are returned as message keys with values, so the website shows them in
Arabic or English.
"""
from __future__ import annotations

import pandas as pd

PERIODS = ("week", "month", "year")
DAYS_EN = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def period_start(period: str, day) -> pd.Timestamp:
    d = pd.Timestamp(day).normalize()
    if period == "week":
        return d - pd.Timedelta(days=(d.weekday() - 5) % 7)       # back to Saturday
    if period == "month":
        return d.replace(day=1)
    return d.replace(month=1, day=1)


def period_end(period: str, start: pd.Timestamp) -> pd.Timestamp:
    """Last day of the period (inclusive)."""
    if period == "week":
        return start + pd.Timedelta(days=6)
    if period == "month":
        return start + pd.offsets.MonthEnd(0)
    return start.replace(month=12, day=31)


def shift(period: str, start: pd.Timestamp, n: int) -> pd.Timestamp:
    if period == "week":
        return start + pd.Timedelta(weeks=n)
    if period == "month":
        return start + pd.DateOffset(months=n)
    return start + pd.DateOffset(years=n)


def label(period: str, start: pd.Timestamp) -> dict:
    end = period_end(period, start)
    if period == "week":
        return {"en": f"{start:%-d %b} – {end:%-d %b %Y}", "start": start.date().isoformat(), "end": end.date().isoformat()}
    if period == "month":
        return {"en": f"{start:%B %Y}", "start": start.date().isoformat(), "end": end.date().isoformat()}
    return {"en": f"{start:%Y}", "start": start.date().isoformat(), "end": end.date().isoformat()}


def _pct(a: float, b: float) -> float | None:
    return round((a / b - 1) * 100, 1) if b else None


def _slice(s: pd.DataFrame, start: pd.Timestamp, last_day: pd.Timestamp) -> pd.DataFrame:
    return s[(s.invoice_datetime >= start) & (s.invoice_datetime < last_day + pd.Timedelta(days=1))]


def _totals(p: pd.DataFrame, first_seen: pd.Series) -> dict:
    sales = float(p.line_total_egp.sum())
    cost = float((p.quantity * p.unit_cost_egp).sum())
    orders = int(p.invoice_id.nunique())
    registered = p[p.customer_id.str.len() > 0]
    customers = registered.customer_id.unique()
    start = p.invoice_datetime.min() if len(p) else None
    new = int(sum(1 for c in customers if start is not None and first_seen.get(c) is not None and first_seen[c] >= start.normalize()))
    returns = max(0.0, float(-p.loc[p.line_total_egp < 0, "line_total_egp"].sum())) + 0.0
    return {"sales_egp": round(sales, 2), "orders": orders, "units": int(p.loc[p.quantity > 0, "quantity"].sum()),
            "avg_order_egp": round(sales / orders, 2) if orders else None, "gross_profit_egp": round(sales - cost, 2),
            "gross_margin_pct": round((sales - cost) / sales * 100, 1) if sales else None,
            "customers": int(len(customers)), "new_customers": new, "returns_egp": round(returns, 2)}


def available_periods(sales: pd.DataFrame, period: str, limit: int = 60) -> list[dict]:
    if sales.empty:
        return []
    first, last = period_start(period, sales.invoice_datetime.min()), period_start(period, sales.invoice_datetime.max())
    out, cur = [], last
    while cur >= first and len(out) < limit:
        out.append(label(period, cur))
        cur = shift(period, cur, -1)
    return out


def build_report(sales: pd.DataFrame, products: pd.DataFrame | None, period: str, start=None) -> dict:
    """The report for the period that contains `start`. Without a start: the last complete week or month, or the year so far."""
    if period not in PERIODS:
        raise ValueError("period must be week, month or year")
    s = sales.copy()
    s["invoice_datetime"] = pd.to_datetime(s.invoice_datetime)
    s["customer_id"] = s.customer_id.fillna("").astype(str)
    if s.empty:
        return {"period": period, "empty": True, "periods": []}
    data_up_to = s.invoice_datetime.max().normalize()
    first_day = s.invoice_datetime.min().normalize()
    if start is not None:
        p_start = period_start(period, start)
    else:   # the last complete week or month; the year so far
        p_start = period_start(period, data_up_to)
        if period != "year" and period_end(period, p_start) > data_up_to and shift(period, p_start, -1) >= period_start(period, first_day):
            p_start = shift(period, p_start, -1)
    p_end = period_end(period, p_start)
    last_day = min(p_end, data_up_to)
    partial = p_end > data_up_to
    covered = max(0, (last_day - p_start).days)                # days after the start that have data

    first_seen = s[s.customer_id.str.len() > 0].groupby("customer_id").invoice_datetime.min().dt.normalize()
    cur = _slice(s, p_start, last_day)
    prev_start, ly_start = shift(period, p_start, -1), shift(period, p_start, -{"week": 52, "month": 12, "year": 1}[period])
    prev_last = min(period_end(period, prev_start), prev_start + pd.Timedelta(days=covered))
    ly_last = min(period_end(period, ly_start), ly_start + pd.Timedelta(days=covered))
    prev, ly = _slice(s, prev_start, prev_last), _slice(s, ly_start, ly_last)
    t, tp, tl = _totals(cur, first_seen), _totals(prev, first_seen), _totals(ly, first_seen)
    have_prev = prev_start >= period_start(period, first_day)
    have_ly = period != "year" and ly_start >= period_start(period, first_day)   # for a year, the previous period is last year

    # breakdown: days for a week or month, months for a year
    if period == "year":
        idx = pd.date_range(p_start, p_end, freq="MS")
        by = cur.set_index("invoice_datetime").line_total_egp.resample("MS").sum().reindex(idx, fill_value=0)
        breakdown = [{"date": d.date().isoformat(), "key": d.strftime("%Y-%m"), "sales_egp": round(float(v), 2),
                      "future": bool(d > data_up_to)} for d, v in by.items()]
    else:
        idx = pd.date_range(p_start, p_end, freq="D")
        by = cur.set_index("invoice_datetime").line_total_egp.resample("D").sum().reindex(idx, fill_value=0)
        breakdown = [{"date": d.date().isoformat(), "key": d.date().isoformat(), "sales_egp": round(float(v), 2),
                      "future": bool(d > data_up_to)} for d, v in by.items()]

    names = {} if products is None or products.empty else products.set_index("product_id").description.to_dict()
    tp_rows = (cur.groupby("product_id").agg(sales_egp=("line_total_egp", "sum"), units=("quantity", "sum"))
               .sort_values("sales_egp", ascending=False).head(10))
    top_products = [{"product_id": str(i), "description": names.get(i, str(i)), "sales_egp": round(float(r.sales_egp), 2),
                     "units": int(r.units)} for i, r in tp_rows.iterrows()]
    cat_now = cur.groupby("category").line_total_egp.sum()
    cat_prev = prev.groupby("category").line_total_egp.sum()
    by_category = [{"category": str(c), "sales_egp": round(float(v), 2),
                    "change_pct": _pct(float(v), float(cat_prev.get(c, 0))) if have_prev else None}
                   for c, v in cat_now.sort_values(ascending=False).items()]
    by_channel = [{"channel": str(c), "sales_egp": round(float(v), 2)}
                  for c, v in cur.groupby("channel").line_total_egp.sum().sort_values(ascending=False).items() if str(c)]
    by_payment = [{"method": str(c), "sales_egp": round(float(v), 2)}
                  for c, v in cur.groupby("payment_method").line_total_egp.sum().sort_values(ascending=False).items() if str(c)]

    # highlights (message keys + values; the website translates them)
    hl: list[dict] = []
    word = {"week": "week", "month": "month", "year": "year"}[period]
    if have_prev and tp["sales_egp"]:
        ch = _pct(t["sales_egp"], tp["sales_egp"])
        if ch is not None:
            hl.append({"key": f"sales_{'up' if ch >= 0 else 'down'}_{word}", "values": {"pct": abs(ch)}})
    if have_ly and tl["sales_egp"]:
        ch = _pct(t["sales_egp"], tl["sales_egp"])
        if ch is not None:
            hl.append({"key": f"ly_{'up' if ch >= 0 else 'down'}", "values": {"pct": abs(ch)}})
    if top_products:
        hl.append({"key": "top_product", "values": {"name": top_products[0]["description"], "egp": top_products[0]["sales_egp"]}})
    if by_category:
        grow = [c for c in by_category if c["change_pct"] is not None and c["sales_egp"] > 0]
        if grow:
            best = max(grow, key=lambda c: c["change_pct"])
            if best["change_pct"] > 0:
                hl.append({"key": "fastest_category", "values": {"name": best["category"], "pct": best["change_pct"]}})
    real = [b for b in breakdown if not b["future"] and b["sales_egp"] > 0]
    if real:
        best = max(real, key=lambda b: b["sales_egp"])
        if period == "year":
            hl.append({"key": "best_month", "values": {"month": best["key"], "egp": best["sales_egp"]}})
        else:
            hl.append({"key": "best_day", "values": {"date": best["date"],
                                                      "weekday": DAYS_EN[pd.Timestamp(best["date"]).weekday()], "egp": best["sales_egp"]}})
    if t["new_customers"]:
        hl.append({"key": "new_customers", "values": {"n": t["new_customers"]}})
    if t["returns_egp"] > 0 and t["sales_egp"] > 0 and t["returns_egp"] / (t["sales_egp"] + t["returns_egp"]) > 0.03:
        hl.append({"key": "returns", "values": {"egp": t["returns_egp"]}})

    nxt = shift(period, p_start, 1)
    return {
        "period": period, "empty": False, "data_up_to": data_up_to.date().isoformat(),
        "start": p_start.date().isoformat(), "end": p_end.date().isoformat(), "label": label(period, p_start)["en"], "partial": bool(partial), "days_covered": covered + 1,
        "previous_start": prev_start.date().isoformat() if prev_start >= period_start(period, first_day) else None,
        "next_start": nxt.date().isoformat() if nxt <= data_up_to else None,
        "totals": t,
        "previous": tp if have_prev else None, "last_year": tl if have_ly else None,
        "change_pct": {k: _pct(t[k] or 0, tp[k] or 0) for k in ("sales_egp", "orders", "units", "avg_order_egp", "gross_profit_egp", "customers")}
        if have_prev else None,
        "last_year_change_pct": {k: _pct(t[k] or 0, tl[k] or 0) for k in ("sales_egp", "orders", "gross_profit_egp")} if have_ly else None,
        "breakdown": breakdown, "top_products": top_products, "by_category": by_category, "by_channel": by_channel,
        "by_payment": by_payment, "highlights": hl, "periods": available_periods(s, period),
    }


def report_sheets(r: dict) -> dict[str, pd.DataFrame]:
    """The report as Excel sheets."""
    t = r["totals"]
    rows = [("Sales (EGP)", t["sales_egp"], "sales_egp"), ("Orders", t["orders"], "orders"), ("Units sold", t["units"], "units"),
            ("Average order (EGP)", t["avg_order_egp"], "avg_order_egp"), ("Gross profit (EGP)", t["gross_profit_egp"], "gross_profit_egp"),
            ("Gross margin (%)", t["gross_margin_pct"], None), ("Customers", t["customers"], "customers"),
            ("New customers", t["new_customers"], None), ("Returns (EGP)", t["returns_egp"], None)]
    ch, ly = r.get("change_pct") or {}, r.get("last_year_change_pct") or {}
    summary = pd.DataFrame([{"Measure": n, "This period": v, "Change vs previous period (%)": ch.get(k) if k else None,
                             "Change vs last year (%)": ly.get(k) if k else None} for n, v, k in rows])
    head = pd.DataFrame([{"Measure": "Report", "This period": f"{r['period'].title()}ly report: {r['label']}"},
                         {"Measure": "Dates", "This period": f"{r['start']} to {r['end']}" + (" (so far)" if r["partial"] else "")},
                         {"Measure": "Data up to", "This period": r["data_up_to"]}])
    when = "Month" if r["period"] == "year" else "Date"
    return {
        "Summary": pd.concat([head, summary], ignore_index=True),
        "By month" if r["period"] == "year" else "By day": pd.DataFrame(
            [{when: b["key"], "Sales (EGP)": b["sales_egp"]} for b in r["breakdown"] if not b["future"]]),
        "Top products": pd.DataFrame([{"Product ID": p["product_id"], "Product": p["description"], "Units": p["units"],
                                       "Sales (EGP)": p["sales_egp"]} for p in r["top_products"]]),
        "Categories": pd.DataFrame([{"Category": c["category"], "Sales (EGP)": c["sales_egp"],
                                     "Change vs previous period (%)": c["change_pct"]} for c in r["by_category"]]),
        "Channels": pd.DataFrame([{"Channel": c["channel"], "Sales (EGP)": c["sales_egp"]} for c in r["by_channel"]]),
    }
