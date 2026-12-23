"""Moving data between the database and pandas: master-data imports, sales imports and pipeline inputs."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from ..models import Customer, Product, SalesLine, Stock, Supplier

MASTER_KINDS = {
    "products": {"product_id", "description", "category", "supplier_id", "case_size", "unit_cost_egp"},
    "products ": {"product_id", "description", "category"},          # a simpler product list (other columns default)
    "suppliers": {"supplier_id", "supplier_name", "order_day"},
    "stock": {"product_id", "stock_on_hand"},
    "customers": {"customer_id", "customer_type"},
}
# Other names for master-data columns (normalised with flexible.norm). The template names always work too.
MASTER_SYNONYMS = {
    "product_id": ["product id", "product code", "item code", "sku", "code", "barcode", "كود الصنف", "كود", "الكود", "كود المنتج", "الباركود"],
    "description": ["description", "product name", "item name", "name", "product", "item", "اسم الصنف", "الصنف", "اسم المنتج", "المنتج", "البيان"],
    "category": ["category", "product category", "group", "department", "الفئه", "التصنيف", "القسم", "المجموعه"],
    "supplier_id": ["supplier id", "supplier code", "vendor id", "vendor code", "كود المورد", "المورد"],
    "supplier_name": ["supplier name", "vendor name", "supplier", "vendor", "اسم المورد"],
    "case_size": ["case size", "pack size", "units per case", "carton qty", "عدد العبوه", "الكرتونه", "حجم العبوه"],
    "lead_time_days": ["lead time", "lead time days", "delivery days", "مده التوريد", "ايام التوريد"],
    "unit_cost_egp": ["cost", "unit cost", "cost price", "purchase price", "التكلفه", "سعر التكلفه", "سعر الشراء"],
    "retail_price_egp": ["price", "retail price", "selling price", "sale price", "سعر البيع", "السعر", "سعر المستهلك"],
    "wholesale_price_egp": ["wholesale price", "سعر الجمله"],
    "stock_on_hand": ["stock", "stock on hand", "on hand", "qty on hand", "quantity on hand", "balance", "available",
                      "الرصيد", "المخزون", "الكميه المتاحه", "رصيد المخزن", "الرصيد الحالي"],
    "on_order_qty": ["on order", "on order qty", "ordered", "تحت الطلب", "كميه تحت الطلب"],
    "order_day": ["order day", "يوم الطلب"],
    "customer_type": ["customer type", "type", "نوع العميل"],
    "customer_id": ["customer id", "customer code", "كود العميل"],
}


def num(v):
    from ..ml.flexible import num as _num
    return _num(v)


def standardise_master_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Rename recognised master-data headers (Arabic or English) to the template names."""
    from ..ml.flexible import norm
    lookup = {norm(s): key for key, names in MASTER_SYNONYMS.items() for s in names}
    taken, rename = set(df.columns), {}
    for c in df.columns:
        key = lookup.get(norm(c))
        if key and key not in taken and key not in rename.values():
            rename[c] = key
    return df.rename(columns=rename)


MODEL_OF = {"products": Product, "suppliers": Supplier, "stock": Stock, "customers": Customer}


def master_kind(columns) -> str | None:
    cols = {str(c).strip() for c in columns}
    if {"invoice_id", "quantity"} <= cols:
        return None                       # a sales file in the standard template
    from ..ml.flexible import norm, _SYN
    if any(norm(c) in _SYN["date"] for c in cols):
        return None                       # anything with a sale date is a sales file
    for kind, need in MASTER_KINDS.items():
        if need <= cols:
            return kind.strip()
    return None


def _records(df: pd.DataFrame, model, store_id: int) -> list[dict]:
    cols = [c.key for c in model.__table__.columns if c.key != "store_id"]
    d = df[[c for c in cols if c in df.columns]].copy()
    d = d.replace({np.nan: None})
    recs = d.to_dict("records")
    for r in recs:
        r["store_id"] = store_id
    return recs


