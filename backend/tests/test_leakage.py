"""Profit leakage detector."""
import pandas as pd

from app.services.leakage import detect


def _sales():
    d = pd.to_datetime(["2025-11-01"] * 6)
    return pd.DataFrame({"invoice_datetime": d, "product_id": ["A", "A", "A", "A", "B", "C"],
                         "quantity": [10, 10, 5, -3, 2, 4], "line_total_egp": [100, 100, 20, -30, 40, 28],
                         "unit_cost_egp": [6, 6, 6, 6, 15, 5]})


def test_each_leak_is_found_once():
    r = detect(_sales(), pd.DataFrame({"product_id": ["A", "B", "C"], "description": ["Pen", "Cup", "Plate"]}), None,
               {"overdue_egp": 500, "people_overdue": 2, "items": [{"name": "Om Youssef", "overdue_egp": 500, "days_overdue": 9}]})
    leaks = {lk["key"]: lk for lk in r["leaks"]}
    assert leaks["below_cost"]["amount_egp"] == 10 and leaks["below_cost"]["items"][0]["product"] == "Pen"   # 5 x (6 - 4)
    assert "deep_discounts" not in leaks or leaks["deep_discounts"]["amount_egp"] == 0                    # the cheap Pen sale counts once
    assert leaks["returns"]["amount_egp"] == 30 and leaks["returns"]["items"][0]["rate_pct"] == 12.0      # 3 of 25 units
    assert leaks["late_payments"]["amount_egp"] == 500 and leaks["late_payments"]["kind"] == "risk"
    assert r["lost_egp"] == 40 and r["at_risk_egp"] == 500
    assert [lk["amount_egp"] for lk in r["leaks"]] == sorted((lk["amount_egp"] for lk in r["leaks"]), reverse=True)


def test_deep_discount_against_the_usual_price():
    d = pd.to_datetime(["2025-11-01"] * 5)
    s = pd.DataFrame({"invoice_datetime": d, "product_id": ["A"] * 5, "quantity": [1, 1, 1, 1, 4],
                      "line_total_egp": [10, 10, 10, 10, 24], "unit_cost_egp": [4] * 5})
    leaks = {lk["key"]: lk for lk in detect(s, None, None, None)["leaks"]}
    assert leaks["deep_discounts"]["amount_egp"] == 16 and "below_cost" not in leaks                     # 4 x (10 - 6)
