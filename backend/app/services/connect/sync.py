"""Brings a connected store's data in: products, sizes, stock, suppliers, sales and deliveries, then runs the analysis."""
from __future__ import annotations

import logging
import threading
import time
from datetime import timedelta

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from ... import db as dbmod
from ...config import settings
from ...models import (Delivery, Integration, Product, ProductVariant, SalesLine, Stock, Supplier, SupplierContact)
from ..purchasing import on_the_way
from .bundle import Bundle
from .odoo import Odoo
from .shopify import Shopify, utcnow
from .vault import ConnectError, unseal

log = logging.getLogger(__name__)
STALE = timedelta(hours=2)          # a sync that never finished (the server restarted) may start again after this


def client_for(i: Integration):
    if i.kind == "shopify":
        return Shopify(i.address, i.account.get("client_id", ""), unseal(i.secret_enc))
    return Odoo(i.address, i.account.get("database", ""), i.account.get("login", ""), unseal(i.secret_enc), i.account.get("api", ""))


def _chunks(items, n=800):
    items = list(items)
    for k in range(0, len(items), n):
        yield items[k:k + n]


def save_bundle(db: Session, store_id: int, b: Bundle, stock_too: bool = True) -> dict:
    """Adds or updates; never empties a list. Details the shop filled in by hand are kept when the system has none."""
    have = {p.product_id: p for p in db.scalars(select(Product).where(Product.store_id == store_id))}
    added = 0
    for r in b.products:
        p = have.get(r["product_id"])
        if p is None:
            p = Product(store_id=store_id, product_id=r["product_id"], description=r["description"], category="Uncategorised",
                        category_ar="", supplier_id="", case_size=1, lead_time_days=7, unit_cost_egp=0, wholesale_price_egp=0,
                        retail_price_egp=0, status="Active")
            db.add(p)
            have[r["product_id"]] = p
            added += 1
        p.description = r["description"] or p.description
        p.category = r["category"] or p.category
        p.supplier_id = r.get("supplier_id") or p.supplier_id
        p.lead_time_days = r.get("lead") or p.lead_time_days
        p.unit_cost_egp = r["cost"] or p.unit_cost_egp
        if r["price"]:
            p.retail_price_egp = p.wholesale_price_egp = r["price"]
        p.status = "Active" if r["active"] else "Discontinued"
    db.flush()

    for v in b.variants:
        db.merge(ProductVariant(store_id=store_id, **v))
    for s in b.suppliers:
        phone = s.pop("phone", "")
        db.merge(Supplier(store_id=store_id, supplier_type="", order_day="Sunday", **s) if db.get(Supplier, (store_id, s["supplier_id"])) is None
                 else Supplier(store_id=store_id, **s))
        if phone and db.get(SupplierContact, (store_id, s["supplier_id"])) is None:
            db.add(SupplierContact(store_id=store_id, supplier_id=s["supplier_id"], phone=phone))
    if stock_too and b.stock:
        coming, today = on_the_way(db, store_id), utcnow().date()
        for code, (hand, order) in b.stock.items():
            db.merge(Stock(store_id=store_id, product_id=code, stock_on_hand=hand, snapshot_date=today,
                           on_order_qty=max(order or 0, coming.get(code, 0))))
    db.flush()

    # every order that was read replaces its earlier lines (it may have been edited, returned or cancelled since)
    for ids in _chunks(b.seen_orders):
        db.execute(delete(SalesLine).where(SalesLine.store_id == store_id, SalesLine.source == b.source, SalesLine.record_id.in_(ids)))
        db.execute(delete(Delivery).where(Delivery.store_id == store_id, Delivery.source == b.source.lower(), Delivery.order_id.in_(ids)))
    _drop_file_copies(db, store_id, b)
    cost = {k: p.unit_cost_egp for k, p in have.items()}
    for part in _chunks(b.lines, 5000):
        db.execute(insert(SalesLine), [{**ln, "store_id": store_id, "upload_id": None, "source": b.source,
                                        "unit_cost_egp": cost.get(ln["product_id"], 0.0)} for ln in part])
    refused = []
    for d in b.deliveries:
        old = db.get(Delivery, (store_id, d["order_id"]))
        if old is not None and old.source == "file" and old.status != "pending":     # the courier's file knows how it ended
            old.items, old.customer_id = d["items"] or old.items, d["customer_id"] or old.customer_id
            if old.status == "refused":
                refused.append(d["order_id"])
        elif d["status"] != "dropped":
            db.merge(Delivery(store_id=store_id, **d))
    db.flush()
    forget_refused(db, store_id, refused)
    db.commit()
    return {"products": len(b.products), "new_products": added, "sizes": len(b.variants), "orders": len(b.seen_orders),
            "sales_lines": len(b.lines), "deliveries": sum(d["status"] != "dropped" for d in b.deliveries),
            "suppliers": len(b.suppliers), "notes": b.notes}


