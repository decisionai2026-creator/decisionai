"""Undoing an upload: what it added goes, what it replaced comes back, and the user must confirm."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import db as dbmod
from app.db import init_db
from app.models import Product, SalesLine, User


@pytest.fixture(scope="module")
def client():
    init_db()
    from app.main import app
    with TestClient(app) as c:
        yield c


def signup(client, email, name="Omar Nabil", store="Omar Store"):
    r = client.post("/api/auth/signup", json={"name": name, "store_name": store, "email": email, "password": "FirstPass123"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}

SALES_A = b"Invoice,Date,Product,Quantity,Unit price\nINV-1,2025-11-01,Pen,3,5\nINV-2,2025-11-02,Cup,4,20\nINV-3,2025-11-03,Pen,1,5\n"
SALES_B = b"Invoice,Date,Product,Quantity,Unit price\nINV-1,2025-11-01,Pen,30,5\nINV-4,2025-11-05,Plate,2,50\n"


def _counts(store_id):
    with dbmod.SessionLocal() as db:
        lines = db.scalar(select(func.count()).select_from(SalesLine).where(SalesLine.store_id == store_id))
        total = db.scalar(select(func.coalesce(func.sum(SalesLine.line_total_egp), 0)).where(SalesLine.store_id == store_id))
        prods = set(db.scalars(select(Product.product_id).where(Product.store_id == store_id)).all())
    return lines, round(float(total), 2), prods


def _store(email):
    with dbmod.SessionLocal() as db:
        return db.scalar(select(User.store_id).where(User.email == email))


def test_undo_a_sales_file_and_a_re_upload(client):
    h = signup(client, "undo.sales@example.com", store="Undo Sales")
    a = client.post("/api/uploads", files={"file": ("nov.csv", SALES_A)}, headers=h)
    assert a.status_code == 201 and a.json()["kind"] == "sales" and a.json()["lines"] == 3, a.text
    store = _store("undo.sales@example.com")
    lines_a, total_a, prods_a = _counts(store)
    assert lines_a == 3 and total_a == 100

    b = client.post("/api/uploads", files={"file": ("nov-fixed.csv", SALES_B)}, headers=h).json()
    lines_b, total_b, prods_b = _counts(store)
    assert lines_b in (4, 5) and total_b != total_a and len(prods_b) == len(prods_a) + 1   # INV-1 replaced, Plate added

    check = client.get(f"/api/uploads/{b['id']}/undo", headers=h).json()
    assert check["can_undo"] and check["kind"] == "sales" and check["removes_lines"] == 2
    # the first "yes" alone is not enough: the server needs the second confirmation
    assert client.post(f"/api/uploads/{b['id']}/undo", json={}, headers=h).status_code == 400
    r = client.post(f"/api/uploads/{b['id']}/undo", json={"confirm": True}, headers=h)
    assert r.status_code == 200 and r.json()["undone"], r.text
    assert _counts(store) == (lines_a, total_a, prods_a)          # back exactly as after the first file
    listing = {u["id"]: u for u in client.get("/api/uploads", headers=h).json()["uploads"]}
    assert listing[b["id"]]["status"] == "undone"
    again = client.post(f"/api/uploads/{b['id']}/undo", json={"confirm": True}, headers=h)
    assert again.status_code == 409                               # already undone

    r = client.post(f"/api/uploads/{a.json()['id']}/undo", json={"confirm": True}, headers=h)
    assert r.status_code == 200
    lines, total, prods = _counts(store)
    assert lines == 0 and total == 0 and prods == set()           # products the file created are gone too


def test_undo_a_product_list_restores_the_old_list(client):
    h = signup(client, "undo.products@example.com", store="Undo Products")
    first = b"product_id,description,category,retail_price_egp\nA1,Pen,Stationery,5\nA2,Cup,Kitchen,20\n"
    second = b"product_id,description,category,retail_price_egp\nB1,Plate,Kitchen,50\n"
    one = client.post("/api/uploads", files={"file": ("products.csv", first)}, headers=h).json()
    store = _store("undo.products@example.com")
    two = client.post("/api/uploads", files={"file": ("products-new.csv", second)}, headers=h).json()
    assert one["kind"] == two["kind"] == "products"
    assert _counts(store)[2] == {"B1"}
    # an older list cannot be undone while a newer one replaced it
    old = client.get(f"/api/uploads/{one['id']}/undo", headers=h).json()
    assert not old["can_undo"] and "newer" in old["reason"]
    assert client.post(f"/api/uploads/{one['id']}/undo", json={"confirm": True}, headers=h).status_code == 409
    r = client.post(f"/api/uploads/{two['id']}/undo", json={"confirm": True}, headers=h)
    assert r.status_code == 200, r.text
    assert _counts(store)[2] == {"A1", "A2"}
    with dbmod.SessionLocal() as db:
        cup = db.get(Product, {"store_id": store, "product_id": "A2"})
        assert cup.description == "Cup" and cup.retail_price_egp == 20


def test_undo_rules(client):
    h = signup(client, "undo.rules@example.com", store="Undo Rules")
    other = signup(client, "undo.other@example.com", store="Other Store")
    up = client.post("/api/uploads", files={"file": ("nov.csv", SALES_A)}, headers=h).json()
    assert client.get(f"/api/uploads/{up['id']}/undo", headers=other).status_code == 404     # another store's upload
    weird = b"A,B,C,D\n2025-11-01,Pen,3,5\n"
    pending = client.post("/api/uploads", files={"file": ("export.csv", weird)}, headers=h).json()
    assert pending["status"] == "needs_mapping"
    r = client.post(f"/api/uploads/{pending['id']}/undo", json={"confirm": True}, headers=h)
    assert r.status_code == 200 and r.json()["deleted_record"]                                 # nothing saved: just removed
    assert pending["id"] not in [u["id"] for u in client.get("/api/uploads", headers=h).json()["uploads"]]


def test_products_list_with_blank_names_and_codes_is_saved(client):
    h = signup(client, "blank.names@example.com")
    csv = b"product_id,description,category,retail_price_egp\nFJ0001,Necklace 2.8g,Necklace,1825\nFJ0002,,Ring,\n,Lost row,Ring,10\n"
    r = client.post("/api/uploads", files={"file": ("products.csv", csv)}, headers=h)
    assert r.status_code == 201 and r.json()["kind"] == "products" and r.json()["lines"] == 2, r.text
