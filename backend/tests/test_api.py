"""API tests on a temporary SQLite database holding the full demo store."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db as dbmod
from app.db import init_db

MESSY = Path(__file__).resolve().parents[2] / "data" / "messy_test_files"


@pytest.fixture(scope="module")
def client():
    init_db()
    from app.services.seed import seed_demo
    with dbmod.SessionLocal() as s:
        seed_demo(s, run=True, run_backtest=False)
    from app.main import app
    with TestClient(app) as c:
        yield c


def login(client, email="owner@decisionai.app"):
    r = client.post("/api/auth/login", json={"email": email, "password": "Decisionai2026!"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_login_rejects_wrong_password(client):
    assert client.post("/api/auth/login", json={"email": "owner@decisionai.app", "password": "nope"}).status_code == 401
    assert client.get("/api/overview").status_code == 401


def test_overview(client):
    r = client.get("/api/overview", headers=login(client))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["data_up_to"] == "2025-11-30"
    assert d["kpis"]["sales_growth_pct"] == pytest.approx(22.3, abs=0.1)
    assert [a["action"] for a in d["actions"]][0] == "Restock – urgent"
    assert len(d["chart"]["forecast"]) == 13 and len(d["restock_urgent"]) == 5


def test_screens_return_data(client):
    h = login(client)
    fc = client.get("/api/forecasts", headers=h).json()
    assert len(fc["forecast"]) == 13 and len(fc["by_category"]) == 12
    cat = client.get("/api/forecasts", params={"series": "Kitchen and dining"}, headers=h).json()
    assert cat["series"] == "Kitchen and dining" and len(cat["forecast"]) == 13
    inv = client.get("/api/inventory/actions", params={"action": "urgent"}, headers=h).json()
    assert inv["counts"]["urgent"] > 0 and inv["items"][0]["order_qty"] > 0
    assert client.get("/api/inventory/purchase-plan", headers=h).json()["total_egp"] > 0
    cu = client.get("/api/customers", headers=h).json()
    assert cu["total"] > 0 and len(cu["segments"]) == 5
    assert client.get("/api/sales", headers=h).json()["monthly_sales"]
    x = client.get("/api/inventory/purchase-plan/export", headers=h)
    assert x.status_code == 200 and x.content[:2] == b"PK"


def test_assistant_answers_in_both_languages(client):
    h = login(client)
    en = client.post("/api/assistant/ask", json={"question": "What should I order this week?"}, headers=h).json()
    assert "supplier orders" in en["answer"]
    ar = client.post("/api/assistant/ask", json={"question": "إيه المنتجات اللي محتاجة خصم؟"}, headers=h).json()
    assert "منتج" in ar["answer"]
    assert len(client.get("/api/assistant/history", headers=h).json()["messages"]) >= 4


def test_roles(client):
    staff = login(client, "staff@decisionai.app")
    assert client.get("/api/admin/overview", headers=staff).status_code == 403
    admin = login(client, "admin@decisionai.app")
    ov = client.get("/api/admin/overview", headers=admin).json()
    assert len(ov["users"]) == 4 and all(ov["checks"].values())


def test_upload_messy_pos_file_and_reanalyse(client):
    h = login(client, "manager@decisionai.app")
    name = "pos_sales_report_sep-nov-2025.xlsx"
    r = client.post("/api/uploads", files={"file": (name, (MESSY / name).read_bytes())}, headers=h)
    assert r.status_code == 201, r.text
    up = r.json()
    assert up["detected_format"] == "pos_ar" and up["lines"] == 13355
    assert up["report"]["checks"]["matches_report_total"] is True
    listing = client.get("/api/uploads", headers=h).json()
    assert listing["uploads"][0]["status"] == "analysed", listing["uploads"][0]


def test_bad_upload_is_explained(client):
    r = client.post("/api/uploads", files={"file": ("notes.csv", b"a,b\n1,2\n")}, headers=login(client))
    assert r.status_code == 422 and "Unknown file layout" in r.json()["detail"]


def test_signup_new_store_has_no_analysis_yet(client):
    r = client.post("/api/auth/signup", json={"name": "Sara Ali", "store_name": "Sara Gifts", "email": "sara@example.com",
                                              "password": "password123", "plan": "Basic"})
    assert r.status_code == 201, r.text
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/overview", headers=h).status_code == 409
    t = client.get("/api/uploads/templates/products")
    assert t.status_code == 200 and t.text.startswith("product_id")
