"""API tests on a temporary SQLite database holding the full demo store."""
from datetime import date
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
    r = client.post("/api/uploads", files={"file": ("report.pdf", b"%PDF-1.7 ...")}, headers=login(client))
    assert r.status_code == 422 and "ANTHROPIC_API_KEY" in r.json()["detail"]      # a scanned PDF needs the AI
    r = client.post("/api/uploads", files={"file": ("empty.csv", b"")}, headers=login(client))
    assert r.status_code == 422


def test_any_layout_new_store_match_columns_once(client):
    """A new shop with its own export: products come from the sales file, unclear columns are matched once."""
    h = signup(client, "layout@example.com", store="Layout Store")
    products = "كود,اسم المنتج,التصنيف,سعر البيع\nA1,Pen,Stationery,5\n".encode("cp1256")
    r = client.post("/api/uploads", files={"file": ("اصناف.csv", products)}, headers=h)
    assert r.status_code == 201 and r.json()["kind"] == "products" and r.json()["lines"] == 1, r.text
    weird = b"A,B,C,D\n2025-11-01,Pen,3,5\n2025-11-02,Cup,4,20\n"
    r = client.post("/api/uploads", files={"file": ("export.csv", weird)}, headers=h)
    assert r.status_code == 201, r.text
    up = r.json()
    assert up["status"] == "needs_mapping" and up["report"]["columns"] == ["A", "B", "C", "D"]
    assert {"role": "date", "en": "Date", "ar": "التاريخ", "required": True} in up["report"]["roles"]
    mapping = '{"date": "A", "product_name": "B", "quantity": "C", "unit_price": "D"}'
    r = client.post("/api/uploads", files={"file": ("export.csv", weird)}, data={"mapping": mapping, "replace_id": str(up["id"])}, headers=h)
    assert r.status_code == 201, r.text
    done = r.json()
    assert done["kind"] == "sales" and done["lines"] == 2 and done["net_sales_egp"] == 95
    assert done["report"]["checks"]["new_products"] == 1                       # Cup added; Pen matched by name
    listing = client.get("/api/uploads", headers=h).json()["uploads"]
    assert all(u["status"] != "needs_mapping" for u in listing)
    saved = client.get("/api/uploads/mappings", headers=h).json()["mappings"]
    assert len(saved) == 1 and saved[0]["mapping"]["date"] == "A"
    again = client.post("/api/uploads", files={"file": ("export-dec.csv", weird)}, headers=h).json()
    assert again["detected_format"] == "saved layout" and again["lines"] == 2
    assert client.delete(f"/api/uploads/mappings/{saved[0]['id']}", headers=h).status_code == 204
    assert client.get("/api/uploads/mappings", headers=h).json()["mappings"] == []


def test_signup_new_store_has_no_analysis_yet(client):
    r = client.post("/api/auth/signup", json={"name": "Sara Ali", "store_name": "Sara Gifts", "email": "sara@example.com",
                                              "password": "password123", "plan": "Basic"})
    assert r.status_code == 201, r.text
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/overview", headers=h).status_code == 409
    t = client.get("/api/uploads/templates/products")
    assert t.status_code == 200 and t.text.startswith("product_id")


# ---------------------------------------------------------------- notifications, password reset, profile, billing

