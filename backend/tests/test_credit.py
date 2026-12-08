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