def import_master(db: Session, store_id: int, kind: str, df: pd.DataFrame, replace_all: bool = True) -> int:
    """Replace the store's products / suppliers / stock / customers with the uploaded table.
    replace_all=False only replaces the rows in the table (a photo of part of a price list or stock count)."""
    model = MODEL_OF[kind]
    df = df.copy()
    for key in ("product_id", "supplier_id", "customer_id"):
        if key in df:
            df[key] = df[key].astype(str).str.strip()
    if kind == "products":
        # a row without a code is skipped; a product without a name is named by its code (never a server error)
        df = df[df.product_id.notna() & ~df.product_id.isin(["", "nan", "None"])].copy()
        desc = df["description"] if "description" in df else pd.Series(None, index=df.index, dtype=object)
        desc = desc.where(desc.notna(), None).map(lambda v: str(v).strip() if v is not None else "")
        df["description"] = desc.where(~desc.isin(["", "nan", "None"]), df.product_id)
        df["category"] = df.get("category", pd.Series("Uncategorised", index=df.index)).fillna("Uncategorised")
        for c in ("supplier_id", "status"):
            if c not in df:
                df[c] = "" if c == "supplier_id" else "Active"
        for c, default in (("case_size", 1), ("lead_time_days", 7), ("wholesale_price_egp", 0), ("retail_price_egp", 0),
                           ("unit_cost_egp", 0)):
            df[c] = pd.to_numeric(df[c].map(num) if c in df else pd.Series(default, index=df.index), errors="coerce").fillna(default)
        df["case_size"] = df.case_size.clip(lower=1).astype(int)
        df["lead_time_days"] = df.lead_time_days.astype(int)
        df.loc[df.wholesale_price_egp <= 0, "wholesale_price_egp"] = df.retail_price_egp
    if kind == "stock":
        df["on_order_qty"] = pd.to_numeric(df["on_order_qty"] if "on_order_qty" in df else pd.Series(0, index=df.index), errors="coerce").fillna(0)
        df["stock_on_hand"] = pd.to_numeric(df.stock_on_hand.map(lambda v: num(v)), errors="coerce").fillna(0)
        if "snapshot_date" in df:
            df["snapshot_date"] = pd.to_datetime(df.snapshot_date).dt.date
    keys = [c.key for c in model.__table__.primary_key.columns if c.key != "store_id"]
    if replace_all:
        db.execute(delete(model).where(model.store_id == store_id))
    else:
        ids = list(df[keys[0]].astype(str).unique())
        for i in range(0, len(ids), 1000):
            db.execute(delete(model).where(model.store_id == store_id, getattr(model, keys[0]).in_(ids[i:i + 1000])))
    recs = _records(df.drop_duplicates(subset=keys), model, store_id)
    for i in range(0, len(recs), 5000):
        db.execute(insert(model), recs[i:i + 5000])
    db.commit()
    return len(recs)


def add_new_products(db: Session, store_id: int, new: pd.DataFrame) -> int:
    """Products first seen in a sales file: added with defaults so the user can complete them later."""
    if new is None or new.empty:
        return 0
    existing = set(db.scalars(select(Product.product_id).where(Product.store_id == store_id)).all())
    recs = []
    for r in new.to_dict("records"):
        if r["product_id"] in existing:
            continue
        price = float(r.get("retail_price_egp") or 0)
        recs.append({"store_id": store_id, "product_id": str(r["product_id"])[:40], "description": str(r["description"])[:200],
                     "category": str(r.get("category") or "Uncategorised")[:80], "supplier_id": "", "case_size": 1,
                     "lead_time_days": 7, "unit_cost_egp": float(r.get("unit_cost_egp") or 0),
                     "wholesale_price_egp": price, "retail_price_egp": price, "status": "Active"})
    if recs:
        db.execute(insert(Product), recs)
    return len(recs)


def products_frame(db: Session, store_id: int) -> pd.DataFrame:
    rows = db.execute(select(Product).where(Product.store_id == store_id)).scalars().all()
    cols = [c.key for c in Product.__table__.columns if c.key != "store_id"]
    return pd.DataFrame([{c: getattr(r, c) for c in cols} for r in rows], columns=cols)


