"""Credit book (ليك وعليك): what customers owe the shop and what the shop owes suppliers and others.

Both sides work the same way: a credit line is goods taken (or bought) on credit, a payment pays off the oldest credit
first, and a credit is late when its due date has passed and it is not fully paid. The summary adds the net position
and the money due in and out over the next 7 days, so the owner knows whether there will be enough cash.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from urllib.parse import quote

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CreditAccount, CreditEntry

DEFAULT_DAYS = 30


def account_status(entries: list[CreditEntry], today: date) -> dict:
    credits = sorted([e for e in entries if e.kind == "credit"], key=lambda e: (e.entry_date, e.id))
    paid = sum(e.amount_egp for e in entries if e.kind == "payment")
    owed = sum(e.amount_egp for e in credits)
    left, overdue, oldest_due, soon, next_due = paid, 0.0, None, 0.0, None
    for c in credits:                       # payments cover the oldest credits first
        rest = max(0.0, c.amount_egp - left)
        left = max(0.0, left - c.amount_egp)
        due = c.due_date or (c.entry_date + timedelta(days=DEFAULT_DAYS))
        if rest > 0.005 and due < today:
            overdue += rest
            oldest_due = due if oldest_due is None or due < oldest_due else oldest_due
        elif rest > 0.005:
            next_due = due if next_due is None or due < next_due else next_due
            if due <= today + timedelta(days=7):
                soon += rest
    payments = [e for e in entries if e.kind == "payment"]
    last_pay = max((e.entry_date for e in payments), default=None)
    last = max((e.entry_date for e in entries), default=None)
    return {"balance_egp": round(owed - paid, 2), "overdue_egp": round(overdue, 2),
            "days_overdue": (today - oldest_due).days if oldest_due else 0,
            "last_payment": last_pay.isoformat() if last_pay else None, "last_activity": last.isoformat() if last else None,
            "due_soon_egp": round(soon, 2), "next_due": next_due.isoformat() if next_due else None,
            "total_credit_egp": round(owed, 2), "total_paid_egp": round(paid, 2)}


def summary(db: Session, store_id: int, today: date | None = None) -> dict:
    accounts = db.scalars(select(CreditAccount).where(CreditAccount.store_id == store_id, CreditAccount.archived.is_(False))
                          .order_by(CreditAccount.name)).all()
    entries = db.scalars(select(CreditEntry).where(CreditEntry.store_id == store_id)).all()
    return book(accounts, entries, today or date.today())


def _side(rows: list[dict], entries, ids: set[int], today: date, kind_paid: str) -> dict:
    month = today.replace(day=1)
    mine = [e for e in entries if e.account_id in ids]
    return {"total_egp": round(sum(max(0, r["balance_egp"]) for r in rows), 2),
            "overdue_egp": round(sum(r["overdue_egp"] for r in rows), 2),
            "due_7d_egp": round(sum(r["overdue_egp"] + r["due_soon_egp"] for r in rows), 2),
            "people": sum(1 for r in rows if r["balance_egp"] > 0.005),
            "people_overdue": sum(1 for r in rows if r["overdue_egp"] > 0.005),
            kind_paid: round(sum(e.amount_egp for e in mine if e.kind == "payment" and e.entry_date >= month), 2),
            "credit_this_month_egp": round(sum(e.amount_egp for e in mine if e.kind == "credit" and e.entry_date >= month), 2)}


def book(accounts, entries, today: date) -> dict:
    """The whole book from accounts and entries (objects with the model's fields)."""
    by: dict[int, list] = {}
    for e in entries:
        by.setdefault(e.account_id, []).append(e)
    rows = []
    for a in accounts:
        st = account_status(by.get(a.id, []), today)
        rows.append({"id": a.id, "name": a.name, "phone": a.phone, "note": a.note,
                     "side": getattr(a, "side", "receivable") or "receivable", "supplier_id": getattr(a, "supplier_id", "") or "", **st})
    rows.sort(key=lambda r: (-r["overdue_egp"], -r["balance_egp"], r["name"]))
    rec = [r for r in rows if r["side"] == "receivable"]
    pay = [r for r in rows if r["side"] == "payable"]
    owed_to_you = _side(rec, entries, {r["id"] for r in rec}, today, "collected_this_month_egp")
    you_owe = _side(pay, entries, {r["id"] for r in pay}, today, "paid_this_month_egp")
    return {"today": today.isoformat(), "accounts": rows, "owed_to_you": owed_to_you, "you_owe": you_owe,
            "net_egp": round(owed_to_you["total_egp"] - you_owe["total_egp"], 2),
            "next_7_days": {"in_egp": owed_to_you["due_7d_egp"], "out_egp": you_owe["due_7d_egp"],
                            "gap_egp": round(owed_to_you["due_7d_egp"] - you_owe["due_7d_egp"], 2)},
            # kept for the customer side, as before
            "total_owed_egp": owed_to_you["total_egp"], "overdue_egp": owed_to_you["overdue_egp"],
            "customers_owing": owed_to_you["people"], "customers_overdue": owed_to_you["people_overdue"],
            "collected_this_month_egp": owed_to_you["collected_this_month_egp"],
            "credit_this_month_egp": owed_to_you["credit_this_month_egp"]}


def wa_number(phone: str) -> str:
    """Egyptian numbers in international form for a wa.me link: 010... becomes 2010..."""
    d = re.sub(r"\D", "", phone or "")
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("0") and len(d) == 11:
        d = "2" + d
    return d


def reminder(account: CreditAccount, status: dict, store_name: str, lang: str = "ar") -> dict:
    amount = f"{status['balance_egp']:,.0f}"
    if lang == "ar":
        text = (f"أهلاً {account.name}، معاك {store_name}. حابين نفكّرك بلطف إن الحساب عندنا {amount} جنيه. "
                f"تقدر تعدّي تسدده في المحل أو تحوّله، وأي استفسار إحنا موجودين. شكراً ليك!")
    else:
        text = (f"Hello {account.name}, this is {store_name}. A friendly reminder that your balance with us is EGP {amount}. "
                f"You can pay at the shop or by transfer, and we are happy to help with any question. Thank you!")
    number = wa_number(account.phone)
    return {"text": text, "phone": number, "whatsapp_url": f"https://wa.me/{number}?text={quote(text)}" if number else None}


# Sample customers for the demo store: invented names, no phone numbers, so a reminder never reaches a real person.
DEMO_BOOK = [
    ("Hagg Mahmoud (grocery next door)", "Pays at the end of each month", [("credit", 1850, 52, "Kitchen set"), ("payment", 1000, 30, "Cash"), ("credit", 640, 12, "Storage boxes")]),
    ("Om Youssef", "", [("credit", 920, 41, "Lanterns for Ramadan"), ("credit", 380, 20, "Candles")]),
    ("Kareem from the café", "", [("credit", 2400, 70, "Cups and plates"), ("payment", 1200, 45, "InstaPay"), ("payment", 600, 15, "Cash")]),
    ("Mrs. Salwa", "Good customer, always pays", [("credit", 560, 9, "Gift wrap")]),
    ("Ahmed the teacher", "", [("credit", 1300, 95, "School supplies"), ("payment", 300, 60, "Cash")]),
    ("Nadia's boutique", "", [("credit", 3100, 25, "Decor for the shop"), ("payment", 3100, 3, "Bank transfer")]),
]


DEMO_PAYABLES = [
    (0, "Pays every 2 weeks", [("credit", 8500, 40, "Kitchen stock"), ("payment", 5000, 20, "Bank transfer"), ("credit", 4200, 5, "New order")]),
    (1, "", [("credit", 6300, 26, "Lanterns and decorations"), ("payment", 2000, 10, "Cash")]),
    (None, "Shop rent", [("credit", 7000, 10, "This month's rent")]),
]


def demo_entries(today: date, suppliers: list[tuple[str, str]] | None = None):
    """(account fields, [entry fields]) for the demo store, dated relative to today. suppliers: (id, name) to owe."""
    for name, note, lines in DEMO_BOOK:
        yield {"name": name, "phone": "", "note": note, "side": "receivable"}, _lines(lines, today)
    for k, note, lines in DEMO_PAYABLES:
        if k is None:
            acc = {"name": "Landlord (Mr. Fathy)", "phone": "", "note": note, "side": "payable", "supplier_id": ""}
        elif suppliers and k < len(suppliers):
            acc = {"name": suppliers[k][1], "phone": "", "note": note, "side": "payable", "supplier_id": suppliers[k][0]}
        else:
            continue
        yield acc, _lines(lines, today, days=14)


def _lines(lines, today: date, days: int = DEFAULT_DAYS):
    return [
            {"kind": k, "amount_egp": float(a), "entry_date": today - timedelta(days=d),
             "due_date": (today - timedelta(days=d) + timedelta(days=days)) if k == "credit" else None, "note": n}
            for k, a, d, n in lines]
