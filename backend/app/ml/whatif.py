"""'What if' simulator: how strongly customers react to price, per category, learned from the shop's own sales.

Price sensitivity (price elasticity) answers: if the price goes down 10%, how many more units are sold?
It is estimated with a log-log regression of weekly units on the weekly average price of each product, after removing
each product's usual level and each week's common effect (seasons, Ramadan), so only price changes are left:
    log(units) = e x log(price) + product effect + week effect
e is usually between -0.5 and -3 in retail. When a category has too little price variation the simulator uses -1.2,
a common value for everyday retail goods, and says so.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .forecasting import BULK_QTY

DEFAULT_E, LOW, HIGH, MIN_ROWS = -1.2, -3.0, -0.3, 60


def price_sensitivity(sales: pd.DataFrame) -> dict[str, dict]:
    s = sales[(sales.quantity > 0) & (sales.quantity < BULK_QTY) & (sales.line_total_egp > 0)].copy()
    if s.empty:
        return {}
    s["week"] = pd.to_datetime(s.invoice_datetime).dt.to_period("W-FRI")
    w = (s.groupby(["category", "product_id", "week"]).agg(q=("quantity", "sum"), v=("line_total_egp", "sum")).reset_index())
    w["lq"], w["lp"] = np.log(w.q), np.log(w.v / w.q)
    out = {}
    for cat, g in w.groupby("category"):
        g = g[g.groupby("product_id").week.transform("size") >= 4].copy()     # products seen in at least 4 weeks
        for col in ("lq", "lp"):
            g[col] -= g.groupby("product_id")[col].transform("mean")
            g[col] -= g.groupby("week")[col].transform("mean")
        var = float((g.lp ** 2).sum())
        e = float((g.lp * g.lq).sum() / var) if len(g) >= MIN_ROWS and var > 1e-6 else np.nan
        if np.isnan(e) or e >= 0:
            out[str(cat)] = {"elasticity": DEFAULT_E, "source": "typical", "observations": int(len(g))}
        else:
            out[str(cat)] = {"elasticity": round(float(np.clip(e, LOW, HIGH)), 2), "source": "your sales", "observations": int(len(g))}
    return out
