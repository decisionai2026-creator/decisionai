"""Undo an upload: take out what the file added and put back what it replaced.

Before an upload changes anything, a backup of what it is about to replace is saved (UploadBackup):
  * a sales file: earlier sales lines with the same invoice numbers (a re-upload replaces them) and the codes of the
    products the file created;
  * a product, supplier, stock or customer list: the rows of that list as they were before.
Undoing removes the file's own sales lines (or list rows) and restores the backup. A list can only be undone while it
is the latest upload of that list, so a newer list is never overwritten by an older one.
"""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Date, DateTime, delete, func, insert, select, tuple_
from sqlalchemy.orm import Session

from ..models import Customer, Product, SalesLine, Stock, Supplier, Upload, UploadBackup

MASTER_MODELS = {"products": Product, "suppliers": Supplier, "stock": Stock, "customers": Customer}


class UndoError(Exception):
    pass


def _cols(model):
    return [c for c in model.__table__.columns if c.key != "id"]


def to_json(model, rows) -> list[dict]:
    out = []
    for r in rows:
        d = {}
        for c in _cols(model):
            v = getattr(r, c.key)
            d[c.key] = v.isoformat() if isinstance(v, (date, datetime)) else v
        out.append(d)
    return out


def from_json(model, rows: list[dict]) -> list[dict]:
    types = {c.key: c.type for c in _cols(model)}
    out = []
    for r in rows:
        d = {}
        for k, v in r.items():
            if k not in types:
                continue
            if v is not None and isinstance(types[k], DateTime):
                v = datetime.fromisoformat(v)
            elif v is not None and isinstance(types[k], Date):
                v = date.fromisoformat(v[:10])
            d[k] = v
        out.append(d)
    return out


def backup_sales(db: Session, store_id: int, upload_id: int, clean, new_product_ids: list[str]) -> None:
    """Save the earlier lines this sales file is about to replace, and the products it adds."""
    old = []
    for source, ids in clean.groupby("source").record_id:
        uniq = list(map(str, ids.unique()))
        for i in range(0, len(uniq), 1000):
            old += db.scalars(select(SalesLine).where(SalesLine.store_id == store_id, SalesLine.source == source,
                                                      SalesLine.record_id.in_(uniq[i:i + 1000]))).all()
    db.add(UploadBackup(upload_id=upload_id, store_id=store_id, kind="sales",
                        data={"lines": to_json(SalesLine, old), "products_added": list(map(str, new_product_ids))}))


def backup_master(db: Session, store_id: int, upload_id: int, kind: str, df, replace_all: bool) -> None:
    """Save the list rows this file is about to replace."""
    model = MASTER_MODELS[kind]
    key = [c.key for c in model.__table__.primary_key.columns if c.key != "store_id"][0]
    q = select(model).where(model.store_id == store_id)
    keys = list(map(str, df[key].astype(str).str.strip().unique())) if key in df else []
    if not replace_all:
        rows = []
        for i in range(0, len(keys), 1000):
            rows += db.scalars(q.where(getattr(model, key).in_(keys[i:i + 1000]))).all()
    else:
        rows = db.scalars(q).all()
    db.add(UploadBackup(upload_id=upload_id, store_id=store_id, kind=kind,
                        data={"rows": to_json(model, rows), "replace_all": replace_all, "keys": keys}))


def preview(db: Session, up: Upload) -> dict:
    """What undoing this upload would change, for the confirmation message."""
    b = db.scalar(select(UploadBackup).where(UploadBackup.upload_id == up.id))
    if up.status in ("needs_mapping", "failed", "processing") and up.lines == 0:
        return {"can_undo": True, "removes_lines": 0, "removes_sales_egp": 0, "restores": 0, "kind": up.kind, "only_record": True}
    if up.status == "undone":
        return {"can_undo": False, "reason": "This upload was already undone."}
    if b is None:
        return {"can_undo": False, "reason": "This upload was made before undo was available, so there is no backup to restore."}
    if up.kind == "sales":
        n, egp = db.execute(select(func.count(), func.coalesce(func.sum(SalesLine.line_total_egp), 0))
                            .where(SalesLine.store_id == up.store_id, SalesLine.upload_id == up.id)).one()
        return {"can_undo": True, "kind": "sales", "removes_lines": int(n), "removes_sales_egp": round(float(egp), 2),
                "restores": len(b.data.get("lines", [])), "products_added": len(b.data.get("products_added", []))}
    newer = db.scalar(select(func.count()).select_from(Upload).where(
        Upload.store_id == up.store_id, Upload.kind == up.kind, Upload.id > up.id, Upload.status.in_(["saved", "analysed"])))
    if newer:
        return {"can_undo": False, "reason": "A newer file has replaced this list since. Undo the newer upload first."}
    return {"can_undo": True, "kind": up.kind, "removes_lines": up.lines, "removes_sales_egp": 0,
            "restores": len(b.data.get("rows", []))}


def undo(db: Session, up: Upload) -> dict:
    """Undo the upload. Raises UndoError when it cannot be undone."""
    p = preview(db, up)
    if not p.get("can_undo"):
        raise UndoError(p.get("reason", "This upload cannot be undone."))
    if p.get("only_record"):
        db.delete(up)
        db.commit()
        return {"deleted_record": True, **p}
    b = db.scalar(select(UploadBackup).where(UploadBackup.upload_id == up.id))
    store = up.store_id
    if up.kind == "sales":
        db.execute(delete(SalesLine).where(SalesLine.store_id == store, SalesLine.upload_id == up.id))
        old = from_json(SalesLine, b.data.get("lines", []))
        if old:   # put back earlier lines, unless a newer file holds the same invoices now
            pairs = list({(r["source"], r["record_id"]) for r in old})
            taken = set()
            for i in range(0, len(pairs), 500):
                taken |= set(db.execute(select(SalesLine.source, SalesLine.record_id).where(
                    SalesLine.store_id == store, tuple_(SalesLine.source, SalesLine.record_id).in_(pairs[i:i + 500]))).all())
            old = [r for r in old if (r["source"], r["record_id"]) not in taken]
            for i in range(0, len(old), 5000):
                db.execute(insert(SalesLine), old[i:i + 5000])
        added = b.data.get("products_added", [])
        if added:  # products this file created, unless other sales still use them
            used = set(db.scalars(select(SalesLine.product_id).where(SalesLine.store_id == store,
                                                                     SalesLine.product_id.in_(added))).all())
            gone = [pid for pid in added if pid not in used]
            if gone:
                db.execute(delete(Product).where(Product.store_id == store, Product.product_id.in_(gone)))
    else:
        model = MASTER_MODELS[up.kind]
        key = [c.key for c in model.__table__.primary_key.columns if c.key != "store_id"][0]
        if b.data.get("replace_all", True):
            db.execute(delete(model).where(model.store_id == store))
        else:
            keys = b.data.get("keys", [])
            for i in range(0, len(keys), 1000):
                db.execute(delete(model).where(model.store_id == store, getattr(model, key).in_(keys[i:i + 1000])))
        rows = from_json(model, b.data.get("rows", []))
        for i in range(0, len(rows), 5000):
            db.execute(insert(model), rows[i:i + 5000])
    up.status = "undone"
    up.report = {**(up.report or {}), "undone": {"at": datetime.utcnow().isoformat(timespec="seconds"),
                                                 "removed": p.get("removes_lines", 0), "restored": p.get("restores", 0)}}
    db.delete(b)
    db.commit()
    return p
