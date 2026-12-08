"""Removing a store takes all its data and leaves other stores alone."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app import db as dbmod
from app.db import Base, init_db
from app.models import Store, User
from app.services.remove_store import remove_store


@pytest.fixture(scope="module")
def client():
    init_db()
    from app.main import app
    with TestClient(app) as c:
        yield c


def signup(client, email, store):
    r = client.post("/api/auth/signup", json={"name": "Omar Nabil", "store_name": store, "email": email, "password": "FirstPass123"})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _rows(db, store_id):
    n = 0
    for t in Base.metadata.sorted_tables:
        if "store_id" in t.c:
            n += db.scalar(select(func.count()).select_from(t).where(t.c.store_id == store_id))
    return n


def test_remove_store_takes_everything_and_only_that_store(client):
    gone = signup(client, "remove.me@example.com", "Store To Remove")
    keep = signup(client, "keep.me@example.com", "Store To Keep")
    sales = b"Invoice,Date,Product,Quantity,Unit price\nINV-1,2025-11-01,Pen,3,5\nINV-2,2025-11-02,Cup,4,20\n"
    for h in (gone, keep):
        assert client.post("/api/uploads", files={"file": ("nov.csv", sales)}, headers=h).status_code == 201
        a = client.post("/api/credit/accounts", json={"name": "Om Youssef"}, headers=h).json()["id"]
        client.post(f"/api/credit/accounts/{a}/entries", json={"kind": "credit", "amount_egp": 100}, headers=h)
    with dbmod.SessionLocal() as db:
        sid = db.scalar(select(User.store_id).where(User.email == "remove.me@example.com"))
        kid = db.scalar(select(User.store_id).where(User.email == "keep.me@example.com"))
        before_keep = _rows(db, kid)
        assert _rows(db, sid) > 0
        removed = remove_store(db, sid)
        assert removed["stores"] == 1 and removed["users"] == 1 and removed["sales_lines"] == 2
        assert _rows(db, sid) == 0 and db.get(Store, sid) is None
        assert _rows(db, kid) == before_keep
    assert client.post("/api/auth/login", json={"email": "remove.me@example.com", "password": "FirstPass123"}).status_code == 401
    assert client.get("/api/credit", headers=keep).json()["total_owed_egp"] == 100