def signup(client, email, name="Omar Nabil", store="Omar Store"):
    r = client.post("/api/auth/signup", json={"name": name, "store_name": store, "email": email, "password": "FirstPass123"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_model_run_creates_notifications(client):
    h = login(client)
    r = client.get("/api/notifications", headers=h)
    assert r.status_code == 200
    data = r.json()
    kinds = {n["kind"] for n in data["items"]}
    assert {"urgent_restock", "weekly_plan", "high_value"} <= kinds
    assert data["unread"] == len(data["items"])
    # no SMTP server in the tests: the email attempt is logged as not configured, not lost
    assert data["deliveries"] and data["deliveries"][0]["status"] == "not_configured"
    first = data["items"][0]["id"]
    assert client.post(f"/api/notifications/{first}/read", headers=h).json()["unread"] == data["unread"] - 1
    assert client.post("/api/notifications/read-all", headers=h).json()["unread"] == 0
    assert client.get("/api/notifications/count", headers=h).json()["unread"] == 0


def test_notifications_are_private(client):
    owner_items = client.get("/api/notifications", headers=login(client)).json()["items"]
    staff = login(client, "staff@decisionai.app")
    assert client.post(f"/api/notifications/{owner_items[0]['id']}/read", headers=staff).status_code == 404


def test_forgot_and_reset_password(client, monkeypatch):
    from app.services import notify
    sent = []
    monkeypatch.setattr(notify, "send_email", lambda to, subject, text: (sent.append((to, text)), ("sent", ""))[1])
    old = signup(client, "reset.me@example.com")
    same = {"message": "If an account uses this email, a reset link is on its way. It works for one hour."}
    assert client.post("/api/auth/forgot-password", json={"email": "nobody@example.com"}).json() == same
    assert client.post("/api/auth/forgot-password", json={"email": "Reset.Me@example.com"}).json() == same
    assert len(sent) == 1 and sent[0][0] == "reset.me@example.com"
    token = sent[0][1].split("token=")[1].split()[0]
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "short"}).status_code == 422
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "BrandNew456"}).status_code == 200
    assert client.post("/api/auth/reset-password", json={"token": token, "password": "Another789"}).status_code == 400
    assert client.get("/api/auth/me", headers=old).status_code == 401          # old sessions are signed out
    assert client.post("/api/auth/login", json={"email": "reset.me@example.com", "password": "FirstPass123"}).status_code == 401
    assert client.post("/api/auth/login", json={"email": "reset.me@example.com", "password": "BrandNew456"}).status_code == 200


def test_profile_and_password_change(client):
    h = signup(client, "profile@example.com")
    r = client.put("/api/profile", headers=h, json={"name": "Omar N.", "phone": "010 1234 5678"})
    assert r.status_code == 200 and r.json()["name"] == "Omar N." and r.json()["phone"] == "010 1234 5678"
    assert client.put("/api/profile", headers=h, json={"avatar": "data:text/html;base64,PGI+"}).status_code == 422
    png = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYGD4DwABBAEAwS2OUAAAAABJRU5ErkJggg=="
    assert client.put("/api/profile", headers=h, json={"avatar": png}).json()["avatar"] == png
    assert client.put("/api/profile", headers=h, json={"phone": "call me"}).status_code == 422
    bad = client.post("/api/profile/password", headers=h, json={"current_password": "wrong-one", "new_password": "Second456"})
    assert bad.status_code == 400
    r = client.post("/api/profile/password", headers=h, json={"current_password": "FirstPass123", "new_password": "Second456"})
    assert r.status_code == 200
    assert client.get("/api/profile", headers={"Authorization": f"Bearer {r.json()['token']}"}).status_code == 200


def test_alert_channel_preferences(client):
    h = signup(client, "channels@example.com")
    client.put("/api/settings/preferences", headers=h, json={"channels": {"whatsapp": True}, "notifications": {"seasons": False}})
    p = client.get("/api/settings", headers=h).json()
    assert p["preferences"]["channels"] == {"email": True, "whatsapp": True}
    assert p["preferences"]["notifications"]["seasons"] is False and p["preferences"]["notifications"]["urgent_restock"] is True
    assert p["channels_available"] == {"email": False, "whatsapp": False}


def test_billing_annual_plan_paid_by_instapay(client):
    owner = signup(client, "billing.owner@example.com", store="Billing Store")
    data = client.get("/api/billing", headers=owner).json()
    assert data["plan"] == "Free" and [p["name"] for p in data["plans"]] == ["Free", "Basic", "Pro", "Business"]
    assert [p["price_egp"] for p in data["plans"]] == [0, 499, 999, 1999]
    r = client.post("/api/billing/plan", headers=owner, json={"plan": "Pro", "billing_cycle": "annual"})
    assert r.status_code == 201
    inv = r.json()["invoice"]
    assert inv["amount_egp"] == 9990 and inv["months"] == 12 and inv["status"] == "awaiting_payment"   # 10 months for 12
    assert client.get("/api/billing", headers=owner).json()["plan"] == "Free"                          # not paid yet
    pay = client.post(f"/api/billing/invoices/{inv['id']}/payment", headers=owner,
                      json={"payment_method": "instapay", "payment_reference": "IPN-778812"})
    assert pay.status_code == 200 and pay.json()["status"] == "awaiting_confirmation"
    assert client.post(f"/api/billing/invoices/{inv['id']}/confirm", headers=owner).status_code == 403  # only an admin confirms
    client.post("/api/admin/users", headers=owner, json={"name": "Billing Admin", "email": "billing.admin@example.com",
                                                         "role": "admin", "password": "AdminPass123"})
    admin = login_as(client, "billing.admin@example.com", "AdminPass123")
    assert client.get("/api/admin/overview", headers=admin).json()["payments_to_confirm"] == 1
    done = client.post(f"/api/billing/invoices/{inv['id']}/confirm", headers=admin)
    assert done.status_code == 200 and done.json()["status"] == "paid"
    b = client.get("/api/billing", headers=owner).json()
    assert b["plan"] == "Pro" and b["paid_until"] is not None
    titles = [n["title"] for n in client.get("/api/notifications", headers=owner).json()["items"]]
    assert any(t.startswith("Payment received: Pro plan") for t in titles)


