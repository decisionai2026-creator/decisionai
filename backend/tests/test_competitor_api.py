"""The new screens through the API: sizes, profit, deliveries, supplier orders and connections."""
import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app import db as dbmod
from app.db import init_db
from app.models import Integration, Stock, Supplier, SupplierContact
from app.routers import connect as connect_router
from app.services.connect import sync as sync_mod
from app.services.connect.shopify import Shopify
from tests.test_connect import VARIANTS, FakeShopify, line, order


@pytest.fixture(scope="module")
def client():
    init_db()
    from app.services.seed import seed_demo
    with dbmod.SessionLocal() as s:
        seed_demo(s, run=True, run_backtest=False)
    from app.main import app
    with TestClient(app) as c:
        yield c


def login(client, who="owner"):
    r = client.post("/api/auth/login", json={"email": f"{who}@decisionai.app", "password": "Decisionai2026!"})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def signup(client, email):
    r = client.post("/api/auth/signup", json={"name": "Owner", "email": email, "password": "a-long-Password-1", "store_name": "Nour", "business_type": "Clothing"})
    assert r.status_code in (200, 201), r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_profit_and_costs(client):
    h = login(client)
    before = client.get("/api/profit?days=90", headers=h).json()
    assert before["profit_egp"] > 0 and not before["costs_set"]
    assert client.put("/api/profit/costs", json={"ads_per_month": 5000, "shipping_per_order": 55}, headers=h).status_code == 200
    after = client.get("/api/profit?days=90", headers=h).json()
    assert after["profit_egp"] < before["profit_egp"] and after["costs"]["ads_per_month"] == 5000
    assert abs(sum(s["egp"] for s in after["steps"]) - after["profit_egp"]) < 0.05
    assert client.put("/api/profit/costs", json={"cod_fee_pct": 80}, headers=h).status_code == 422
    assert client.put("/api/profit/costs", json={"nope": 1}, headers=h).status_code == 422
    assert client.put("/api/profit/costs", json={"ads_per_month": 1}, headers=login(client, "staff")).status_code == 403


def test_sizes_read_from_product_names(client):
    r = client.get("/api/sizes?q=wicker heart", headers=login(client)).json()
    heart = next(s for s in r["styles"] if s["style"] == "IVORY WICKER HEART")
    assert [z["size"] for z in heart["colours"][0]["sizes"]] == ["S", "M", "L"]
    assert r["seasonal"] is False and heart["sale"] is None                             # home goods: no end-of-season sale
    assert client.get("/api/sizes?season_end=2020-01-01", headers=login(client)).status_code == 422


def test_supplier_order_from_plan_to_shelf(client):
    h = login(client)
    sup = client.get("/api/inventory/purchase-plan", headers=h).json()["suppliers"][0]["supplier_id"]
    o = client.post("/api/purchase-orders", json={"supplier_id": sup}, headers=h).json()
    plan = next(s for s in client.get("/api/inventory/purchase-plan", headers=h).json()["suppliers"] if s["supplier_id"] == sup)
    assert o["total_egp"] == pytest.approx(plan["order_value_egp"], rel=0.02)                                           # the order is the plan
    assert o["status"] == "draft" and o["number"].startswith("PO-") and o["total_egp"] > 0
    assert client.post("/api/purchase-orders", json={"supplier_id": sup}, headers=h).json()["id"] == o["id"]            # one open draft
    pid = o["lines"][0]["product_id"]
    keep = [{"product_id": pid, "qty": 24}] + [{"product_id": ln["product_id"], "qty": 0} for ln in o["lines"][1:]]
    o = client.patch(f"/api/purchase-orders/{o['id']}", json={"lines": keep, "note": "Morning delivery"}, headers=h).json()
    assert [(ln["product_id"], ln["qty"]) for ln in o["lines"]] == [(pid, 24)]
    m = client.get(f"/api/purchase-orders/{o['id']}/message", headers=h).json()
    assert m["whatsapp_url"].startswith("https://wa.me/?text=") and "24" in m["text"] and "Morning delivery" in m["text"] and "السلام عليكم" in m["text"]
    client.put(f"/api/purchase-orders/suppliers/{sup}/phone", json={"phone": "010 0000 0000"}, headers=h)
    assert client.get(f"/api/purchase-orders/{o['id']}/message?lang=en", headers=h).json()["whatsapp_url"].startswith("https://wa.me/201000000000?")

    def stock():
        with dbmod.SessionLocal() as db:
            s = db.scalar(select(Stock).where(Stock.product_id == pid, Stock.store_id == 1))
            return s.stock_on_hand, s.on_order_qty
    hand, coming = stock()
    path = f"/api/purchase-orders/{o['id']}/status"
    assert client.post(path, json={"status": "received"}, headers=h).status_code == 409                                  # not sent yet
    assert client.post(path, json={"status": "sent"}, headers=h).json()["status"] == "sent"
    assert stock() == (hand, coming + 24)
    assert client.patch(f"/api/purchase-orders/{o['id']}", json={"note": "x"}, headers=h).status_code == 409
    assert client.post("/api/purchase-orders", json={"supplier_id": sup}, headers=h).status_code == 409                  # no second order for the same plan
    client.post(path, json={"status": "received"}, headers=h)
    assert stock() == (hand + 24, coming)
    assert client.post("/api/purchase-orders", json={"supplier_id": sup}, headers=login(client, "staff")).status_code == 403
    other = signup(client, "po-other@example.com")
    assert client.get(f"/api/purchase-orders/{o['id']}/message", headers=other).status_code == 404                       # another shop sees nothing
    assert client.get("/api/purchase-orders", headers=other).json()["orders"] == []


