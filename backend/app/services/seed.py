"""Load the Decisionai v2 dataset as a demo store, with one user per role."""
from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Store, User
from ..security import hash_password
from .data import import_master, import_sales
from .runner import run_for_store

DEFAULT_ZIP = Path(os.getenv("DEMO_DATASET", Path(__file__).resolve().parents[3] / "data" / "Decisionai_Dataset_v2.zip"))
DEMO_USERS = [("Mohamed Elgebaly", "owner@decisionai.app", "owner"), ("Youssef Sherif", "manager@decisionai.app", "manager"),
              ("Wesal Mostafa", "staff@decisionai.app", "staff"), ("Ahmed Emad", "admin@decisionai.app", "admin")]


def _csv(z: zipfile.ZipFile, name: str, **kw) -> pd.DataFrame:
    member = next(m for m in z.namelist() if m.endswith(f"{name}.csv"))
    return pd.read_csv(io.BytesIO(z.read(member)), encoding="utf-8-sig", **kw)


def seed_demo(db: Session, zip_path: str | Path = DEFAULT_ZIP, password: str | None = None, run: bool = True,
              run_backtest: bool | None = None) -> Store:
    password = password or os.getenv("DEMO_PASSWORD", "Decisionai2026!")
    existing = db.scalars(select(User).where(User.email == DEMO_USERS[0][1])).first()
    if existing:
        return db.get(Store, existing.store_id)
    store = Store(name="Nile Home Store", business_type="Home and kitchen", city="Cairo", plan="Pro")
    db.add(store)
    db.flush()
    for name, email, role in DEMO_USERS:
        db.add(User(store_id=store.id, name=name, email=email, role=role, password_hash=hash_password(password),
                    preferences={"language": "en", "theme": "light"}))
    db.commit()
    with zipfile.ZipFile(zip_path) as z:
        products = _csv(z, "products", dtype={"product_id": str})
        import_master(db, store.id, "products", products)
        import_master(db, store.id, "suppliers", _csv(z, "suppliers"))
        import_master(db, store.id, "stock", _csv(z, "inventory_snapshot", dtype={"product_id": str}))
        import_master(db, store.id, "customers", _csv(z, "customers", dtype={"customer_id": str}))
        s = _csv(z, "sales_transactions", dtype={"invoice_id": str, "product_id": str, "customer_id": str})
    clean = pd.DataFrame({
        "source": "Dataset", "record_id": s.invoice_id, "original_invoice_id": "",
        "line_type": (s.quantity < 0).map({True: "return", False: "sale"}), "invoice_datetime": pd.to_datetime(s.invoice_datetime),
        "product_id": s.product_id, "quantity": s.quantity, "unit_price_egp": s.unit_price_egp, "line_total_egp": s.line_total_egp,
        "customer_id": s.customer_id.fillna(""), "payment_method": s.payment_method, "channel": s.channel,
        "governorate": s.governorate.fillna("")})
    import_sales(db, store.id, None, clean, products)
    from datetime import date
    from ..models import CreditAccount, CreditEntry, Supplier
    from .credit import demo_entries
    sup = [(x.supplier_id, x.supplier_name) for x in db.scalars(select(Supplier).where(Supplier.store_id == store.id)
                                                                 .order_by(Supplier.supplier_id).limit(2)).all()]
    for acc, lines in demo_entries(date.today(), sup):
        a = CreditAccount(store_id=store.id, **acc)
        db.add(a)
        db.flush()
        for e in lines:
            db.add(CreditEntry(account_id=a.id, store_id=store.id, **e))
    db.commit()
    if run:
        run_for_store(db, store.id, trigger="seed", run_backtest=run_backtest)
    return store
