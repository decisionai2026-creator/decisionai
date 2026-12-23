"""Shopify and Odoo connections against fake servers that answer like the documented APIs."""
import json
import xmlrpc.client
from datetime import datetime

import httpx
import pytest
from sqlalchemy import select

from app import db as dbmod
from app.db import init_db
from app.models import Delivery, Integration, Product, ProductVariant, SalesLine, Stock, Store, Supplier, SupplierContact
from app.services.connect import odoo as odoo_mod
from app.services.connect.odoo import Odoo, odoo_url
from app.services.connect.shopify import Shopify, shop_domain
from app.services.connect.sync import claim, save_bundle, sync
from app.services.connect.vault import ConnectError, seal, unseal


def money(v):
    return {"shopMoney": {"amount": str(v)}}


def variant(i, sku, size, colour="Black", title="Linen Shirt", qty=5, cost="200"):
    return {"legacyResourceId": str(i), "sku": sku, "price": "500", "inventoryQuantity": qty,
            "selectedOptions": [{"name": "Size", "value": size}, {"name": "Color", "value": colour}],
            "inventoryItem": {"unitCost": {"amount": cost} if cost else None, "tracked": True},
            "product": {"title": title, "productType": "Shirts", "status": "ACTIVE"}}


def line(i, sku, qty=1, now=None, price=450):
    return {"quantity": qty, "currentQuantity": qty if now is None else now, "sku": sku, "name": sku, "title": sku,
            "discountedUnitPriceAfterAllDiscountsSet": money(price), "variant": {"legacyResourceId": str(i)}}


def order(n, items, fin="PAID", ful="FULFILLED", cancelled=None, gate="Cash on Delivery (COD)", refunds=(), more=False, ship=50):
    return {"id": f"gid://shopify/Order/{n}", "name": f"#{n}", "processedAt": "2026-12-01T22:30:00Z", "updatedAt": "2026-12-02T10:00:00Z",
            "cancelledAt": cancelled, "displayFinancialStatus": fin, "displayFulfillmentStatus": ful, "paymentGatewayNames": [gate], "sourceName": "web",
            "currentTotalPriceSet": money(500), "totalPriceSet": money(500), "totalShippingPriceSet": money(ship),
            "refunds": [{"createdAt": r} for r in refunds], "customer": {"legacyResourceId": "77"}, "shippingAddress": {"province": "الجيزة"},
            "lineItems": {"pageInfo": {"hasNextPage": more, "endCursor": "L1"}, "nodes": items}}


class FakeShopify:
    def __init__(self, variants, orders, scopes=("read_products", "read_inventory", "read_orders"), currency="EGP", deny_people=False, max_first=10):
        self.variants, self.orders, self.scopes, self.currency = variants, orders, scopes, currency
        self.deny_people, self.max_first, self.queries, self.busy = deny_people, max_first, [], 1

    def __call__(self, req: httpx.Request) -> httpx.Response:
        assert req.url.host == "nour.myshopify.com"
        if req.url.path == "/admin/oauth/access_token":
            ok = b"client_secret=right-secret" in req.content and b"grant_type=client_credentials" in req.content
            return httpx.Response(200, json={"access_token": "day-token", "expires_in": 86399}) if ok else httpx.Response(400, json={"error": "invalid_client"})
        assert req.headers["X-Shopify-Access-Token"] == "day-token"
        body = json.loads(req.content)
        q, v = body["query"], body["variables"]
        assert "mutation" not in q                                                                     # it only ever reads
        self.queries.append((q, v))
        if self.busy:
            self.busy -= 1
            return httpx.Response(200, json={"errors": [{"message": "Throttled", "extensions": {"code": "THROTTLED"}}]})
        if q.startswith("{shop"):
            return httpx.Response(200, json={"data": {"shop": {"name": "Nour", "currencyCode": self.currency},
                                                      "currentAppInstallation": {"accessScopes": [{"handle": s} for s in self.scopes]}}})
        if "productVariants" in q:
            k = int(v["after"] or 0)
            return httpx.Response(200, json={"data": {"productVariants": {"nodes": self.variants[k:k + 2], "pageInfo": {
                "hasNextPage": k + 2 < len(self.variants), "endCursor": str(k + 2)}}}})
        if "order(id" in q:
            return httpx.Response(200, json={"data": {"order": {"lineItems": {"nodes": [line(2, "LS-M", 3)], "pageInfo": {"hasNextPage": False, "endCursor": None}}}}})
        if self.deny_people and "customer{" in q:
            return httpx.Response(200, json={"errors": [{"message": "not approved", "extensions": {"code": "ACCESS_DENIED"}}]})
        if v["first"] > self.max_first:
            return httpx.Response(200, json={"errors": [{"message": "cost", "extensions": {"code": "MAX_COST_EXCEEDED"}}]})
        return httpx.Response(200, json={"data": {"orders": {"nodes": self.orders, "pageInfo": {"hasNextPage": False, "endCursor": None}}}})


