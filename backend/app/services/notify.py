"""Notifications inside the website, plus alerts by email (SMTP) and WhatsApp (WhatsApp Business Cloud API).

After every model run, each active user gets the notifications they turned on in Settings, in their language.
One short summary is then sent to each user by the channels they chose. Every send is logged in alert_deliveries,
including when a channel is not configured, so the Notifications screen can say what happened.
"""
from __future__ import annotations

import logging
import re
import smtplib
import ssl
from datetime import date, datetime
from email.message import EmailMessage

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..ml import calendar_eg as cal
from ..models import AlertDelivery, ModelRun, Notification, User

log = logging.getLogger(__name__)

KINDS = ("urgent_restock", "weekly_plan", "high_value", "seasons")
DEFAULT_NOTIFICATIONS = {k: True for k in KINDS}
DEFAULT_CHANNELS = {"email": True, "whatsapp": False}
SEASON_EVENTS = ("Pre-Ramadan", "Ramadan", "Eid al-Fitr", "Pre-Eid al-Adha", "Eid al-Adha", "Back to school", "White Friday")


def prefs_of(user: User) -> tuple[dict, dict]:
    p = user.preferences or {}
    return {**DEFAULT_NOTIFICATIONS, **(p.get("notifications") or {})}, {**DEFAULT_CHANNELS, **(p.get("channels") or {})}


def _egp(v: float, ar: bool) -> str:
    if v >= 1e6:
        s = f"{v / 1e6:.1f}M"
    elif v >= 1e3:
        s = f"{v / 1e3:.0f}K"
    else:
        s = f"{v:,.0f}"
    return f"{s} ج.م" if ar else f"EGP {s}"


def _day(iso: str, ar: bool) -> str:
    d = date.fromisoformat(str(iso)[:10])
    months_ar = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
    return f"{d.day} {months_ar[d.month - 1]}" if ar else d.strftime("%-d %b")


def run_messages(run: ModelRun, ar: bool) -> list[dict]:
    """The notifications a finished run produces, before user preferences are applied."""
    info = run.info or {}
    kpis = info.get("kpis") or {}
    acts = kpis.get("actions") or {}
    out = []
    urgent = int((acts.get("Restock – urgent") or {}).get("products", 0))
    if urgent:
        risk = float((acts.get("Restock – urgent") or {}).get("margin_at_risk_egp", 0))
        out.append({"kind": "urgent_restock", "level": "critical", "link": "/inventory?action=urgent",
                    "title": f"{urgent} منتج محتاج يتطلب فورًا" if ar else f"{urgent} products need restocking now",
                    "body": (f"لو ما اتطلبوش، ربح ممكن يضيع: {_egp(risk, ar)}." if ar else
                             f"{_egp(risk, ar)} of profit is at risk if they are not ordered.")})
    plan = float(kpis.get("purchase_plan_egp") or 0)
    if plan:
        n_sup = int(kpis.get("suppliers_to_order") or 0)
        out.append({"kind": "weekly_plan", "level": "info", "link": "/inventory",
                    "title": f"خطة الشراء الأسبوع ده: {_egp(plan, ar)}" if ar else f"This week's purchase plan: {_egp(plan, ar)}",
                    "body": (f"{int(kpis.get('products_to_order') or 0)} منتج من {n_sup} مورد." if ar else
                             f"{int(kpis.get('products_to_order') or 0)} products from {n_sup} suppliers.")})
    lapsed = int(info.get("high_value_lapsed") or 0)
    if lapsed:
        out.append({"kind": "high_value", "level": "warning", "link": "/customers",
                    "title": f"{lapsed} عملاء مهمين بطلوا يطلبوا" if ar else f"{lapsed} high-value customers stopped ordering",
                    "body": ("من أعلى 10% في الإنفاق ومطلبوش من أكتر من 6 شهور. كلمهم الأسبوع ده." if ar else
                             "They are in the top 10% by spend and have not ordered for over 6 months. Call them this week.")})
    today = run.today or date.today()
    events = cal.upcoming_events(run.today) if run.today else (info.get("upcoming_events") or [])
    for e in events:
        if e.get("event") in SEASON_EVENTS:
            days = (date.fromisoformat(str(e["start"])[:10]) - today).days
            if 0 <= days <= 60:
                out.append({"kind": "seasons", "level": "warning", "link": "/forecasts",
                            "title": f"{e['event']} يبدأ {_day(e['start'], ar)}" if ar else f"{e['event']} starts {_day(e['start'], ar)}",
                            "body": (f"فاضل {days} يوم. راجع التوقعات واطلب البضاعة اللي مدة توريدها طويلة بدري." if ar else
                                     f"{days} days to go. Check the forecasts and order long-lead-time items early.")})
                break
    return out


# ---------------------------------------------------------------- sending

def _log(db: Session, **kw) -> AlertDelivery:
    d = AlertDelivery(**kw)
    db.add(d)
    return d


