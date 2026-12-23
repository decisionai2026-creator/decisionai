"""Orders to suppliers: draft from the plan, edit, send on WhatsApp yourself, then mark as received."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, latest_run, require_roles
from ..models import Integration, Product, ProductRecommendation, PurchaseOrder, SupplierContact, User
from ..services.connect.sync import client_for
from ..services.connect.vault import ConnectError
from ..services.data import sales_frame
from ..services.purchasing import move, next_number, whatsapp
from .sizes import sizes_of

router = APIRouter(prefix="/api/purchase-orders", tags=["supplier orders"])
BUYERS = require_roles("owner", "manager", "admin")


class DraftIn(BaseModel):
    supplier_id: str = Field(max_length=40)
    urgent_only: bool = False


class LineIn(BaseModel):
    product_id: str = Field(max_length=40)
    qty: int = Field(ge=0, le=1_000_000)


class EditIn(BaseModel):
    lines: list[LineIn] | None = Field(None, max_length=2000)
    note: str | None = Field(None, max_length=300)


class StatusIn(BaseModel):
    status: str = Field(pattern="^(sent|received|cancelled)$")


class PhoneIn(BaseModel):
    phone: str = Field("", max_length=30)


def _out(o: PurchaseOrder, phone: str = "", odoo: bool = False) -> dict:
    return {"id": o.id, "number": o.number, "supplier_id": o.supplier_id, "supplier_name": o.supplier_name, "status": o.status, "lines": o.lines,
            "total_egp": o.total_egp, "note": o.note, "odoo_ref": o.odoo_ref, "created_at": str(o.created_at), "phone": phone,
            "sent_at": str(o.sent_at) if o.sent_at else None, "received_at": str(o.received_at) if o.received_at else None,
            "can_add_to_odoo": odoo and o.supplier_id.startswith("OD-") and not o.odoo_ref and o.status in ("draft", "sent")}


def _has_odoo(db: Session, store_id: int) -> Integration | None:
    return db.scalar(select(Integration).where(Integration.store_id == store_id, Integration.kind == "odoo"))


def _full(db: Session, o: PurchaseOrder) -> dict:
    c = db.get(SupplierContact, (o.store_id, o.supplier_id))
    return _out(o, c.phone if c else "", _has_odoo(db, o.store_id) is not None)


def _order(db: Session, user: User, order_id: int) -> PurchaseOrder:
    o = db.get(PurchaseOrder, order_id)
    if o is None or o.store_id != user.store_id:
        raise HTTPException(404, "Order not found.")
    return o


def _set_lines(o: PurchaseOrder, lines: list[dict]) -> None:
    o.lines = lines
    o.total_egp = round(sum(ln["qty"] * ln["unit_cost_egp"] for ln in lines), 2)


def _sizes(db: Session, store_id: int, run, qty: dict[str, int]) -> dict[str, int]:
    """The plan's pieces, shared over sizes the way the Sizes screen shows them."""
    out = dict(qty)
    for s in sizes_of(db, store_id, run, sales_frame(db, store_id))["styles"]:
        for c in s["colours"]:
            ids = [i for z in c["sizes"] for i in z["ids"]]
            if not any(i in qty for i in ids) or any(len(z["ids"]) != 1 for z in c["sizes"]):
                continue
            for z in c["sizes"]:
                out[z["ids"][0]] = z["order"]
    return {k: n for k, n in out.items() if n > 0}


@router.get("")
def orders(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(PurchaseOrder).where(PurchaseOrder.store_id == user.store_id).order_by(PurchaseOrder.id.desc()).limit(200)).all()
    phones = {c.supplier_id: c.phone for c in db.scalars(select(SupplierContact).where(SupplierContact.store_id == user.store_id))}
    odoo = _has_odoo(db, user.store_id) is not None
    run = latest_run(db, user.store_id, required=False)
    done = sorted({o.supplier_id for o in rows if run and o.sent_at and o.sent_at > run.started_at and o.status in ("sent", "received")})
    return {"already_ordered": done, "orders": [_out(o, phones.get(o.supplier_id, ""), odoo) for o in rows], "can_edit": user.role in ("owner", "manager", "admin")}