CONNECTED = ("Shopify", "Odoo")


def drop_synced(db: Session, store_id: int, d: pd.DataFrame) -> pd.DataFrame:
    """Leaves out file lines of orders a connection already brought: same order number, within a day of the same date."""
    have: dict[str, list] = {}
    for rec, when in db.execute(select(SalesLine.record_id, SalesLine.invoice_datetime).where(
            SalesLine.store_id == store_id, SalesLine.source.in_(CONNECTED), SalesLine.line_type != "return").distinct()):
        have.setdefault(rec, []).append(when)
    if not have or d.empty:
        return d
    same = [any(abs((pd.Timestamp(t) - pd.Timestamp(w)).total_seconds()) <= 86400 for w in have.get(str(r), ()))
            for r, t in zip(d.record_id, d.invoice_datetime)]
    return d[~pd.Series(same, index=d.index)]


def import_sales(db: Session, store_id: int, upload_id: int | None, clean: pd.DataFrame, products: pd.DataFrame) -> int:
    """Insert cleaned lines. Re-uploading the same invoices replaces them instead of counting them twice."""
    cost = products.set_index("product_id").unit_cost_egp
    d = clean.copy()
    d["unit_cost_egp"] = d.product_id.map(cost).fillna(0.0)
    d["invoice_datetime"] = pd.to_datetime(d.invoice_datetime)
    d = drop_synced(db, store_id, d)
    for (source, ids) in d.groupby("source").record_id:
        uniq = list(map(str, ids.unique()))
        for i in range(0, len(uniq), 1000):
            db.execute(delete(SalesLine).where(SalesLine.store_id == store_id, SalesLine.source == source,
                                               SalesLine.record_id.in_(uniq[i:i + 1000])))
    cols = ["source", "record_id", "original_invoice_id", "line_type", "invoice_datetime", "product_id", "quantity",
            "unit_price_egp", "line_total_egp", "unit_cost_egp", "customer_id", "payment_method", "channel", "governorate"]
    recs = d[cols].replace({np.nan: None}).to_dict("records")
    for r in recs:
        r["store_id"], r["upload_id"] = store_id, upload_id
        r["invoice_datetime"] = r["invoice_datetime"].to_pydatetime()
        r["quantity"] = int(r["quantity"])
    for i in range(0, len(recs), 5000):
        db.execute(insert(SalesLine), recs[i:i + 5000])
    db.commit()
    return len(recs)


def sales_frame(db: Session, store_id: int) -> pd.DataFrame:
    """Sales and returns (not shipping or discount lines), with the product category, for the models."""
    q = (select(SalesLine.record_id.label("invoice_id"), SalesLine.invoice_datetime, SalesLine.product_id,
                SalesLine.quantity, SalesLine.unit_price_egp, SalesLine.line_total_egp, SalesLine.unit_cost_egp,
                SalesLine.customer_id, SalesLine.channel, SalesLine.payment_method, SalesLine.governorate, Product.category)
         .join(Product, (Product.store_id == SalesLine.store_id) & (Product.product_id == SalesLine.product_id))
         .where(SalesLine.store_id == store_id, SalesLine.line_type.in_(["sale", "return"])))
    df = pd.DataFrame(db.execute(q).all())
    if df.empty:
        return pd.DataFrame(columns=["invoice_id", "invoice_datetime", "product_id", "quantity", "unit_price_egp", "line_total_egp",
                                     "unit_cost_egp", "customer_id", "channel", "payment_method", "governorate", "category"])
    df["invoice_datetime"] = pd.to_datetime(df.invoice_datetime)
    df["customer_id"] = df.customer_id.fillna("").astype(str)
    return df


def table_frame(db: Session, model, store_id: int) -> pd.DataFrame:
    rows = db.execute(select(model).where(model.store_id == store_id)).scalars().all()
    cols = [c.key for c in model.__table__.columns if c.key != "store_id"]
    return pd.DataFrame([{c: getattr(r, c) for c in cols} for r in rows], columns=cols)
