"""Customer credit book (دفتر الآجل): balances, what is overdue, and the WhatsApp reminder.

Payments pay off the oldest credit first. A credit is overdue when its due date has passed and it is not fully paid.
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
    left, overdue, oldest_due = paid, 0.0, None
    for c in credits:                       # payments cover the oldest credits first
        rest = max(0.0, c.amount_egp - left)
        left = max(0.0, left - c.amount_egp)
        due = c.due_date or (c.entry_date + timedelta(days=DEFAULT_DAYS))
        if rest > 0.005 and due < today:
            overdue += rest
            oldest_due = due if oldest_due is None or due < oldest_due else oldest_due
    payments = [e for e in entries if e.kind == "payment"]
    last_pay = max((e.entry_date for e in payments), default=None)
    last = max((e.entry_date for e in entries), default=None)
    return {"balance_egp": round(owed - paid, 2), "overdue_egp": round(overdue, 2),
            "days_overdue": (today - oldest_due).days if oldest_due else 0,
            "last_payment": last_pay.isoformat() if last_pay else None, "last_activity": last.isoformat() if last else None,
            "total_credit_egp": round(owed, 2), "total_paid_egp": round(paid, 2)}


def summary(db: Session, store_id: int, today: date | None = None) -> dict:
    accounts = db.scalars(select(CreditAccount).where(CreditAccount.store_id == store_id, CreditAccount.archived.is_(False))
                          .order_by(CreditAccount.name)).all()
    entries = db.scalars(select(CreditEntry).where(CreditEntry.store_id == store_id)).all()
    return book(accounts, entries, today or date.today())


def book(accounts, entries, today: date) -> dict:
    """The whole book from accounts and entries (objects with the model's fields)."""
    by: dict[int, list] = {}
    for e in entries:
        by.setdefault(e.account_id, []).append(e)
    rows = []
    for a in accounts:
        st = account_status(by.get(a.id, []), today)
        rows.append({"id": a.id, "name": a.name, "phone": a.phone, "note": a.note, **st})
    rows.sort(key=lambda r: (-r["overdue_egp"], -r["balance_egp"], r["name"]))
    month = today.replace(day=1)
    collected = sum(e.amount_egp for e in entries if e.kind == "payment" and e.entry_date >= month)
    given = sum(e.amount_egp for e in entries if e.kind == "credit" and e.entry_date >= month)
    return {"today": today.isoformat(), "accounts": rows,
            "total_owed_egp": round(sum(max(0, r["balance_egp"]) for r in rows), 2),
            "overdue_egp": round(sum(r["overdue_egp"] for r in rows), 2),
            "customers_owing": sum(1 for r in rows if r["balance_egp"] > 0.005),
            "customers_overdue": sum(1 for r in rows if r["overdue_egp"] > 0.005),
            "collected_this_month_egp": round(collected, 2), "credit_this_month_egp": round(given, 2)}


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


def demo_entries(today: date):
    """(account fields, [entry fields]) for the demo store, dated relative to today."""
    for name, note, lines in DEMO_BOOK:
        yield {"name": name, "phone": "", "note": note}, [
            {"kind": k, "amount_egp": float(a), "entry_date": today - timedelta(days=d),
             "due_date": (today - timedelta(days=d) + timedelta(days=DEFAULT_DAYS)) if k == "credit" else None, "note": n}
            for k, a, d, n in lines]