def test_what_if_simulator_data(client):
    h = login(client)
    d = client.get("/api/whatif/data", headers=h).json()
    assert d["cols"][:3] == ["product_id", "description", "category"] and len(d["products"]) > 100
    cats = {c["name"]: c for c in d["categories"]}
    assert cats and all(-3.0 <= c["elasticity"] <= -0.3 for c in cats.values())
    assert any(c["source"] == "your sales" for c in cats.values())
    i = {c: k for k, c in enumerate(d["cols"])}
    row = d["products"][0]
    assert row[i["price_egp"]] >= 0 and row[i["case_size"]] >= 1 and row[i["fc_13w"]] >= row[i["fc_4w"]] - 1e-6
    assert client.get("/api/whatif/data", headers=h).json()["run_id"] == d["run_id"]      # served from the cache


def test_profit_leakage(client):
    h = login(client)
    r = client.get("/api/leakage?days=90", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    keys = {lk["key"] for lk in d["leaks"]}
    assert {"below_cost", "deep_discounts", "stockouts", "stuck_stock"} <= keys
    assert d["lost_egp"] > 0 and d["at_risk_egp"] > 0 and 0 < d["lost_pct_of_sales"] < 100
    assert all(lk["items"] for lk in d["leaks"]) and all(lk["link"].startswith("/") for lk in d["leaks"])
    assert client.get("/api/leakage?days=3", headers=h).status_code == 422


def test_weekly_monthly_and_annual_reports(client):
    h = login(client)
    week = client.get("/api/reports?period=week", headers=h).json()
    assert week["period"] == "week" and not week["partial"] and len(week["breakdown"]) == 7
    assert date.fromisoformat(week["start"]).weekday() == 5                        # Saturday to Friday, like the forecasts
    assert week["totals"]["sales_egp"] > 0 and week["change_pct"] is not None and week["last_year"] is not None
    assert week["next_start"] is not None and week["periods"][0]["start"] > week["start"]   # the running week is listed too
    month = client.get("/api/reports?period=month&start=2025-03-15", headers=h).json()
    assert month["start"] == "2025-03-01" and month["end"] == "2025-03-31" and len(month["breakdown"]) == 31
    assert sum(b["sales_egp"] for b in month["breakdown"]) == pytest.approx(month["totals"]["sales_egp"], abs=1)
    assert month["top_products"] and month["by_category"] and month["highlights"]
    year = client.get("/api/reports?period=year", headers=h).json()
    assert len(year["breakdown"]) == 12 and year["last_year"] is None and year["previous"] is not None
    assert client.get("/api/reports?period=day", headers=h).status_code == 422
    x = client.get("/api/reports/export?period=month&start=2025-03-01", headers=h)
    assert x.status_code == 200 and x.content[:2] == b"PK"
    assert "monthly_report_2025-03-01" in x.headers["content-disposition"]
    empty = signup(client, "reports.new@example.com", store="Empty Store")
    assert client.get("/api/reports?period=week", headers=empty).status_code == 409


def _paymob_on(monkeypatch):
    """Turn Paymob on with test keys and fake its intention endpoint (no network in tests)."""
    import dataclasses
    from app.services import paymob
    fake = dataclasses.replace(paymob.settings, paymob_secret_key="egy_sk_test_abc", paymob_public_key="egy_pk_test_xyz",
                               paymob_hmac_secret="HMACSECRET", paymob_integration_ids=("4567", "4568"))
    monkeypatch.setattr(paymob, "settings", fake)
    sent = {}

    class Resp:
        status_code = 200
        text = ""

        @staticmethod
        def json():
            return {"id": "pi_test_123", "client_secret": "egy_csk_test_999"}

    def post(url, json, headers, timeout):
        sent.update(url=url, body=json, headers=headers)
        return Resp()
    monkeypatch.setattr(paymob.httpx, "post", post)
    return paymob, sent


def _paymob_txn(amount_cents, success=True, txn_id=9001):
    return {"amount_cents": amount_cents, "created_at": "2026-12-07T12:00:00.000000", "currency": "EGP", "error_occured": False,
            "has_parent_transaction": False, "id": txn_id, "integration_id": 4567, "is_3d_secure": True, "is_auth": False,
            "is_capture": False, "is_refunded": False, "is_standalone_payment": True, "is_voided": False, "owner": 302,
            "pending": False, "success": success, "source_data": {"pan": "2346", "sub_type": "MasterCard", "type": "card"}}


def test_billing_paid_online_through_paymob(client, monkeypatch):
    owner = signup(client, "paymob.owner@example.com", name="Mona Adel", store="Paymob Store")
    assert client.get("/api/billing", headers=owner).json()["online_payment"] == {"enabled": False, "test_mode": False}
    inv = client.post("/api/billing/plan", headers=owner, json={"plan": "Basic"}).json()["invoice"]
    assert client.post(f"/api/billing/invoices/{inv['id']}/checkout", headers=owner).status_code == 503   # not set up yet

    paymob, sent = _paymob_on(monkeypatch)
    assert client.get("/api/billing", headers=owner).json()["online_payment"] == {"enabled": True, "test_mode": True}
    r = client.post(f"/api/billing/invoices/{inv['id']}/checkout", headers=owner)
    assert r.status_code == 200, r.text
    assert r.json()["checkout_url"] == ("https://accept.paymob.com/unifiedcheckout/?publicKey=egy_pk_test_xyz"
                                        "&clientSecret=egy_csk_test_999")
    body = sent["body"]
    assert sent["headers"]["Authorization"] == "Token egy_sk_test_abc"
    assert body["amount"] == 49900 and body["currency"] == "EGP" and body["payment_methods"] == [4567, 4568]
    assert body["special_reference"] == inv["number"] and body["billing_data"]["first_name"] == "Mona"
    assert body["redirection_url"].endswith("/api/billing/paymob/return")

    # a forged result is ignored
    txn = _paymob_txn(49900)
    flat = paymob.processed_fields({**txn, "order": 777})
    bad = client.get("/api/billing/paymob/return", params={**{k: str(v).lower() if isinstance(v, bool) else v for k, v in flat.items()},
                                                          "merchant_order_id": inv["number"], "hmac": "0" * 128},
                     follow_redirects=False)
    assert bad.status_code == 302 and bad.headers["location"].endswith("/#/billing?payment=unverified")
    assert client.get("/api/billing", headers=owner).json()["plan"] == "Free"

    # a declined card leaves the invoice open
    declined = _paymob_txn(49900, success=False, txn_id=9000)
    payload = {"type": "TRANSACTION", "obj": {**declined, "order": {"id": 776, "merchant_order_id": inv["number"]}}}
    sig = paymob.signature(paymob.processed_fields(payload["obj"]))
    assert client.post(f"/api/billing/paymob/callback?hmac={sig}", json=payload).json()["result"] == "failed"
    assert client.post(f"/api/billing/paymob/callback?hmac={'1' * 128}", json=payload).status_code == 403

    # the signed browser return (flattened keys) marks it paid, even when Paymob cannot reach the server
    q = {k: ("true" if v is True else "false" if v is False else v) for k, v in flat.items()}
    q.update(merchant_order_id=inv["number"], hmac=paymob.signature(flat))
    ok = client.get("/api/billing/paymob/return", params=q, follow_redirects=False)
    assert ok.headers["location"].endswith("/#/billing?payment=success")
    b = client.get("/api/billing", headers=owner).json()
    assert b["plan"] == "Basic" and b["paid_until"] is not None
    paid = b["invoices"][0]
    assert paid["status"] == "paid" and paid["payment_method"] == "paymob" and paid["payment_reference"] == "txn:9001"

    # the server callback arriving afterwards changes nothing
    payload = {"type": "TRANSACTION", "obj": {**txn, "order": {"id": 777, "merchant_order_id": inv["number"]}}}
    sig = paymob.signature(paymob.processed_fields(payload["obj"]))
    assert client.post(f"/api/billing/paymob/callback?hmac={sig}", json=payload).json()["result"] == "success"
    assert client.get("/api/billing", headers=owner).json()["paid_until"] == b["paid_until"]


def test_paymob_wrong_amount_is_not_accepted(client, monkeypatch):
    paymob, _ = _paymob_on(monkeypatch)
    owner = signup(client, "paymob.amount@example.com", store="Amount Store")
    inv = client.post("/api/billing/plan", headers=owner, json={"plan": "Pro"}).json()["invoice"]
    obj = {**_paymob_txn(100), "order": {"id": 778, "merchant_order_id": inv["number"]}}
    sig = paymob.signature(paymob.processed_fields(obj))
    r = client.post(f"/api/billing/paymob/callback?hmac={sig}", json={"type": "TRANSACTION", "obj": obj})
    assert r.json()["result"] == "failed" and client.get("/api/billing", headers=owner).json()["plan"] == "Free"


def test_staff_cannot_change_the_plan(client):
    assert client.post("/api/billing/plan", headers=login(client, "staff@decisionai.app"), json={"plan": "Basic"}).status_code == 403


def login_as(client, email, password):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def fake_claude(extract: dict | None = None, mapping: dict | None = None):
    import json as _json

    def call(content, system, **kw):
        if "read photos and PDFs" in system:
            return _json.dumps(extract)
        if "match the columns" in system:
            return _json.dumps(mapping)
        return _json.dumps({"en": "November sales were EGP 95.", "ar": "مبيعات نوفمبر 95 جنيه."})
    return call


def _ai_on(monkeypatch, **kw):
    from app.routers import uploads as up_router
    from app.services import ai_reader
    monkeypatch.setattr(ai_reader, "ai_enabled", lambda: True)
    monkeypatch.setattr(up_router, "ai_enabled", lambda: True)
    monkeypatch.setattr(ai_reader, "call_claude", fake_claude(**kw))


def test_photo_upload_needs_ai_key(client):
    h = signup(client, "photo.off@example.com", store="Photo Off")
    r = client.post("/api/uploads", files={"file": ("receipt.jpg", b"\xff\xd8\xff\xe0 fake photo")}, headers=h)
    assert r.status_code == 422 and "ANTHROPIC_API_KEY" in r.json()["detail"]


def test_photo_of_receipt_and_stock_count_read_by_ai(client, monkeypatch):
    h = signup(client, "photo.on@example.com", store="Photo Store")
    rows = [{"date": "05/11/2025", "invoice_id": "77", "product_name": "قلم", "quantity": 3, "unit_price": 5},
            {"date": "05/11/2025", "invoice_id": "77", "product_name": "كوب", "quantity": 4, "unit_price": 20},
            {"date": "05/11/2025", "invoice_id": "77", "product_name": "Delivery", "quantity": 1, "unit_price": 30}]
    _ai_on(monkeypatch, extract={"kind": "sales", "rows": rows, "note": "A hand-written receipt"})
    r = client.post("/api/uploads", files={"file": ("receipt.jpg", b"\xff\xd8\xff\xe0 fake photo")}, headers=h)
    assert r.status_code == 201, r.text
    up = r.json()
    assert up["detected_format"] == "read by AI (photo)" and up["lines"] == 3 and up["net_sales_egp"] == 125
    assert up["report"]["checks"]["new_products"] == 2 and up["report"]["checks"]["ai_reader_note"] == "A hand-written receipt"
    assert up["report"]["insights"]["net_sales_egp"] == 95 and up["report"]["ai_note"]["ar"]
    _ai_on(monkeypatch, extract={"kind": "stock", "rows": [{"description": "قلم", "stock_on_hand": 40},
                                                           {"description": "Unknown thing", "stock_on_hand": 2}]})
    r = client.post("/api/uploads", files={"file": ("count.png", b"\x89PNG\r\n\x1a\n fake")}, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["kind"] == "stock" and r.json()["lines"] == 1 and r.json()["report"]["rows_skipped"] == 1


def test_unclear_spreadsheet_read_by_ai_without_asking(client, monkeypatch):
    h = signup(client, "cols.ai@example.com", store="Cols AI")
    _ai_on(monkeypatch, mapping={"kind": "sales", "confidence": 0.85, "note": "Sales by day",
                                 "mapping": {"date": "A", "product_name": "B", "quantity": "C", "unit_price": "D"}})
    weird = b"A,B,C,D\n2025-11-01,Pen,3,5\n2025-11-02,Cup,4,20\n"
    r = client.post("/api/uploads", files={"file": ("export.csv", weird)}, headers=h)
    assert r.status_code == 201, r.text
    assert r.json()["detected_format"] == "columns read by AI" and r.json()["lines"] == 2
    assert len(client.get("/api/uploads/mappings", headers=h).json()["mappings"]) == 1
    _ai_on(monkeypatch, mapping={"kind": "sales", "confidence": 0.3, "note": "Not sure",
                                 "mapping": {"date": "X1"}})
    r = client.post("/api/uploads", files={"file": ("other.csv", b"X1,X2,X3\n2025-11-01,a,b\n")}, headers=h)
    assert r.json()["status"] == "needs_mapping" and r.json()["report"]["ai_note"] == "Not sure"


def test_season_calendar_admin_can_confirm_dates(client):
    owner, admin = login(client), login(client, "admin@decisionai.app")
    cal_view = client.get("/api/admin/calendar", headers=owner).json()
    assert cal_view["can_edit"] is False and cal_view["sync"]["feed"] is False
    keys = {(d["key"], d["year"]): d for d in cal_view["dates"]}
    assert any(d["source"] == "computed" for d in cal_view["dates"])
    assert client.put("/api/admin/calendar/ramadan_start/2026", json={"date": "2026-02-18"}, headers=owner).status_code == 403
    r = client.put("/api/admin/calendar/ramadan_start/2026", json={"date": "2026-02-18", "note": "test"}, headers=admin)
    assert r.status_code == 200, r.text
    row = next(d for d in r.json()["dates"] if d["key"] == "ramadan_start" and d["year"] == 2026)
    assert row["date"] == "2026-02-18" and row["source"] == "admin"
    ev = {e["event"]: e for e in client.get("/api/forecasts", headers=owner).json()["upcoming_events"]}
    assert ev["Ramadan"]["start"] == "2026-02-18"                       # every screen uses the new date at once
    r = client.put("/api/admin/calendar/ramadan_start/2026", json={"date": None}, headers=admin)
    row = next(d for d in r.json()["dates"] if d["key"] == "ramadan_start" and d["year"] == 2026)
    assert row["date"] == "2026-02-19" and row["source"] == "official"
    assert client.put("/api/admin/calendar/nope/2026", json={"date": "2026-01-01"}, headers=admin).status_code == 404
    assert client.post("/api/admin/calendar/sync", headers=admin).json()["status"] == "off"   # no feed in the tests
    assert len(keys) > 10


def test_voice_guide_is_remembered(client):
    h = signup(client, "guide@example.com", store="Guide Store")
    assert not client.get("/api/auth/me", headers=h).json()["preferences"].get("guide_done")
    assert client.put("/api/profile", json={"guide_done": True}, headers=h).status_code == 200
    assert client.get("/api/auth/me", headers=h).json()["preferences"]["guide_done"] is True


def test_market_impact_follows_the_shop_type(client):
    owner = login(client)
    r = client.get("/api/market/impact", headers=owner)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["profile"]["business_type"] == "Home and kitchen" and d["profile"]["group"] == "Home"
    assert all({"en", "ar", "tone", "kind"} <= set(i) for i in d["items"])


def test_market_data_for_every_shop_and_admin_updates(client):
    owner, admin = login(client), login(client, "admin@decisionai.app")
    m = client.get("/api/market", headers=owner).json()
    ind = {i["key"]: i for i in m["indicators"]}
    assert ind["fuel_92"]["value"] == 24.5 and ind["cbe_deposit"]["value"] == 20.0     # announced values from the start
    assert m["live"] is False                                                           # no fetching in the tests
    body = {"value": 21.0, "as_of": "2026-12-17", "note": "MPC 17 Dec 2026"}
    assert client.put("/api/admin/market/cbe_deposit", json=body, headers=owner).status_code == 403
    r = client.put("/api/admin/market/cbe_deposit", json=body, headers=admin)
    assert r.status_code == 200, r.text
    ind = {i["key"]: i for i in r.json()["indicators"]}
    assert ind["cbe_deposit"]["value"] == 21.0 and ind["cbe_deposit"]["source"] == "admin"
    assert client.put("/api/admin/market/usd_egp", json=body, headers=admin).status_code == 422     # live values are fetched
    assert client.put("/api/admin/market/nope", json=body, headers=admin).status_code == 404
    assert client.put("/api/admin/market/inflation", json={**body, "value": -1}, headers=admin).status_code == 422