VARIANTS = [variant(1, "ls-s", "S"), variant(2, "LS-M", "M"), variant(3, "", "L", qty=-2), variant(4, "LS-M", "XL", cost=None)]


def shopify(fake, secret="right-secret"):
    return Shopify("nour", "cid", secret, transport=httpx.MockTransport(fake), wait=lambda s: None)


@pytest.fixture
def store():
    init_db()
    with dbmod.SessionLocal() as db:
        st = Store(name="Nour Fashion")
        db.add(st)
        db.commit()
        yield db, st.id


def test_only_shopify_addresses_are_called():
    assert shop_domain("https://Nour.myshopify.com/admin") == "nour.myshopify.com"
    assert shop_domain("https://admin.shopify.com/store/nour-eg/products") == "nour-eg.myshopify.com"
    for bad in ("evil.com", "nour.myshopify.com.evil.com", "localhost:8000", "a@b.myshopify.com", ""):
        with pytest.raises(ConnectError):
            shop_domain(bad)


def test_the_key_is_encrypted():
    box = seal("shpat_very_secret")
    assert "secret" not in box and unseal(box) == "shpat_very_secret"


def test_shopify_orders_become_sales():
    fake = FakeShopify(VARIANTS, [
        order(1001, [line(1, "ls-s", 2)]),
        order(1002, [line(2, "LS-M", 2, now=1)], refunds=["2026-12-05T09:00:00Z"]),
        order(1003, [line(2, "LS-M")], cancelled="2026-12-04T09:00:00Z", fin="PENDING"),               # shipped, then came back
        order(1004, [line(3, "")], fin="PENDING"),                                                     # shipped, cash not in yet
        order(1005, [line(1, "ls-s")], fin="PENDING", ful="UNFULFILLED"),                              # not shipped yet
        order(1006, [line(1, "ls-s")], cancelled="2026-12-02T09:00:00Z", fin="VOIDED", ful="UNFULFILLED"),
        order(1007, [line(1, "ls-s")], more=True, gate="Paymob", ship=0)])
    b = shopify(fake).fetch(datetime(2026, 11, 1))
    by = {}
    for ln in b.lines:
        by.setdefault(ln["record_id"], []).append(ln)
    assert set(by) == {"1001", "1002", "1004", "1007"} and len(b.seen_orders) == 7
    sale = by["1001"][0]
    assert (sale["product_id"], sale["quantity"], sale["line_total_egp"]) == ("LS-S", 2, 900)
    assert sale["invoice_datetime"] == datetime(2026, 12, 2, 0, 30)                                    # Cairo time, the next day
    assert sale["governorate"] == "Giza" and sale["payment_method"] == "Cash on delivery"
    back = next(ln for ln in by["1002"] if ln["line_type"] == "return")
    assert back["quantity"] == -1 and back["invoice_datetime"].date().isoformat() == "2026-12-05"
    assert sum(ln["quantity"] for ln in by["1007"] if ln["line_type"] == "sale") == 4                  # the second page of lines too
    assert by["1004"][0]["product_id"] == "SH-3"                                                       # a variant with no code
    st = {d["order_id"]: d["status"] for d in b.deliveries}
    assert st == {"1001": "delivered", "1002": "delivered", "1003": "refused", "1004": "pending", "1005": "pending", "1006": "dropped", "1007": "delivered"}
    codes = [p["product_id"] for p in b.products]
    assert codes == ["LS-S", "LS-M", "SH-3", "SH-4"]                                                   # a repeated code gets its own
    assert b.stock["SH-3"] == (0, None) and "sixty_days" in b.notes
    assert {v["size"] for v in b.variants} == {"S", "M", "L", "XL"} and b.variants[0]["style"] == "Linen Shirt"
    assert any("updated_at:>='2026-11-01T00:00:00Z'" == v.get("q") for _, v in fake.queries)