@router.post("", status_code=201)
def draft(body: DraftIn, user: User = Depends(BUYERS), db: Session = Depends(get_db)):
    """A draft from the latest plan. One open draft for each supplier: asking again returns the same one."""
    old = db.scalar(select(PurchaseOrder).where(PurchaseOrder.store_id == user.store_id, PurchaseOrder.supplier_id == body.supplier_id,
                                                PurchaseOrder.status == "draft"))
    if old is not None:
        return _full(db, old)
    run = latest_run(db, user.store_id)
    late = db.scalar(select(PurchaseOrder).where(PurchaseOrder.store_id == user.store_id, PurchaseOrder.supplier_id == body.supplier_id,
                                                 PurchaseOrder.status.in_(["sent", "received"]), PurchaseOrder.sent_at > run.started_at))
    if late is not None:
        raise HTTPException(409, f"{late.number} was already sent for this plan. Upload new sales or sync to get a new plan first.")
    q = select(ProductRecommendation).where(ProductRecommendation.run_id == run.id, ProductRecommendation.supplier_id == body.supplier_id,
                                            ProductRecommendation.order_qty > 0)
    if body.urgent_only:
        q = q.where(ProductRecommendation.action == "Restock – urgent")
    recs = db.scalars(q.order_by(ProductRecommendation.priority_egp.desc())).all()
    if not recs:
        raise HTTPException(409, "The plan has nothing to order from this supplier.")
    qty = {r.product_id: r.order_qty for r in recs}
    if not body.urgent_only:
        qty = _sizes(db, user.store_id, run, qty)
    known = {p.product_id: p for p in db.scalars(select(Product).where(Product.store_id == user.store_id, Product.product_id.in_(list(qty))))}
    o = PurchaseOrder(store_id=user.store_id, number=next_number(db, user.store_id), supplier_id=body.supplier_id, supplier_name=recs[0].supplier_name,
                      created_by=user.id)
    _set_lines(o, [{"product_id": k, "description": known[k].description, "qty": n, "unit_cost_egp": round(known[k].unit_cost_egp, 2)}
                   for k, n in qty.items() if n > 0 and k in known])
    db.add(o)
    db.commit()
    return _full(db, o)


@router.patch("/{order_id}")
def edit(order_id: int, body: EditIn, user: User = Depends(BUYERS), db: Session = Depends(get_db)):
    o = _order(db, user, order_id)
    if o.status != "draft":
        raise HTTPException(409, "Only a draft can be changed.")
    if body.lines is not None:
        want = {ln.product_id: ln.qty for ln in body.lines}
        lines = [{**ln, "qty": want.get(ln["product_id"], ln["qty"])} for ln in o.lines]
        lines = [ln for ln in lines if ln["qty"] > 0]
        if not lines:
            raise HTTPException(422, "Keep at least one product, or cancel the order.")
        _set_lines(o, lines)
    if body.note is not None:
        o.note = body.note.strip()
    db.commit()
    return _full(db, o)


@router.get("/{order_id}/message")
def text(order_id: int, lang: str = Query("ar", pattern="^(ar|en)$"), user: User = Depends(BUYERS), db: Session = Depends(get_db)):
    """The WhatsApp text and link. Nothing is sent by the system: the person presses Send in WhatsApp."""
    return whatsapp(db, _order(db, user, order_id), lang)


@router.post("/{order_id}/status")
def status(order_id: int, body: StatusIn, user: User = Depends(BUYERS), db: Session = Depends(get_db)):
    o = _order(db, user, order_id)
    try:
        move(db, o, body.status)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    return _full(db, o)


@router.post("/{order_id}/odoo")
def to_odoo(order_id: int, user: User = Depends(BUYERS), db: Session = Depends(get_db)):
    """Adds the order to the shop's Odoo as a draft; someone confirms it there."""
    o, i = _order(db, user, order_id), _has_odoo(db, user.store_id)
    if i is None:
        raise HTTPException(409, "Connect Odoo first.")
    if o.odoo_ref:
        raise HTTPException(409, f"This order is already in Odoo as {o.odoo_ref}.")
    if o.status not in ("draft", "sent"):
        raise HTTPException(409, f"This order is {o.status}.")
    try:
        o.odoo_ref = client_for(i).draft_order(o.supplier_id, o.lines, o.number)[:40]
    except ConnectError as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    return _full(db, o)


@router.put("/suppliers/{supplier_id}/phone")
def phone(supplier_id: str, body: PhoneIn, user: User = Depends(BUYERS), db: Session = Depends(get_db)):
    db.merge(SupplierContact(store_id=user.store_id, supplier_id=supplier_id[:40], phone=body.phone.strip()))
    db.commit()
    return {"supplier_id": supplier_id, "phone": body.phone.strip()}
