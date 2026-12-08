from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.db import init_db

D = Path(__file__).parent / "data"
FILES = ["SIMULATED_egypt_jewellery_suppliers.csv", "egypt_jewellery_products_with_SIMULATED_cost.csv",
         "SIMULATED_egypt_jewellery_stock_2026-11-30.csv", "SIMULATED_egypt_jewellery_sales_2024-12_to_2026-11.csv"]


@pytest.mark.parametrize("order", [FILES, FILES[1:2], FILES[3:], FILES[:1], FILES[2:3]])
def test_jewel(order):
    init_db()
    from app.main import app
    import uuid
    with TestClient(app) as c:
        r = c.post("/api/auth/signup", json={"name": "Omar Nabil", "store_name": "Jewel Test Store", "email": f"j{uuid.uuid4().hex[:8]}@example.com", "password": "FirstPass123"})
        assert r.status_code == 201, r.text
        h = {"Authorization": f"Bearer {r.json()['token']}"}
        for f in order:
            r = c.post("/api/uploads", files={"file": (f, (D / f).read_bytes())}, headers=h)
            print(f, r.status_code, r.text[:400])
            assert r.status_code < 500, r.text
