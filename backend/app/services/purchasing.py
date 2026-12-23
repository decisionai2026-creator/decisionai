"""Purchase orders: drafted from the plan, checked by a person, then sent by that person on WhatsApp (or drafted in Odoo)."""
from __future__ import annotations

from urllib.parse import quote

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import Integration, PurchaseOrder, Stock, Store, SupplierContact
from .credit import wa_number

NEXT = {"draft": {"sent", "cancelled"}, "sent": {"received", "cancelled"}, "received": set(), "cancelled": set()}


def on_the_way(db: Session, store_id: int) -> dict[str, float]:
    """Units in orders that were sent and have not arrived."""
    out: dict[str, float] = {}
    for o in db.scalars(select(PurchaseOrder).where(PurchaseOrder.store_id == store_id, PurchaseOrder.status == "sent")):
        for ln in o.lines:
            out[ln["product_id"]] = out.get(ln["product_id"], 0) + ln["qty"]
    return out


def next_number(db: Session, store_id: int) -> str:
    n = db.scalar(select(func.count()).select_from(PurchaseOrder).where(PurchaseOrder.store_id == store_id)) or 0
    return f"PO-{n + 1:04d}"


def message(order: PurchaseOrder, store_name: str, lang: str = "ar") -> str:
    rows = [f"{k}. {ln['description']} ({ln['product_id']}): {ln['qty']:,}" for k, ln in enumerate(order.lines, 1)]
    if lang == "ar":
        head, foot = f"السلام عليكم {order.supplier_name}، معاك {store_name}.\nمحتاجين الطلب ده ({order.number}):", \
            "ممكن تأكد لنا الأسعار والكميات المتاحة وميعاد التسليم؟ شكراً."
    else:
        head, foot = f"Hello {order.supplier_name}, this is {store_name}.\nWe would like to order ({order.number}):", \
            "Please confirm the prices, the quantities you have and the delivery date. Thank you."
    return "\n".join([head, "", *rows, *(["", order.note] if order.note else []), "", foot])


def whatsapp(db: Session, order: PurchaseOrder, lang: str) -> dict:
    text = message(order, db.get(Store, order.store_id).name, lang)
    c = db.get(SupplierContact, (order.store_id, order.supplier_id))
    phone = wa_number(c.phone) if c else ""
    # without a number, WhatsApp opens and asks who to send it to
    return {"text": text, "phone": phone, "whatsapp_url": f"https://wa.me/{phone}?text={quote(text)}"}


def move(db: Session, order: PurchaseOrder, to: str) -> None:
    """Changes the status and keeps the stock right: sent goods are on order, received goods are in stock.
    When a connected system counts the stock, it adds the received goods itself."""
    from .connect.shopify import utcnow
    if to not in NEXT[order.status]:
        raise ValueError(f"A {order.status} order cannot become {to}.")
    counted = db.scalar(select(func.count()).select_from(Integration).where(Integration.store_id == order.store_id)) > 0
    was = order.status
    for ln in order.lines:
        st = db.get(Stock, (order.store_id, ln["product_id"]))
        if st is None:
            st = Stock(store_id=order.store_id, product_id=ln["product_id"], stock_on_hand=0, on_order_qty=0)
            db.add(st)
            db.flush()
        if to == "sent":
            st.on_order_qty += ln["qty"]
        elif was == "sent":
            st.on_order_qty = max(0, st.on_order_qty - ln["qty"])
            if to == "received" and not counted:
                st.stock_on_hand += ln["qty"]
    order.status = to
    if to == "sent":
        order.sent_at = utcnow()
    if to == "received":
        order.received_at = utcnow()
    db.commit()
