"""Plans and invoices (Chapter 3 revenue model). Payment is by InstaPay, bank transfer or mobile wallet:
the owner sends the money, enters the transfer reference, and an admin confirms it. No card details are handled."""
from __future__ import annotations

from datetime import date, datetime, timedelta

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import settings
from ..db import get_db
from ..deps import current_user, require_roles
from ..models import Invoice, Store, User
from ..services import paymob
from ..services.notify import deliver, notify_user

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/billing", tags=["billing"])

PLANS = {
    "Free": {"price_egp": 0, "for": "Try Decisionai with your own data",
             "features": ["Dashboard and sales overview", "Up to 3 months of sales", "1 user"]},
    "Basic": {"price_egp": 499, "for": "Small single shops",
              "features": ["Demand forecasts for 13 weeks", "Restock alerts and purchase plan", "Excel exports", "Up to 3 users"]},
    "Pro": {"price_egp": 999, "for": "Growing shops",
            "features": ["Everything in Basic", "Customer segments and contact list", "Discount and promotion advice",
                         "AI assistant", "Email and WhatsApp alerts", "Up to 10 users"]},
    "Business": {"price_egp": 1999, "for": "Retailers with several branches",
                 "features": ["Everything in Pro", "Several branches", "Unlimited users", "Priority support"]},
}
METHODS = ("instapay", "bank_transfer", "wallet")
ANNUAL_PAID_MONTHS = 10   # pay for 10 months, get 12


class PlanIn(BaseModel):
    plan: str
    billing_cycle: str = "monthly"     # monthly | annual


class PaymentIn(BaseModel):
    payment_method: str
    payment_reference: str = Field(min_length=4, max_length=80)


def invoice_out(i: Invoice) -> dict:
    return {"id": i.id, "number": i.number, "plan": i.plan, "billing_cycle": i.billing_cycle, "months": i.months,
            "amount_egp": i.amount_egp, "status": i.status, "payment_method": i.payment_method,
            "payment_reference": i.payment_reference, "period_start": i.period_start.isoformat() if i.period_start else None,
            "period_end": i.period_end.isoformat() if i.period_end else None,
            "created_at": i.created_at.isoformat() if i.created_at else None, "paid_at": i.paid_at.isoformat() if i.paid_at else None}


def _paid_until(db: Session, store_id: int) -> date | None:
    return db.scalar(select(func.max(Invoice.period_end)).where(Invoice.store_id == store_id, Invoice.status == "paid"))


@router.get("")
def get_billing(user: User = Depends(current_user), db: Session = Depends(get_db)):
    store = db.get(Store, user.store_id)
    invoices = db.scalars(select(Invoice).where(Invoice.store_id == store.id).order_by(Invoice.id.desc())).all()
    paid_until = _paid_until(db, store.id)
    return {
        "plan": store.plan, "paid_until": paid_until.isoformat() if paid_until else None,
        "plans": [{"name": k, **v, "annual_price_egp": v["price_egp"] * ANNUAL_PAID_MONTHS} for k, v in PLANS.items()],
        "invoices": [invoice_out(i) for i in invoices],
        "payment_methods": {"instapay": settings.payment_instapay, "bank_transfer": settings.payment_bank, "wallet": settings.payment_wallet},
        "can_manage": user.role in ("owner", "admin"), "can_confirm": user.role == "admin",
        "online_payment": {"enabled": paymob.enabled(), "test_mode": paymob.enabled() and paymob.test_mode()},
    }


@router.post("/plan", status_code=201)
def choose_plan(body: PlanIn, user: User = Depends(require_roles("owner", "admin")), db: Session = Depends(get_db)):
    if body.plan not in PLANS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Plan must be one of {', '.join(PLANS)}.")
    if body.billing_cycle not in ("monthly", "annual"):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Billing cycle must be monthly or annual.")
    store = db.get(Store, user.store_id)
    for old in db.scalars(select(Invoice).where(Invoice.store_id == store.id, Invoice.status == "awaiting_payment")).all():
        old.status = "cancelled"
    if body.plan == "Free":
        store.plan = "Free"
        db.commit()
        return {"plan": "Free", "invoice": None}
    price = PLANS[body.plan]["price_egp"]
    months, paid_months = (12, ANNUAL_PAID_MONTHS) if body.billing_cycle == "annual" else (1, 1)
    count = int(db.scalar(select(func.count()).select_from(Invoice)) or 0) + 1
    inv = Invoice(store_id=store.id, number=f"DA-{date.today():%Y}-{count:05d}", plan=body.plan, billing_cycle=body.billing_cycle,
                  months=months, amount_egp=float(price * paid_months), created_by=user.id)
    db.add(inv)
    db.commit()
    return {"plan": store.plan, "invoice": invoice_out(inv)}


@router.post("/invoices/{invoice_id}/payment")
def report_payment(invoice_id: int, body: PaymentIn, user: User = Depends(require_roles("owner", "admin")), db: Session = Depends(get_db)):
    inv = db.get(Invoice, invoice_id)
    if inv is None or inv.store_id != user.store_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found.")
    if inv.status != "awaiting_payment":
        raise HTTPException(status.HTTP_409_CONFLICT, "This invoice is not waiting for payment.")
    if body.payment_method not in METHODS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Choose InstaPay, bank transfer or mobile wallet.")
    inv.payment_method, inv.payment_reference, inv.status = body.payment_method, body.payment_reference.strip(), "awaiting_confirmation"
    for admin in db.scalars(select(User).where(User.store_id == user.store_id, User.role == "admin", User.is_active.is_(True))).all():
        notify_user(db, admin, "billing", f"Payment to confirm: {inv.number}", f"EGP {inv.amount_egp:,.0f} by {inv.payment_method}, "
                    f"reference {inv.payment_reference}.", "/billing", "warning")
    db.commit()
    return invoice_out(inv)


