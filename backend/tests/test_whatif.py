"""Price sensitivity for the 'What if' simulator."""
import numpy as np
import pandas as pd

from app.ml.whatif import DEFAULT_E, price_sensitivity


def _sales(e, weeks=40, products=12, seed=1):
    rng = np.random.default_rng(seed)
    rows = []
    days = pd.date_range("2025-01-04", periods=weeks, freq="7D")
    for p in range(products):
        base = rng.uniform(10, 60)
        for d in days:
            price = base * rng.uniform(0.8, 1.2)
            units = max(1, round(20 * (price / base) ** e * rng.uniform(0.95, 1.05)))
            rows.append({"invoice_datetime": d, "product_id": f"P{p}", "category": "Toys", "quantity": units,
                         "line_total_egp": units * price})
    return pd.DataFrame(rows)


def test_price_sensitivity_is_learned_from_sales():
    got = price_sensitivity(_sales(-2.0))["Toys"]
    assert got["source"] == "your sales" and abs(got["elasticity"] + 2.0) < 0.25


def test_price_sensitivity_falls_back_without_price_changes():
    s = _sales(-2.0)
    s["line_total_egp"] = s.quantity * 25.0                     # one price for everything: nothing to learn from
    got = price_sensitivity(s)["Toys"]
    assert got["source"] == "typical" and got["elasticity"] == DEFAULT_E