def send_email(to: str, subject: str, text: str) -> tuple[str, str]:
    """Returns (status, error). status is sent | failed | not_configured."""
    if not settings.email_ready:
        return "not_configured", "SMTP_HOST is not set"
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.smtp_from, to, subject
    msg.set_content(text)
    try:
        if settings.smtp_ssl:
            server = smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15)
            server.starttls(context=ssl.create_default_context())
        with server:
            if settings.smtp_user:
                server.login(settings.smtp_user, settings.smtp_password)
            server.send_message(msg)
        return "sent", ""
    except Exception as e:  # noqa: BLE001 - any SMTP problem is logged, never raised to the user
        log.warning("Email to %s failed: %s", to, e)
        return "failed", str(e)[:500]


def whatsapp_number(phone: str) -> str:
    """Egyptian numbers to international format: 010xxxxxxxx -> 2010xxxxxxxx."""
    digits = re.sub(r"\D", "", phone or "")
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 11:
        digits = "2" + digits
    return digits


def send_whatsapp(phone: str, text: str) -> tuple[str, str]:
    if not settings.whatsapp_ready:
        return "not_configured", "WHATSAPP_TOKEN / WHATSAPP_PHONE_ID are not set"
    to = whatsapp_number(phone)
    if len(to) < 10:
        return "failed", "No valid phone number in the profile"
    if settings.whatsapp_template:
        payload = {"messaging_product": "whatsapp", "to": to, "type": "template",
                   "template": {"name": settings.whatsapp_template, "language": {"code": settings.whatsapp_template_lang},
                                "components": [{"type": "body", "parameters": [{"type": "text", "text": text[:1000]}]}]}}
    else:
        payload = {"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text[:4000]}}
    try:
        r = httpx.post(f"https://graph.facebook.com/v21.0/{settings.whatsapp_phone_id}/messages", json=payload,
                       headers={"Authorization": f"Bearer {settings.whatsapp_token}"}, timeout=15)
        if r.status_code >= 400:
            return "failed", r.text[:500]
        return "sent", ""
    except httpx.HTTPError as e:
        return "failed", str(e)[:500]


def deliver(db: Session, user: User, subject: str, text: str, kind: str = "alerts", run_id: int | None = None,
            channels: dict | None = None) -> list[AlertDelivery]:
    _, chosen = prefs_of(user)
    chosen = channels if channels is not None else chosen
    out = []
    if chosen.get("email"):
        status, err = send_email(user.email, subject, text)
        out.append(_log(db, store_id=user.store_id, user_id=user.id, run_id=run_id, channel="email", kind=kind,
                        recipient=user.email, subject=subject, status=status, error=err))
    phone = (user.preferences or {}).get("phone", "")
    if chosen.get("whatsapp"):
        status, err = send_whatsapp(phone, f"{subject}\n\n{text}")
        out.append(_log(db, store_id=user.store_id, user_id=user.id, run_id=run_id, channel="whatsapp", kind=kind,
                        recipient=phone or "-", subject=subject, status=status, error=err))
    return out


# ---------------------------------------------------------------- after a model run

def notify_run(db: Session, run: ModelRun) -> int:
    """Create notifications for a finished (or failed) run and send the alert summary. Returns notifications created."""
    users = db.scalars(select(User).where(User.store_id == run.store_id, User.is_active.is_(True))).all()
    created = 0
    for u in users:
        ar = (u.preferences or {}).get("language") == "ar"
        wanted, _ = prefs_of(u)
        if run.status == "failed":
            msgs = [{"kind": "analysis_failed", "level": "critical", "link": "/upload",
                     "title": "التحليل ما اكتملش" if ar else "The analysis did not finish",
                     "body": run.error[:300]}]
        else:
            msgs = [m for m in run_messages(run, ar) if wanted.get(m["kind"], True)]
        for m in msgs:
            db.add(Notification(store_id=run.store_id, user_id=u.id, run_id=run.id, **m))
            created += 1
        if msgs:
            subject = ("Decisionai: " + msgs[0]["title"]) if len(msgs) == 1 else (
                f"Decisionai: {len(msgs)} تنبيهات جديدة" if ar else f"Decisionai: {len(msgs)} new alerts")
            lines = [f"• {m['title']}\n  {m['body']}" for m in msgs]
            link = f"{settings.app_url}/#/notifications"
            text = "\n\n".join(lines) + ("\n\nافتح Decisionai: " if ar else "\n\nOpen Decisionai: ") + link
            deliver(db, u, subject, text, run_id=run.id)
    db.commit()
    return created


def notify_user(db: Session, user: User, kind: str, title: str, body: str = "", link: str = "", level: str = "info") -> Notification:
    n = Notification(store_id=user.store_id, user_id=user.id, kind=kind, level=level, title=title, body=body, link=link)
    db.add(n)
    return n


def channels_status() -> dict:
    return {"email": settings.email_ready, "whatsapp": settings.whatsapp_ready}


def stamp() -> datetime:
    return datetime.utcnow()
