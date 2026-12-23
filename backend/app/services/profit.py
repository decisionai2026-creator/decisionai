"""Real profit: what is left after the goods, returns, shipping, packaging, payment fees, refused deliveries, ads and fixed costs.

Costs of an order (shipping, packaging, payment fee) are shared over its products by value. Ads are shared over online
sales. Fixed costs are taken off the total only, because no single product causes them. A product without a cost price is
listed apart and never shown as profitable.
"""
from __future__ import annotations

import pandas as pd

FIELDS = {   # name: (highest value allowed, meaning)
    "shipping_per_order": (5000, "What you pay the courier for one online order"),
    "return_shipping": (5000, "What you pay when an order comes back"),
    "packaging_per_order": (1000, "Bag, box and tape for one online order"),
    "payment_fee_pct": (20, "Fee on online card and wallet payments, %"),
    "cod_fee_pct": (20, "Courier's fee for collecting cash, %"),
    "ads_per_month": (10_000_000, "Facebook, Instagram, TikTok and Google ads in a month"),
    "fixed_per_month": (10_000_000, "Rent, salaries, subscriptions and bills in a month"),
}
ONLINE = {"Website", "WhatsApp", "Online", "Instagram", "Facebook", "TikTok"}


def clean_costs(data: dict | None) -> dict[str, float]:
    return {k: min(max(float((data or {}).get(k) or 0), 0), top) for k, (top, _) in FIELDS.items()}


def calculate(sales: pd.DataFrame, products: pd.DataFrame, extra: pd.DataFrame, deliveries: pd.DataFrame, costs: dict, days: int = 90) -> dict:
    """extra: the shipping and discount lines of the orders (line_type, line_total_egp, invoice_datetime)."""
    c = clean_costs(costs)
    s = sales.copy()
    s["invoice_datetime"] = pd.to_datetime(s.invoice_datetime)
    end = s.invoice_datetime.max()
    start = end - pd.Timedelta(days=days)
    first = s.invoice_datetime.min()
    covered = min(days, max(1, (end - first).days + 1))        # a shop with 20 days of sales has 20 days of rent, not 90
    s = s[s.invoice_datetime > start].copy()
    info = products.set_index("product_id")
    listed = s.product_id.map(info.unit_cost_egp).fillna(0)
    s["cost"] = s.unit_cost_egp.fillna(0).where(s.unit_cost_egp.fillna(0) > 0, listed)
    s["goods"] = s.cost * s.quantity                            # a return gives the goods back
    s["online"] = s.channel.isin(ONLINE)
    sale = s[s.quantity > 0].copy()
    order_total = sale.groupby("invoice_id").line_total_egp.transform("sum")
    share = (sale.line_total_egp / order_total).where(order_total > 0, 0)
    sale["ship"] = share * sale.online * c["shipping_per_order"]
    sale["pack"] = share * sale.online * c["packaging_per_order"]
    cod = sale.payment_method == "Cash on delivery"
    paid_online = sale.online & sale.payment_method.isin(["Card", "Mobile wallet"])
    sale["fee"] = sale.line_total_egp * (cod * c["cod_fee_pct"] + paid_online * c["payment_fee_pct"]) / 100
    ads = c["ads_per_month"] * covered / 30
    online_total = float(sale.line_total_egp[sale.online].sum())
    sale["ads"] = sale.line_total_egp * sale.online / online_total * ads if online_total > 0 else 0.0

    g = sale.groupby("product_id").agg(units=("quantity", "sum"), sales_egp=("line_total_egp", "sum"), ship=("ship", "sum"), pack=("pack", "sum"),
                                       fee=("fee", "sum"), ads=("ads", "sum"))
    back = s[s.quantity < 0]
    g["returns_egp"] = (-back.groupby("product_id").line_total_egp.sum()).reindex(g.index).fillna(0)
    g["goods"] = s.groupby("product_id").goods.sum().reindex(g.index).fillna(0)

    # refused deliveries: two trips and the packaging, with nothing sold
    refused, trip = 0.0, c["shipping_per_order"] + c["return_shipping"] + c["packaging_per_order"]
    g["refused"] = 0.0
    if not deliveries.empty and trip > 0:
        d = deliveries[(deliveries.status == "refused") & (pd.to_datetime(deliveries.order_date) > start) & (pd.to_datetime(deliveries.order_date) <= end)]
        refused = len(d) * trip
        for items in d["items"]:
            n = sum(q for _, q in items) or 1
            for pid, q in items:
                if pid in g.index:
                    g.loc[pid, "refused"] += trip * q / n
    g["other"] = g.ship + g.pack + g.fee + g.ads + g.refused
    g["profit_egp"] = g.sales_egp - g.returns_egp - g.goods - g.other
    g["net"] = g.sales_egp - g.returns_egp
    g["margin_pct"] = (g.profit_egp / g.net * 100).where(g.net > 0)
    known = s.groupby("product_id").cost.max().reindex(g.index).fillna(0) > 0
    names = info.description.to_dict()
    g["product"] = [names.get(i) or i for i in g.index]
    g["looks_fine"] = (g.net - g.goods > 0) & (g.profit_egp < 0)
    rows = g[known].reset_index()
    out = ["product_id", "product", "units", "net", "goods", "other", "profit_egp", "margin_pct", "looks_fine"]
    pack = lambda df: [{k: (None if v != v else round(v, 2) if isinstance(v, float) else v) for k, v in r.items()} for r in df[out].to_dict("records")]

    charged = lost = 0.0
    if not extra.empty:
        x = extra[(pd.to_datetime(extra.invoice_datetime) > start) & (pd.to_datetime(extra.invoice_datetime) <= end)]
        charged = float(x.line_total_egp[x.line_type == "shipping"].sum())
        lost = float(x.line_total_egp[x.line_type == "discount"].abs().sum())
    fixed = c["fixed_per_month"] * covered / 30
    unknown = g[~known]
    steps = [("sales", float(g.sales_egp.sum())), ("shipping_charged", charged), ("discounts", -lost), ("returns", -float(back.line_total_egp.abs().sum())),
             ("goods", -float(s.goods.sum())), ("shipping", -float(sale.ship.sum())), ("packaging", -float(sale["pack"].sum())),
             ("fees", -float(sale.fee.sum())), ("refused", -refused), ("ads", -float(sale.ads.sum()) if online_total else -ads), ("fixed", -fixed)]
    profit = sum(v for _, v in steps)
    total = float(g.sales_egp.sum())
    return {"days": days, "days_covered": int(covered), "start": (start + pd.Timedelta(days=1)).date().isoformat(), "end": end.date().isoformat(),
            "costs": c, "costs_set": any(c.values()), "steps": [{"key": k, "egp": round(v, 2)} for k, v in steps],
            "profit_egp": round(profit, 2), "margin_pct": round(profit / total * 100, 1) if total else 0.0,
            "before_costs_egp": round(sum(v for k, v in steps if k in ("sales", "discounts", "returns", "goods")), 2),
            "products": int(known.sum()), "losing": int((rows.profit_egp < 0).sum()), "hidden_losers": int(rows.looks_fine.sum()),
            "no_cost": {"products": int((~known).sum()), "sales_egp": round(float(unknown.sales_egp.sum()), 2),
                        "items": [{"product_id": i, "product": r["product"], "sales_egp": round(r["sales_egp"], 2)} for i, r in
                                  unknown.sort_values("sales_egp", ascending=False).head(10).iterrows()]},
            "best": pack(rows.sort_values("profit_egp", ascending=False).head(15)),
            "worst": pack(rows[rows.profit_egp < 0].sort_values("profit_egp").head(15))}