def forget_refused(db: Session, store_id: int, order_ids: list[str]) -> int:
    """Orders the courier brought back were never sales, even while Shopify still shows them as shipped."""
    return sum(db.execute(delete(SalesLine).where(SalesLine.store_id == store_id, SalesLine.source == "Shopify",
                                                  SalesLine.record_id.in_(ids))).rowcount or 0 for ids in _chunks(order_ids))


def _drop_file_copies(db: Session, store_id: int, b: Bundle) -> None:
    """The same order may have come in earlier from an exported file: remove that copy (same number, within a day)."""
    when: dict[str, object] = {}
    for ln in b.lines:
        if ln["line_type"] != "return":
            when.setdefault(ln["record_id"], ln["invoice_datetime"])
    for ids in _chunks(when):
        rows = db.execute(select(SalesLine.id, SalesLine.record_id, SalesLine.invoice_datetime).where(
            SalesLine.store_id == store_id, SalesLine.source.in_(["Upload", "Online store"]), SalesLine.record_id.in_(ids))).all()
        gone = [i for i, rec, t in rows if abs((t - when[rec]).total_seconds()) <= 86400]
        for part in _chunks(gone):
            db.execute(delete(SalesLine).where(SalesLine.id.in_(part)))


def claim(db: Session, i: Integration) -> bool:
    """One sync at a time for each connection."""
    db.refresh(i)
    if i.status == "syncing" and i.started_at and utcnow() - i.started_at < STALE:
        return False
    i.status, i.started_at, i.error = "syncing", utcnow(), ""
    db.commit()
    return True


def sync(db: Session, integration_id: int, client=None, analyse: bool = True) -> Integration:
    """Runs a claimed sync. Problems are saved on the connection, where the owner reads them."""
    i = db.get(Integration, integration_id)
    began, store_id = utcnow(), i.store_id
    try:
        others = {x.kind for x in db.scalars(select(Integration).where(Integration.store_id == store_id))}
        since = i.synced_to - timedelta(minutes=10) if i.synced_to else None
        c = client or client_for(i)
        if i.kind == "odoo":
            b = c.fetch(since, sales_orders="shopify" not in others)
        else:
            b = c.fetch(since)
        # with both connected, Odoo keeps the stock count: it knows the shop and the online store together
        both = i.kind == "shopify" and "odoo" in others
        if both:
            b.notes.append("stock_from_odoo")
        report = save_bundle(db, store_id, b, stock_too=not both)
        i.report, i.status, i.error, i.synced_to, i.finished_at = report, "ok", "", began, utcnow()
        db.commit()
    except Exception as e:  # noqa: BLE001 - shown on the Connections screen
        db.rollback()
        known = isinstance(e, ConnectError)
        if not known:
            log.exception("sync failed for connection %s", integration_id)
        i = db.get(Integration, integration_id)
        i.status, i.finished_at = "failed", utcnow()
        i.error = str(e)[:500] if known else "Something went wrong while reading the data. Nothing was changed. Try again later."
        db.commit()
        return i
    if analyse and (report["sales_lines"] or report["products"]):
        from ..runner import run_for_store
        run_for_store(db, store_id, trigger=i.kind)
    return i


def sync_in_background(integration_id: int) -> None:
    db = dbmod.SessionLocal()
    try:
        sync(db, integration_id)
    finally:
        db.close()


def due(db: Session) -> list[int]:
    limit = utcnow() - timedelta(hours=settings.connect_sync_hours)
    return [i.id for i in db.scalars(select(Integration)) if i.finished_at is None or i.finished_at < limit]


def start_background_sync() -> None:
    if settings.connect_sync_hours <= 0:
        return

    def loop():
        while True:
            time.sleep(300)
            try:
                with dbmod.SessionLocal() as db:
                    for i in due(db):
                        if claim(db, db.get(Integration, i)):
                            sync(db, i)
            except Exception:  # noqa: BLE001 - try again on the next round
                log.exception("automatic sync round failed")
    threading.Thread(target=loop, daemon=True, name="connect-sync").start()
