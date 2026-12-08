"""Customer credit book (دفتر الآجل)."""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.db import init_db
from app.services.credit import wa_number


@pytest.fixture(scope="module")
def client():
    init_db()
    from app.main import app
    with TestClient(app) as c:
        yield c


def signup(client, email, store="Credit Store"):
    r = client.post("/api/auth/signup", json={"name": "Omar Nabil", "store_name": store, "email": email, "password": "FirstPass123"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_credit_book_balances_overdue_and_reminder(client):
    h = signup(client, "credit.owner@example.com", store="Hassan Grocery")
    a = client.post("/api/credit/accounts", json={"name": "Om Youssef", "phone": "010 1234 5678"}, headers=h)
    assert a.status_code == 201, a.text
    aid = a.json()["id"]
    today = date.today()
    old = (today - timedelta(days=50)).isoformat()
    r = client.post(f"/api/credit/accounts/{aid}/entries", json={"kind": "credit", "amount_egp": 1000, "entry_date": old}, headers=h)
    assert r.status_code == 201 and r.json()["due_date"] == (today - timedelta(days=20)).isoformat()   # 30 days by default
    client.post(f"/api/credit/accounts/{aid}/entries", json={"kind": "credit", "amount_egp": 400}, headers=h)
    pay = client.post(f"/api/credit/accounts/{aid}/entries", json={"kind": "payment", "amount_egp": 300, "note": "Cash"}, headers=h).json()
    assert pay["balance_egp"] == 1100 and pay["overdue_egp"] == 700 and pay["days_overdue"] == 20   # oldest credit paid first

    book = client.get("/api/credit", headers=h).json()
    assert book["total_owed_egp"] == 1100 and book["overdue_egp"] == 700 and book["customers_overdue"] == 1
    assert book["collected_this_month_egp"] == 300
    detail = client.get(f"/api/credit/accounts/{aid}", headers=h).json()
    assert [e["kind"] for e in detail["entries"]][0] == "payment" and len(detail["entries"]) == 3

    rem = client.get(f"/api/credit/accounts/{aid}/reminder?lang=ar", headers=h).json()
    assert "1,100" in rem["text"] and "Hassan Grocery" in rem["text"] and rem["phone"] == "201012345678"
    assert rem["whatsapp_url"].startswith("https://wa.me/201012345678?text=")
    assert "EGP 1,100" in client.get(f"/api/credit/accounts/{aid}/reminder?lang=en", headers=h).json()["text"]

    assert client.delete(f"/api/credit/accounts/{aid}", headers=h).status_code == 409      # still owes money
    assert client.post(f"/api/credit/accounts/{aid}/entries", json={"kind": "credit", "amount_egp": -5}, headers=h).status_code == 422
    assert client.post(f"/api/credit/accounts/{aid}/entries", json={"kind": "credit", "amount_egp": 5, "entry_date": today.isoformat(),
                                                                      "due_date": old}, headers=h).status_code == 422
    assert client.delete(f"/api/credit/entries/{pay['id']}", headers=h).status_code == 204  # a mistake is removed
    assert client.get("/api/credit", headers=h).json()["total_owed_egp"] == 1400
    x = client.get("/api/credit/export", headers=h)
    assert x.status_code == 200 and x.content[:2] == b"PK"

    other = signup(client, "credit.other@example.com", store="Other")
    assert client.get(f"/api/credit/accounts/{aid}", headers=other).status_code == 404
    assert client.get("/api/credit", headers=other).json()["accounts"] == []


def test_settled_customer_can_be_removed(client):
    h = signup(client, "credit.settled@example.com", store="Settled Store")
    aid = client.post("/api/credit/accounts", json={"name": "Kareem"}, headers=h).json()["id"]
    client.post(f"/api/credit/accounts/{aid}/entries", json={"kind": "credit", "amount_egp": 250}, headers=h)
    client.post(f"/api/credit/accounts/{aid}/entries", json={"kind": "payment", "amount_egp": 250}, headers=h)
    assert client.delete(f"/api/credit/accounts/{aid}", headers=h).status_code == 204
    assert client.get("/api/credit", headers=h).json()["accounts"] == []
    assert client.get(f"/api/credit/accounts/{aid}/reminder", headers=h).json()["whatsapp_url"] is None


def test_whatsapp_numbers():
    assert wa_number("010 1234 5678") == "201012345678"
    assert wa_number("+20 101 234 5678") == "201012345678"
    assert wa_number("0020 1012345678") == "201012345678"
    assert wa_number("") == ""


def test_you_owe_side_net_and_week(client):
    h = signup(client, "credit.payable@example.com", store="Payable Store")
    today = date.today()
    cust = client.post("/api/credit/accounts", json={"name": "Om Youssef"}, headers=h).json()["id"]
    client.post(f"/api/credit/accounts/{cust}/entries", json={"kind": "credit", "amount_egp": 1000,
                "due_date": (today + timedelta(days=3)).isoformat()}, headers=h)
    sup = client.post("/api/credit/accounts", json={"name": "El Nour Wholesale", "side": "payable"}, headers=h)
    assert sup.status_code == 201 and sup.json()["side"] == "payable", sup.text
    sid = sup.json()["id"]
    client.post(f"/api/credit/accounts/{sid}/entries", json={"kind": "credit", "amount_egp": 5000,
                "entry_date": (today - timedelta(days=20)).isoformat(), "due_date": (today - timedelta(days=2)).isoformat()}, headers=h)
    client.post(f"/api/credit/accounts/{sid}/entries", json={"kind": "payment", "amount_egp": 1500}, headers=h)
    b = client.get("/api/credit", headers=h).json()
    assert b["owed_to_you"]["total_egp"] == 1000 and b["you_owe"]["total_egp"] == 3500
    assert b["you_owe"]["overdue_egp"] == 3500 and b["you_owe"]["paid_this_month_egp"] == 1500
    assert b["net_egp"] == -2500
    assert b["next_7_days"] == {"in_egp": 1000, "out_egp": 3500, "gap_egp": -2500}
    assert {a["side"] for a in b["accounts"]} == {"receivable", "payable"}
    assert client.get(f"/api/credit/accounts/{sid}/reminder", headers=h).status_code == 409    # no reminders to suppliers
    assert client.post("/api/credit/accounts", json={"name": "X", "side": "payable", "supplier_id": "NOPE"}, headers=h).status_code == 404
    assert client.get("/api/credit/suppliers", headers=h).json() == {"suppliers": []}


def test_old_database_gets_the_new_columns(tmp_path):
    """A credit_accounts table made before the You owe side gets its new columns when the app starts."""
    from sqlalchemy import create_engine, inspect, text
    from app.db import init_db as init
    eng = create_engine(f"sqlite:///{tmp_path / 'old.db'}")
    with eng.begin() as c:
        c.execute(text("CREATE TABLE credit_accounts (id INTEGER PRIMARY KEY, store_id INTEGER, name VARCHAR(120), phone VARCHAR(30), "
                       "note VARCHAR(300), archived BOOLEAN, created_by INTEGER, created_at DATETIME)"))
        c.execute(text("INSERT INTO credit_accounts (id, store_id, name) VALUES (1, 1, 'Old customer')"))
    init(eng)
    cols = {c["name"] for c in inspect(eng).get_columns("credit_accounts")}
    assert {"side", "supplier_id"} <= cols
    with eng.connect() as c:
        assert c.execute(text("SELECT side, supplier_id FROM credit_accounts")).one() == ("receivable", "")