def test_courier_file(client):
    h = signup(client, "cod@example.com")
    assert client.get("/api/deliveries", headers=h).json() == {"orders": 0}
    f = client.get("/api/deliveries/template").content
    r = client.post("/api/deliveries", files={"file": ("bosta.csv", f)}, headers=h)
    assert r.status_code == 201 and r.json()["orders"] == 2, r.text
    d = client.get("/api/deliveries", headers=h).json()
    assert d["finished"] == 2 and d["refused"] == 1 and not d["enough"]
    assert client.post("/api/deliveries", files={"file": ("x.csv", b"a,b\n1,2\n")}, headers=h).status_code == 422


def test_connect_shopify_end_to_end(client, monkeypatch):
    h = signup(client, "shop@example.com")
    fake = FakeShopify(VARIANTS, [order(1001, [line(1, "ls-s", 2)]), order(1002, [line(2, "LS-M")], fin="PENDING")])
    make = lambda shop, cid, secret: Shopify(shop, cid, secret, transport=httpx.MockTransport(fake), wait=lambda s: None)
    monkeypatch.setattr(connect_router, "Shopify", make)
    monkeypatch.setattr(sync_mod, "Shopify", make)
    body = {"shop": "nour", "client_id": "cid", "secret": "wrong-secret"}
    bad = client.post("/api/connections/shopify", json=body, headers=h)
    assert bad.status_code == 422 and client.get("/api/connections", headers=h).json()["connections"] == []              # nothing saved
    r = client.post("/api/connections/shopify", json={**body, "secret": "right-secret"}, headers=h)
    assert r.status_code == 201, r.text
    got = client.get("/api/connections", headers=h)
    c = got.json()["connections"][0]
    assert c["status"] == "ok" and c["name"] == "Nour" and c["report"]["orders"] == 2 and "right-secret" not in got.text
    with dbmod.SessionLocal() as db:
        assert "right-secret" not in db.scalar(select(Integration).where(Integration.address == "nour.myshopify.com")).secret_enc
    csv = b"invoice_id,invoice_datetime,product_id,quantity,unit_price_egp\n1001,2026-12-02 01:00,LS-S,2,450\n1003,2026-12-02 01:00,LS-S,1,450\n"
    client.post("/api/uploads", files={"file": ("orders.csv", csv)}, headers=h)
    p = client.get("/api/profit", headers=h).json()
    assert p["steps"][0]["egp"] == 900 + 450 + 450                                                                        # order 1001 is not counted twice
    # the courier says 1002 came back: it stops being a sale, and stays that way after the next sync
    client.post("/api/deliveries", files={"file": ("b.csv", b"order,date,status\n1002,2026-12-02,Returned\n")}, headers=h)
    assert client.get("/api/profit", headers=h).json()["steps"][0]["egp"] == 1350
    client.post("/api/connections/shopify/sync", headers=h)
    assert client.get("/api/profit", headers=h).json()["steps"][0]["egp"] == 1350
    assert client.get("/api/deliveries", headers=h).json()["refused"] == 1
    assert client.delete("/api/connections/shopify", headers=h).status_code == 204
    assert client.get("/api/profit", headers=h).json()["steps"][0]["egp"] == 1350                                         # the data stays


def test_only_the_owner_connects(client):
    for who, code in (("staff", 403), ("manager", 403)):
        assert client.post("/api/connections/shopify", json={"shop": "x", "secret": "12345678"}, headers=login(client, who)).status_code == code
    assert client.get("/api/connections", headers=login(client, "manager")).json()["can_edit"] is False


def test_a_new_supplier_file_keeps_the_phone(client):
    h = signup(client, "sup@example.com")
    client.put("/api/purchase-orders/suppliers/SUP01/phone", json={"phone": "01000000000"}, headers=h)
    f = b"supplier_id,supplier_name,order_day\nSUP01,Delta,Saturday\n"
    assert client.post("/api/uploads", files={"file": ("s.csv", f)}, headers=h).json()["kind"] == "suppliers"
    with dbmod.SessionLocal() as db:
        sid = db.scalar(select(Supplier.store_id).where(Supplier.supplier_name == "Delta"))
        assert db.get(SupplierContact, (sid, "SUP01")).phone == "01000000000"