def test_shopify_without_access_to_customer_data_still_works():
    fake = FakeShopify(VARIANTS, [order(1001, [line(1, "ls-s")])], deny_people=True)
    b = shopify(fake).fetch(None)
    assert "no_customer_data" in b.notes and len([ln for ln in b.lines if ln["line_type"] == "sale"]) == 1


@pytest.mark.parametrize("kw,secret,word", [({}, "wrong-secret", "Client ID"), ({"scopes": ("read_products",)}, "right-secret", "read_orders"),
                                            ({"currency": "USD"}, "right-secret", "USD")])
def test_shopify_problems_are_explained(kw, secret, word):
    with pytest.raises(ConnectError, match=word):
        shopify(FakeShopify([], [], **kw), secret).check()


def _connect(db, sid, kind="shopify"):
    i = Integration(store_id=sid, kind=kind, address="x", secret_enc="", account={})
    db.add(i)
    db.commit()
    return i


def test_sync_twice_does_not_double_and_follows_changes(store):
    db, sid = store
    when = datetime(2026, 12, 2, 1, 0)
    line_of = dict(line_type="sale", product_id="LS-S", unit_price_egp=450, unit_cost_egp=0, store_id=sid, quantity=2, line_total_egp=900)
    db.add(SalesLine(source="Upload", record_id="1001", invoice_datetime=when, **line_of))                          # the same order from a file
    db.add(SalesLine(source="Upload", record_id="1002", invoice_datetime=datetime(2024, 1, 1), **line_of))          # a till invoice with the same number
    db.add(Product(store_id=sid, product_id="SH-4", description="old", category="My group", unit_cost_egp=180))
    db.commit()
    i = _connect(db, sid)
    fake = FakeShopify(VARIANTS, [order(1001, [line(1, "ls-s", 2)]), order(1002, [line(2, "LS-M", 1)])])
    assert claim(db, i) and not claim(db, i)                                                                         # one at a time
    r = sync(db, i.id, shopify(fake), analyse=False)
    assert r.status == "ok", r.error
    total = lambda: sorted((s.source, s.record_id, s.quantity) for s in db.scalars(select(SalesLine).where(SalesLine.store_id == sid, SalesLine.line_type == "sale")))
    want = [("Shopify", "1001", 2), ("Shopify", "1002", 1), ("Upload", "1002", 2)]
    assert total() == want
    sync(db, i.id, shopify(fake), analyse=False)
    assert total() == want
    p = db.get(Product, (sid, "SH-4"))
    assert p.unit_cost_egp == 180 and p.category == "Shirts"                                                         # a cost typed by hand is kept
    assert db.get(ProductVariant, (sid, "LS-M")).size == "M" and db.get(Stock, (sid, "LS-S")).stock_on_hand == 5
    fake.orders = [order(1001, [line(1, "ls-s", 2)], cancelled="2026-12-09T00:00:00Z")]
    sync(db, i.id, shopify(fake), analyse=False)
    assert total() == want[1:] and db.get(Delivery, (sid, "1001")).status == "refused"


def test_failed_sync_changes_nothing_and_says_why(store):
    db, sid = store
    i = _connect(db, sid)
    r = sync(db, i.id, shopify(FakeShopify([], []), "wrong-secret"), analyse=False)
    assert r.status == "failed" and "Client ID" in r.error and r.synced_to is None