@router.post("/invoices/{invoice_id}/confirm")
def confirm_payment(invoice_id: int, user: User = Depends(require_roles("admin")), db: Session = Depends(get_db)):
    inv = db.get(Invoice, invoice_id)
    if inv is None or inv.store_id != user.store_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found.")
    if inv.status != "awaiting_confirmation":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a reported payment can be confirmed.")
    _mark_paid(db, inv, confirmed_by=user.id)
    db.commit()
    return invoice_out(inv)


def _mark_paid(db: Session, inv: Invoice, confirmed_by: int | None = None) -> None:
    """Start the paid period, switch the store's plan and tell the owner. The caller commits."""
    start = max(date.today(), (_paid_until(db, inv.store_id) or date.today()) + timedelta(days=1))
    inv.period_start, inv.period_end = start, start + timedelta(days=30 * inv.months - 1 + (5 if inv.months == 12 else 0))
    inv.status, inv.paid_at, inv.confirmed_by = "paid", datetime.utcnow(), confirmed_by
    store = db.get(Store, inv.store_id)
    store.plan = inv.plan
    owner = db.get(User, inv.created_by) if inv.created_by else None
    if owner:
        title = f"Payment received: {inv.plan} plan until {inv.period_end:%-d %b %Y}"
        notify_user(db, owner, "billing", title, f"Invoice {inv.number}, EGP {inv.amount_egp:,.0f}.", "/billing", "good")
        deliver(db, owner, f"Decisionai: {title}", f"Thank you. Invoice {inv.number} for EGP {inv.amount_egp:,.0f} is paid.\n"
                f"Your {inv.plan} plan runs from {inv.period_start:%-d %b %Y} to {inv.period_end:%-d %b %Y}.", kind="billing",
                channels={"email": True})


# ---------- Online payment through Paymob (card, mobile wallet, Fawry/Aman kiosk) ----------

@router.post("/invoices/{invoice_id}/checkout")
def start_checkout(invoice_id: int, user: User = Depends(require_roles("owner", "admin")), db: Session = Depends(get_db)):
    """Create a Paymob payment for an open invoice and return the address of Paymob's payment page."""
    inv = db.get(Invoice, invoice_id)
    if inv is None or inv.store_id != user.store_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found.")
    if inv.status != "awaiting_payment":
        raise HTTPException(status.HTTP_409_CONFLICT, "This invoice is not waiting for payment.")
    first, _, last = (user.name or "").strip().partition(" ")
    try:
        result = paymob.create_checkout(amount_egp=inv.amount_egp, reference=inv.number,
                                        item=f"Decisionai {inv.plan} plan ({inv.billing_cycle})", first_name=first,
                                        last_name=last, email=user.email, phone="")
    except paymob.PaymobError as e:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(e)) from e
    inv.payment_method, inv.payment_reference = "paymob", f"intent:{result['intention_id']}"[:80]
    db.commit()
    return {"checkout_url": result["checkout_url"], "test_mode": paymob.test_mode()}


def _settle(db: Session, fields: dict, reference: str | None) -> str:
    """Apply a verified Paymob result. Returns success | failed | pending | unknown."""
    inv = db.scalar(select(Invoice).where(Invoice.number == reference)) if reference else None
    if inv is None:
        log.warning("paymob result for unknown invoice %r", reference)
        return "unknown"
    if inv.status == "paid":
        return "success"
    ok = paymob._text(fields.get("success")) == "true"
    if paymob._text(fields.get("pending")) == "true":
        return "pending"
    if not ok:
        return "failed"
    if int(fields.get("amount_cents") or 0) != int(round(inv.amount_egp * 100)):
        log.warning("paymob amount mismatch on %s: %s", inv.number, fields.get("amount_cents"))
        return "failed"
    if inv.status in ("awaiting_payment", "awaiting_confirmation"):
        inv.payment_method, inv.payment_reference = "paymob", f"txn:{fields.get('id')}"[:80]
        _mark_paid(db, inv)
        db.commit()
    return "success"


@router.post("/paymob/callback")
async def paymob_callback(request: Request, db: Session = Depends(get_db)):
    """Paymob's server-to-server Transaction Processed callback. Signed; no login."""
    try:
        payload = await request.json()
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Expected JSON.")
    if payload.get("type") != "TRANSACTION" or not isinstance(payload.get("obj"), dict):
        return {"received": True}
    obj = payload["obj"]
    fields = paymob.processed_fields(obj)
    if not paymob.valid(fields, request.query_params.get("hmac") or payload.get("hmac") or ""):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Bad signature.")
    order = obj.get("order") if isinstance(obj.get("order"), dict) else {}
    reference = order.get("merchant_order_id") or obj.get("special_reference")
    return {"received": True, "result": _settle(db, fields, reference)}


@router.get("/paymob/return")
def paymob_return(request: Request, db: Session = Depends(get_db)):
    """Where Paymob sends the customer's browser after paying. Signed; no login. Ends on the Billing page."""
    q = dict(request.query_params)
    if paymob.valid(q, q.get("hmac", "")):
        result = _settle(db, q, q.get("merchant_order_id") or q.get("special_reference"))
    else:
        result = "unverified"
    if result == "unknown":
        result = "unverified"
    return RedirectResponse(f"{settings.app_url}/#/billing?payment={result}", status_code=302)
