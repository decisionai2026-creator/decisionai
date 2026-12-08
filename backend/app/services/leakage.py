"""Profit leakage detector: where the shop is losing money, in EGP, with what to do about each leak.

Two kinds of leak:
  * money already lost in the period (sold below cost, discounts far below the usual price, returns), and
  * money at risk now (profit lost if urgent products run out, cash stuck in dead and overstocked stock,
    customer payments that are late).
Every amount is calculated from the shop's own sales lines, the latest analysis and the credit book.
"""
from __future__ import annotations

import pandas as pd

DEEP = 0.80           # a sale at under 80% of the product's usual (median) price is a deep discount
RETURN_RATE = 0.05    # products where more than 5% of the units come back


def _top(df: pd.DataFrame, n: int = 5) -> list[dict]:
    return df.head(n).round(2).to_dict("records")


def detect(sales: pd.DataFrame, products: pd.DataFrame | None, recs: pd.DataFrame | None, late_payments: dict | None,
           days: int = 90) -> dict:
    s = sales.copy()
    s["invoice_datetime"] = pd.to_datetime(s.invoice_datetime)
    end = s.invoice_datetime.max()
    start = end - pd.Timedelta(days=days)
    w = s[s.invoice_datetime > start]
    names = {} if products is None or products.empty else products.set_index("product_id").description.to_dict()
    name = lambda pid: names.get(pid, str(pid))
    sale = w[(w.quantity > 0) & (w.line_total_egp > 0)].copy()
    sale["price"] = sale.line_total_egp / sale.quantity
    leaks = []

    # 1. sold below cost
    cost = sale.unit_cost_egp.fillna(0) if "unit_cost_egp" in sale else pd.Series(0, index=sale.index)
    below = sale[(cost > 0) & (sale.price < cost)].copy()
    below["loss"] = (cost[below.index] - below.price) * below.quantity
    g = (below.groupby("product_id").agg(units=("quantity", "sum"), loss_egp=("loss", "sum"), avg_price=("price", "mean"))
         .sort_values("loss_egp", ascending=False).reset_index())
    g["cost"] = g.product_id.map(below.groupby("product_id").unit_cost_egp.mean())
    g["product"] = g.product_id.map(name)
    leaks.append({"key": "below_cost", "kind": "lost", "amount_egp": round(float(below.loss.sum()), 2), "count": int(len(below)),
                  "products": int(len(g)), "link": "/inventory",
                  "items": _top(g[["product_id", "product", "units", "avg_price", "cost", "loss_egp"]])})

    # 2. deep discounts compared with the product's usual price
    usual = sale.groupby("product_id").price.transform("median")
    deep = sale[(sale.price < DEEP * usual) & ~sale.index.isin(below.index)].copy()     # below-cost sales are counted above
    deep["lost"] = (usual[deep.index] - deep.price) * deep.quantity
    deep["usual"] = usual[deep.index]
    g = (deep.groupby("product_id").agg(units=("quantity", "sum"), lost_egp=("lost", "sum"), avg_price=("price", "mean"),
                                        usual_price=("usual", "mean")).sort_values("lost_egp", ascending=False).reset_index())
    g["product"] = g.product_id.map(name)
    leaks.append({"key": "deep_discounts", "kind": "lost", "amount_egp": round(float(deep.lost.sum()), 2), "count": int(len(deep)),
                  "products": int(len(g)), "link": "/whatif",
                  "items": _top(g[["product_id", "product", "units", "avg_price", "usual_price", "lost_egp"]])})

    # 3. returns
    ret = w[w.quantity < 0]
    sold_units = sale.groupby("product_id").quantity.sum()
    ru = (-ret.groupby("product_id").quantity.sum())
    rv = (-ret.groupby("product_id").line_total_egp.sum())
    g = pd.DataFrame({"returned_units": ru, "value_egp": rv}).fillna(0)
    g["rate_pct"] = (g.returned_units / sold_units.reindex(g.index).fillna(0).replace(0, pd.NA) * 100).astype(float).fillna(100)
    g = g.sort_values("value_egp", ascending=False).reset_index().rename(columns={"index": "product_id"})
    g["product"] = g.product_id.map(name)
    leaks.append({"key": "returns", "kind": "lost", "amount_egp": round(float(rv.sum()), 2), "count": int(len(ret)),
                  "products": int((g.rate_pct > RETURN_RATE * 100).sum()), "link": "/sales",
                  "items": _top(g[["product_id", "product", "returned_units", "rate_pct", "value_egp"]])})

    # 4–5. from the latest analysis: profit lost if urgent products run out; cash stuck in slow stock
    if recs is not None and not recs.empty:
        urgent = recs[recs.action == "Restock – urgent"].sort_values("margin_at_risk_egp", ascending=False)
        leaks.append({"key": "stockouts", "kind": "risk", "amount_egp": round(float(urgent.margin_at_risk_egp.sum()), 2),
                      "count": int(len(urgent)), "products": int(len(urgent)), "link": "/inventory",
                      "items": _top(urgent.assign(product=urgent.description)[["product_id", "product", "stock_on_hand", "order_qty", "margin_at_risk_egp"]])})
        slow = recs[recs.action.isin(["Clear – dead stock", "Discount – overstock"])].sort_values("cash_tied_egp", ascending=False)
        leaks.append({"key": "stuck_stock", "kind": "risk", "amount_egp": round(float(slow.cash_tied_egp.sum()), 2),
                      "count": int(len(slow)), "products": int(len(slow)), "link": "/inventory",
                      "items": _top(slow.assign(product=slow.description)[["product_id", "product", "action", "excess_units", "cash_tied_egp"]])})

    # 6. late customer payments (credit book)
    if late_payments and late_payments.get("overdue_egp", 0) > 0:
        leaks.append({"key": "late_payments", "kind": "risk", "amount_egp": round(float(late_payments["overdue_egp"]), 2),
                      "count": int(late_payments.get("people_overdue", 0)), "products": 0, "link": "/credit",
                      "items": late_payments.get("items", [])[:5]})

    leaks = [lk for lk in leaks if lk["amount_egp"] > 0.5]
    leaks.sort(key=lambda lk: -lk["amount_egp"])
    sales_egp = float(sale.line_total_egp.sum())
    lost = sum(lk["amount_egp"] for lk in leaks if lk["kind"] == "lost")
    risk = sum(lk["amount_egp"] for lk in leaks if lk["kind"] == "risk")
    return {"days": days, "start": (start + pd.Timedelta(days=1)).date().isoformat(), "end": end.date().isoformat(),
            "sales_egp": round(sales_egp, 2), "lost_egp": round(lost, 2), "at_risk_egp": round(risk, 2),
            "lost_pct_of_sales": round(lost / sales_egp * 100, 2) if sales_egp else 0, "leaks": leaks}