# ---- Odoo ----
class FakeOdoo:
    """The same small database behind both of Odoo's APIs."""

    def __init__(self, version="19.0", currency="EGP"):
        self.version, self.created = version, []
        self.tables = {
            "res.company": [{"id": 1, "name": "Nour", "currency_id": [70, currency]}],
            "product.product": [
                {"id": 11, "default_code": "LS-S", "display_name": "[LS-S] Linen Shirt (S)", "name": "Linen Shirt", "categ_id": [4, "All / Shirts"], "standard_price": 200.0,
                 "lst_price": 500.0, "qty_available": 7.0, "incoming_qty": 3.0, "product_tmpl_id": [5, "Linen Shirt"], "product_template_attribute_value_ids": [91]},
                {"id": 12, "default_code": False, "display_name": "Linen Shirt (M)", "name": "Linen Shirt", "categ_id": [1, "All"], "standard_price": 0.0,
                 "lst_price": 500.0, "qty_available": -1.0, "incoming_qty": 0.0, "product_tmpl_id": [5, "Linen Shirt"], "product_template_attribute_value_ids": [92]}],
            "product.template.attribute.value": [{"id": 91, "name": "S", "attribute_id": [3, "Size"]}, {"id": 92, "name": "M", "attribute_id": [3, "Size"]}],
            "product.supplierinfo": [{"id": 1, "partner_id": [30, "Delta Textiles"], "product_tmpl_id": [5, "x"], "product_id": False, "delay": 10}],
            "res.partner": [{"id": 30, "name": "Delta Textiles", "city": "Mahalla", "phone": False}],
            "pos.order": [{"id": 1, "name": "Shop/0001", "date_order": "2026-12-01 10:00:00", "partner_id": False, "state": "done"}],
            "pos.order.line": [{"id": 1, "order_id": [1, "a"], "product_id": [11, "a"], "qty": 2.0, "price_subtotal_incl": 900.0},
                               {"id": 2, "order_id": [1, "a"], "product_id": [12, "a"], "qty": -1.0, "price_subtotal_incl": -450.0},
                               {"id": 3, "order_id": [1, "a"], "product_id": [99, "Tip"], "qty": 1.0, "price_subtotal_incl": 20.0}],
            "sale.order": [{"id": 8, "name": "S00008", "date_order": "2026-12-03 10:00:00", "partner_id": [44, "x"], "state": "sale"},
                           {"id": 9, "name": "S00009", "date_order": "2026-12-03 10:00:00", "partner_id": [44, "x"], "state": "cancel"}],
            "sale.order.line": [{"id": 1, "order_id": [8, "a"], "product_id": [11, "a"], "product_uom_qty": 1.0, "price_total": 450.0},
                                {"id": 2, "order_id": [9, "a"], "product_id": [11, "a"], "product_uom_qty": 1.0, "price_total": 450.0}],
            "purchase.order": [{"id": 55, "name": "P00055"}]}

    def run(self, model, method, domain=None, vals=None, offset=0):
        assert method in ("search_read", "create")
        if method == "create":
            assert model == "purchase.order"
            self.created += vals
            return [55]
        rows = self.tables[model]
        for f, op, v in domain or []:
            if op == "in" and f in ("order_id", "id"):
                rows = [r for r in rows if (r[f][0] if isinstance(r[f], list) else r[f]) in v]
        return rows[offset:]

    def __call__(self, req):
        assert req.url.host == "nour.odoo.com"
        if req.url.path.startswith("/json/2/"):
            if req.headers["authorization"] != "bearer right-key-123":
                return httpx.Response(401, json={"message": "Invalid apikey"})
            assert req.headers["x-odoo-database"] == "nour"
            _, _, _, model, method = req.url.path.split("/")
            d = json.loads(req.content)
            return httpx.Response(200, json=self.run(model, method, d.get("domain"), d.get("vals_list"), d.get("offset", 0)))
        params, name = xmlrpc.client.loads(req.content)
        if name == "version":
            out = {"server_version": self.version}
        elif name == "authenticate":
            out = 2 if params[2] == "right-key-123" else False
        else:
            _, _, _, model, method, args, kw = params
            out = self.run(model, method, args[0] if method == "search_read" else None, args[0] if method == "create" else None, kw.get("offset", 0))
        return httpx.Response(200, content=xmlrpc.client.dumps((out,), methodresponse=True, allow_none=True).encode())


