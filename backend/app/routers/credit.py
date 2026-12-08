"""Credit book (ليك وعليك): customers who owe the shop, and suppliers or people the shop owes."""
from __future__ import annotations

import datetime as dt

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import current_user, require_roles
from ..models import CreditAccount, CreditEntry, Store, Supplier, User
from ..services.credit import DEFAULT_DAYS, account_status, reminder, summary
from .inventory import _xlsx

router = APIRouter(prefix="/api/credit", tags=["credit book"])
WRITERS = require_roles("owner", "manager", "staff", "admin")
FIXERS = require_roles("owner", "manager", "admin")


class AccountIn(BaseModel):
    side: str = Field("receivable", pattern="^(receivable|payable)$")
    supplier_id: str = Field("", max_length=40)
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field("", max_length=30)
    note: str = Field("", max_length=300)


class EntryIn(BaseModel):
    kind: str = Field(pattern="^(credit|payment)$")
    amount_egp: float = Field(gt=0, le=10_000_000)
    entry_date: dt.date | None = None
    due_date: dt.date | None = None
    note: str = Field("", max_length=300)


def _account(db: Session, user: User, account_id: int) -> CreditAccount:
    a = db.get(CreditAccount, account_id)
    if a is None or a.store_id != user.store_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Customer not found in the credit book.")
    return a


def _entries(db: Session, a: CreditAccount) -> list[CreditEntry]:
    return db.scalars(select(CreditEntry).where(CreditEntry.account_id == a.id)
                      .order_by(CreditEntry.entry_date.desc(), CreditEntry.id.desc())).all()


def _account_out(a: CreditAccount) -> dict:
    return {"id": a.id, "side": a.side, "supplier_id": a.supplier_id, "name": a.name, "phone": a.phone, "note": a.note}


def _entry_out(e: CreditEntry) -> dict:
    return {"id": e.id, "kind": e.kind, "amount_egp": e.amount_egp, "entry_date": e.entry_date.isoformat(),
            "due_date": e.due_date.isoformat() if e.due_date else None, "note": e.note}


def _supplier(db: Session, user: User, supplier_id: str) -> str:
    if not supplier_id:
        return ""
    if db.get(Supplier, {"store_id": user.store_id, "supplier_id": supplier_id}) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Supplier not found.")
    return supplier_id


@router.get("/suppliers")
def suppliers(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Suppliers to choose from on the You owe side."""
    rows = db.scalars(select(Supplier).where(Supplier.store_id == user.store_id).order_by(Supplier.supplier_name)).all()
    return {"suppliers": [{"supplier_id": x.supplier_id, "name": x.supplier_name, "phone": getattr(x, "phone", "") or ""} for x in rows]}


@router.get("")
def get_book(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return summary(db, user.store_id)


@router.post("/accounts", status_code=201)
def add_account(body: AccountIn, user: User = Depends(WRITERS), db: Session = Depends(get_db)):
    a = CreditAccount(store_id=user.store_id, side=body.side, supplier_id=_supplier(db, user, body.supplier_id),
                      name=body.name.strip(), phone=body.phone.strip(), note=body.note.strip(), created_by=user.id)
    db.add(a)
    db.commit()
    return _account_out(a)


@router.patch("/accounts/{account_id}")
def edit_account(account_id: int, body: AccountIn, user: User = Depends(WRITERS), db: Session = Depends(get_db)):
    a = _account(db, user, account_id)
    a.name, a.phone, a.note = body.name.strip(), body.phone.strip(), body.note.strip()
    a.supplier_id = _supplier(db, user, body.supplier_id) if a.side == "payable" else ""
    db.commit()
    return _account_out(a)


@router.delete("/accounts/{account_id}", status_code=204)
def remove_account(account_id: int, user: User = Depends(FIXERS), db: Session = Depends(get_db)):
    """Hide a customer from the book. Only when nothing is owed, so no debt disappears by mistake."""
    a = _account(db, user, account_id)
    if abs(account_status(_entries(db, a), dt.date.today())["balance_egp"]) > 0.005:
        raise HTTPException(status.HTTP_409_CONFLICT, "There is still a balance. Record the payment first.")
    a.archived = True
    db.commit()
    return Response(status_code=204)


@router.get("/accounts/{account_id}")
def get_account(account_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    a = _account(db, user, account_id)
    entries = _entries(db, a)
    return {**_account_out(a), **account_status(entries, dt.date.today()), "entries": [_entry_out(e) for e in entries]}


@router.post("/accounts/{account_id}/entries", status_code=201)
def add_entry(account_id: int, body: EntryIn, user: User = Depends(WRITERS), db: Session = Depends(get_db)):
    a = _account(db, user, account_id)
    day = body.entry_date or dt.date.today()
    due = body.due_date or (day + dt.timedelta(days=DEFAULT_DAYS) if body.kind == "credit" else None)
    if due and due < day:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "The due date cannot be before the date.")
    e = CreditEntry(account_id=a.id, store_id=user.store_id, kind=body.kind, amount_egp=round(body.amount_egp, 2),
                    entry_date=day, due_date=due if body.kind == "credit" else None, note=body.note.strip(), created_by=user.id)
    db.add(e)
    db.commit()
    return {**_entry_out(e), **account_status(_entries(db, a), dt.date.today())}


@router.delete("/entries/{entry_id}", status_code=204)
def remove_entry(entry_id: int, user: User = Depends(FIXERS), db: Session = Depends(get_db)):
    """Delete a line entered by mistake (the website asks twice first)."""
    e = db.get(CreditEntry, entry_id)
    if e is None or e.store_id != user.store_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Entry not found.")
    db.delete(e)
    db.commit()
    return Response(status_code=204)


@router.get("/accounts/{account_id}/reminder")
def get_reminder(account_id: int, lang: str = Query("ar", pattern="^(ar|en)$"), user: User = Depends(current_user),
                 db: Session = Depends(get_db)):
    a = _account(db, user, account_id)
    if a.side != "receivable":
        raise HTTPException(status.HTTP_409_CONFLICT, "Reminders are for customers who owe you.")
    st = account_status(_entries(db, a), dt.date.today())
    return reminder(a, st, db.get(Store, user.store_id).name, lang)


@router.get("/export")
def export(user: User = Depends(current_user), db: Session = Depends(get_db)):
    book = summary(db, user.store_id)
    accounts = db.scalars(select(CreditAccount).where(CreditAccount.store_id == user.store_id)).all()
    names = {a.id: a.name for a in accounts}
    entries = db.scalars(select(CreditEntry).where(CreditEntry.store_id == user.store_id).order_by(CreditEntry.entry_date)).all()
    return _xlsx({
        "Balances": pd.DataFrame([{"Side": "Owed to you" if r["side"] == "receivable" else "You owe",
                                   "Name": r["name"], "Phone": r["phone"], "Balance (EGP)": r["balance_egp"],
                                   "Overdue (EGP)": r["overdue_egp"], "Days overdue": r["days_overdue"],
                                   "Last payment": r["last_payment"]} for r in book["accounts"]]),
        "All entries": pd.DataFrame([{"Date": e.entry_date, "Name": names.get(e.account_id, ""),
                                      "Type": "Credit" if e.kind == "credit" else "Payment", "Amount (EGP)": e.amount_egp,
                                      "Due date": e.due_date, "Note": e.note} for e in entries]),
    }, "decisionai_credit_book.xlsx")
