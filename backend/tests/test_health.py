"""Business health score: parts scored from the shop's data, missing parts left out, the endpoint works."""
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.db import init_db
from app.services import health


def _sales(days=400, growth=0.0, cost_share=0.7, customers=60):
    rows = []
    for i in range(days):
        d = pd.Timestamp("2025-01-01") + pd.Timedelta(days=i)
        qty = 10 * (1 + growth * i / 365)
        rows.append({"invoice_id": f"I{i}", "invoice_datetime": d, "product_id": "P1", "quantity": qty,
                     "line_total_egp": qty * 10, "unit_cost_egp": 10 * cost_share, "customer_id": f"C{i % customers}"})
    return pd.DataFrame(rows)


def test_score_parts_and_missing_parts_are_left_out():
    s = _sales(days=500, growth=0.3)
    r = health.score(s, None, {"sales_egp": 1000, "lost_pct_of_sales": 0.5, "lost_egp": 5, "leaks": []},
                     {"owed_to_you": {"total_egp": 0}})
    parts = {p["key"]: p for p in r["parts"]}
    assert parts["sales_trend"]["compare"] == "last_year" and parts["sales_trend"]["reason"] == "up" and parts["sales_trend"]["score"] >= 90
    assert parts["margin"]["value"] == 30.0 and parts["margin"]["score"] == 100
    assert parts["stock"]["score"] is None and parts["collections"]["score"] is None      # no analysis, nothing on credit
    assert parts["customers"]["reason"] == "loyal"
    assert r["parts_used"] == 4 and 0 <= r["score"] <= 100 and r["level"] in ("strong", "good")


def test_falling_sales_low_margin_and_late_payments_score_low():
    s = _sales(growth=-0.4, cost_share=0.97)
    r = health.score(s, None, {"sales_egp": 1000, "lost_pct_of_sales": 9, "lost_egp": 90, "leaks": [{"key": "returns", "kind": "lost"}]},
                     {"owed_to_you": {"total_egp": 1000, "overdue_egp": 700, "people_overdue": 3}})
    parts = {p["key"]: p for p in r["parts"]}
    assert parts["sales_trend"]["reason"] == "down" and parts["margin"]["reason"] == "low"
    assert parts["leaks"]["score"] == 0 and parts["leaks"]["top"] == "returns" and parts["collections"]["reason"] == "late"
    assert r["level"] in ("risk", "attention") and r["weakest"] is not None


def test_no_costs_means_no_margin_part():
    r = health.score(_sales(cost_share=0), None, None, None)
    assert {p["key"]: p for p in r["parts"]}["margin"]["reason"] == "no_costs"


@pytest.fixture(scope="module")
def client():
    init_db()
    from app.main import app
    with TestClient(app) as c:
        yield c


def test_endpoint(client):
    r = client.post("/api/auth/signup", json={"name": "Omar Nabil", "store_name": "Health Store", "email": "health@example.com", "password": "FirstPass123"})
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/health-score", headers=h).status_code == 409
    sales = b"Invoice,Date,Product,Quantity,Unit price\nINV-1,2025-11-01,Pen,3,5\nINV-2,2025-11-02,Cup,4,20\n"
    assert client.post("/api/uploads", files={"file": ("nov.csv", sales)}, headers=h).status_code == 201
    r = client.get("/api/health-score", headers=h)
    assert r.status_code == 200 and len(r.json()["parts"]) == 6, r.text