@pytest.fixture
def public(monkeypatch):
    monkeypatch.setattr(odoo_mod.socket, "getaddrinfo", lambda h, *a, **k: [(0, 0, 0, "", ({"inside.example.com": "10.0.0.5"}.get(h, "34.1.2.3"), 443))])


def odoo(fake, key="right-key-123"):
    return Odoo("nour.odoo.com", "nour", "me@example.com", key, transport=httpx.MockTransport(fake))


def test_odoo_addresses_inside_our_network_are_refused(public):
    assert odoo_url("https://nour.odoo.com/web#home") == "https://nour.odoo.com"
    for bad in ("http://nour.odoo.com", "https://inside.example.com", "ftp://x"):
        with pytest.raises(ConnectError):
            odoo_url(bad)


@pytest.mark.parametrize("version,api", [("19.0", "json2"), ("17.0", "xmlrpc"), ("saas~18.2", "xmlrpc")])
def test_odoo_data_comes_in_through_both_apis(public, store, version, api):
    db, sid = store
    c = odoo(FakeOdoo(version))
    b = c.fetch(datetime(2026, 11, 1))
    assert c.api == api
    assert [(ln["record_id"], ln["product_id"], ln["quantity"], ln["line_total_egp"], ln["line_type"]) for ln in b.lines] == [
        ("Shop/0001", "LS-S", 2, 900.0, "sale"), ("Shop/0001", "OD-12", -1, -450.0, "return"), ("S00008", "LS-S", 1, 450.0, "sale")]
    assert b.lines[0]["invoice_datetime"] == datetime(2026, 12, 1, 12, 0) and b.lines[0]["channel"] == "Showroom"
    assert b.stock == {"LS-S": (7.0, 3.0), "OD-12": (0.0, 0.0)}
    save_bundle(db, sid, b)
    p = db.get(Product, (sid, "LS-S"))
    assert (p.description, p.category, p.supplier_id, p.lead_time_days) == ("Linen Shirt (S)", "Shirts", "OD-30", 10)
    assert db.get(Supplier, (sid, "OD-30")).order_day == "Sunday" and db.get(SupplierContact, (sid, "OD-30")) is None
    assert db.get(ProductVariant, (sid, "OD-12")).size == "M"


def test_online_orders_are_not_counted_twice_when_shopify_is_connected(public, store):
    db, sid = store
    _connect(db, sid, "shopify")
    i = _connect(db, sid, "odoo")
    r = sync(db, i.id, odoo(FakeOdoo()), analyse=False)
    assert r.status == "ok" and "online_from_shopify" in r.report["notes"]
    assert {s.record_id for s in db.scalars(select(SalesLine).where(SalesLine.store_id == sid))} == {"Shop/0001"}


def test_odoo_wrong_key_and_currency(public):
    for v in ("19.0", "17.0"):
        with pytest.raises(ConnectError, match="API key"):
            odoo(FakeOdoo(v), "wrong-key-123").check()
    with pytest.raises(ConnectError, match="SAR"):
        odoo(FakeOdoo(currency="SAR")).check()


@pytest.mark.parametrize("version", ["19.0", "17.0"])
def test_draft_order_in_odoo(public, version):
    f = FakeOdoo(version)
    lines = [{"product_id": "LS-S", "qty": 12, "unit_cost_egp": 200.0}, {"product_id": "OD-12", "qty": 3, "unit_cost_egp": 210.0}]
    assert odoo(f).draft_order("OD-30", lines, "PO-0001") == "P00055"
    made = f.created[0]
    assert made["partner_id"] == 30 and "state" not in made                                            # Odoo makes it a draft
    assert [(x[2]["product_id"], x[2]["product_qty"]) for x in made["order_line"]] == [(11, 12), (12, 3)]
    with pytest.raises(ConnectError):
        odoo(f).draft_order("SUP01", lines, "PO-0002")
    with pytest.raises(ConnectError, match="NOPE"):
        odoo(f).draft_order("OD-30", [{"product_id": "NOPE", "qty": 1, "unit_cost_egp": 1}], "PO-0003")
