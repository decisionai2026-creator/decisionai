"""Keeps the season calendar right without code changes.

Every day (and on demand from the Admin screen) the server reads the online Egypt holiday calendar (an iCal
feed, CALENDAR_ICS_URL) and stores the dates it announces as "synced". Admins can also confirm or correct a
date ("admin"). Both override the computed dates in ml/calendar_eg.py, and every screen, alert and the next
forecast use them at once.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from datetime import date, datetime

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db as dbmod
from ..config import settings
from ..ml import calendar_eg as cal
from ..models import CalendarDate, CalendarSync

log = logging.getLogger(__name__)

# Holiday names used by Google, Calendar Labs, Office Holidays and similar feeds -> calendar keys.
NAME_RULES = [
    ("ramadan_start", re.compile(r"ramadan\s*(start|begins?)|(first|1st)\s+day\s+of\s+ramadan|start\s+of\s+ramadan|بداية رمضان|أول أيام رمضان")),
    ("eid_fitr", re.compile(r"eid\s*(al|el|ul)?[\s-]*fitr|small\s+bairam|eid\s+el[\s-]*sughayar|عيد الفطر")),
    ("eid_adha", re.compile(r"eid\s*(al|el|ul)?[\s-]*adha|eid\s+el[\s-]*kebir|eid[\s-]+el[\s-]+kibr|big\s+bairam|عيد الأضحى|عيد الاضحى")),
    ("coptic_easter", re.compile(r"(coptic|orthodox)?\s*easter|عيد القيامة")),
    ("sham_el_nessim", re.compile(r"sham\s*(el|al)?[\s-]*n(e|a)?ss?im|spring\s+festival|شم النسيم")),
    ("islamic_new_year", re.compile(r"islamic\s+new\s+year|hijri\s+new\s+year|hijra|muharram|رأس السنة الهجرية")),
    ("prophet_birthday", re.compile(r"prophet|mawlid|mouled|moulid|milad\s+un\s+nabi|المولد النبوي")),
]
SKIP = re.compile(r"\beve\b|arafat|arafah|ليلة|وقفة|western|catholic", re.I)


def _unfold(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw.startswith((" ", "\t")) and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def parse_ics(text: str) -> list[tuple[str, date]]:
    """(summary, start date) for each event in an iCal file."""
    events, cur = [], None
    for line in _unfold(text):
        if line.startswith("BEGIN:VEVENT"):
            cur = {}
        elif line.startswith("END:VEVENT") and cur is not None:
            if "summary" in cur and "start" in cur:
                events.append((cur["summary"], cur["start"]))
            cur = None
        elif cur is not None and ":" in line:
            name, value = line.split(":", 1)
            field = name.split(";")[0].upper()
            if field == "SUMMARY":
                cur["summary"] = value.replace("\\,", ",").replace("\\;", ";").strip()
            elif field == "DTSTART":
                m = re.match(r"(\d{4})(\d{2})(\d{2})", value.strip())
                if m:
                    cur["start"] = date(int(m[1]), int(m[2]), int(m[3]))
    return events


def season_dates(events: list[tuple[str, date]]) -> dict[tuple[str, int], date]:
    """The first day of each known season in each year (later days of a holiday are ignored)."""
    out: dict[tuple[str, int], date] = {}
    for summary, d in events:
        s = summary.lower()
        if SKIP.search(s):
            continue
        for key, rule in NAME_RULES:
            if rule.search(s):
                k = (key, d.year)
                if k not in out or d < out[k]:
                    out[k] = d
                break
    # a feed that only has Eid al-Fitr still fixes Ramadan through calendar_eg.ramadan()
    return out


def load_overrides(db: Session) -> None:
    rows = db.scalars(select(CalendarDate)).all()
    cal.set_overrides((r.event_key, r.year, r.on_date, r.source) for r in rows)


def sync(db: Session, text: str | None = None) -> CalendarSync:
    """Read the feed (or `text`, for tests) and store its dates. Never raises: the result is logged."""
    entry = CalendarSync(status="ok")
    db.add(entry)
    try:
        if text is None:
            if not settings.calendar_ics_url:
                entry.status = "off"
                db.commit()
                return entry
            r = httpx.get(settings.calendar_ics_url, timeout=20, follow_redirects=True)
            r.raise_for_status()
            text = r.text
        found = season_dates(parse_ics(text))
        if not found:
            raise ValueError("The calendar feed had no season dates (Ramadan, Eid, Easter...).")
        existing = {(r.event_key, r.year): r for r in db.scalars(select(CalendarDate).where(CalendarDate.source == "synced")).all()}
        changed = 0
        for (key, year), d in found.items():
            row = existing.get((key, year))
            if row is None:
                db.add(CalendarDate(event_key=key, year=year, on_date=d, source="synced", note="online holiday calendar"))
                changed += 1
            elif row.on_date != d:
                row.on_date, changed = d, changed + 1
        entry.dates_found, entry.dates_changed = len(found), changed
        db.commit()
    except Exception as e:  # noqa: BLE001 - a failed sync must never stop the app; computed dates still work
        db.rollback()
        log.warning("calendar sync failed: %s", e)
        entry = CalendarSync(status="failed", error=str(e)[:500])
        db.add(entry)
        db.commit()
    load_overrides(db)
    return entry


def set_date(db: Session, key: str, year: int, d: date | None, user_id: int | None, note: str = "") -> None:
    """Admin confirmation or correction; d=None removes the admin date (back to synced/official/computed)."""
    row = db.scalar(select(CalendarDate).where(CalendarDate.event_key == key, CalendarDate.year == year,
                                               CalendarDate.source == "admin"))
    if d is None:
        if row is not None:
            db.delete(row)
    elif row is None:
        db.add(CalendarDate(event_key=key, year=year, on_date=d, source="admin", note=note[:200], updated_by=user_id))
    else:
        row.on_date, row.note, row.updated_by = d, note[:200], user_id
    db.commit()
    load_overrides(db)


def _loop() -> None:
    while True:
        try:
            with dbmod.SessionLocal() as db:
                sync(db)
        except Exception:  # noqa: BLE001
            log.exception("calendar sync loop")
        time.sleep(max(1, settings.calendar_sync_hours) * 3600)


def start_background_sync() -> None:
    """Load saved dates now, then sync in a background thread (startup is never delayed by the network)."""
    with dbmod.SessionLocal() as db:
        load_overrides(db)
    if settings.calendar_ics_url and settings.calendar_sync_hours > 0:
        threading.Thread(target=_loop, name="calendar-sync", daemon=True).start()


def status(db: Session) -> dict:
    last = db.scalars(select(CalendarSync).order_by(CalendarSync.id.desc()).limit(1)).first()
    return {"feed": bool(settings.calendar_ics_url), "every_hours": settings.calendar_sync_hours,
            "last_sync": None if last is None else {"at": str(last.started_at), "status": last.status, "found": last.dates_found,
                                                    "changed": last.dates_changed, "error": last.error}}


def table(years=None) -> list[dict]:
    y = datetime.now().year
    return cal.key_dates(years or range(y - 1, y + 3))
