"""The hidden 13 weeks: nothing from them may reach the forecast, and a bad result is shown as one."""
import copy

import numpy as np
import pandas as pd

from app.ml.forecasting import forecast
from app.services.proof import summary


def _sales(weeks=60, last_factor=1.0):
    rng, rows = np.random.default_rng(1), []
    for d in pd.date_range("2025-01-04", periods=weeks * 7):
        f = last_factor if d >= pd.Timestamp("2025-01-04") + pd.Timedelta(weeks=weeks - 13) else 1.0
        for cat, base in (("Shirts", 12), ("Jeans", 6)):
            q = max(1, int(rng.poisson(base) * f))
            rows.append({"invoice_datetime": d, "product_id": cat[0], "category": cat, "quantity": q, "line_total_egp": q * 100.0})
    return pd.DataFrame(rows)


def test_the_hidden_weeks_do_not_leak():
    a, b = forecast(_sales()).proof, forecast(_sales(last_factor=3.0)).proof
    assert len(a["weeks"]) == 13 and a["learned_weeks"] == len(forecast(_sales()).proof["weeks"]) + 34
    assert [w["forecast"] for w in a["weeks"]] == [w["forecast"] for w in b["weeks"]]              # sales tripled, the earlier forecast did not move
    assert sum(w["actual"] for w in b["weeks"]) > 2 * sum(w["actual"] for w in a["weeks"])


def test_too_little_history_has_no_proof():
    assert forecast(_sales(weeks=30)).proof == {} and summary({}) == {"ready": False, "weeks_needed": 39}


P = {"start": "2026-09-01", "end": "2026-11-30", "learned_weeks": 40, "weeks": [{"week_end": "2026-09-07", "actual": 100, "forecast": 90, "simple": 70},
     {"week_end": "2026-09-14", "actual": 100, "forecast": 130, "simple": 70}], "categories": [{"category": "A", "actual": 200, "forecast": 220, "simple": 140}]}


def test_numbers_and_verdict():
    r = summary(copy.deepcopy(P))
    assert (r["error_pct"], r["simple_error_pct"], r["close_weeks"], r["sold"], r["said"], r["verdict"]) == (20, 30, 1, 200, 220, "better")
    assert r["categories_closer"] == 1
    bad = copy.deepcopy(P)
    for w in bad["weeks"]:
        w["forecast"], w["simple"] = w["simple"], w["forecast"]
    assert summary(bad)["verdict"] == "worse"
