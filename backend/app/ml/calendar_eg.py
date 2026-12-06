"""Egyptian retail calendar: store opening days, public holidays and the seasonal events that move sales.

The same rules were used to build the Decisionai v2 dataset and the forecasting notebook, so the
models see the same features in training and in production.

Where the dates come from (strongest first), for every event and year:
  1. "admin"    - set by a Decisionai admin on the Admin screen (for example right after Dar al-Ifta's announcement)
  2. "synced"   - read from the online Egypt holiday calendar (services/calendar_sync.py, refreshed every day)
  3. "official" - announced dates kept in OFFICIAL below (2023-2026)
  4. "computed" - calculated for any year: Islamic dates from the Umm al-Qura Hijri calendar (hijridate),
                  Coptic Easter from the Orthodox Easter rule, school start as the third Saturday of September.
                  These are shown as "expected" until a stronger source confirms them.
No date has to be typed into the code again: future years are computed, then corrected automatically.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

try:
    from hijridate import Gregorian, Hijri
except ImportError:  # pragma: no cover - listed in requirements.txt
    Hijri = Gregorian = None

D = pd.Timestamp
TD = pd.Timedelta

KEYS = ["ramadan_start", "eid_fitr", "eid_adha", "school_start", "coptic_easter", "sham_el_nessim", "islamic_new_year",
        "prophet_birthday"]
KEY_LABELS = {"ramadan_start": "First day of Ramadan", "eid_fitr": "Eid al-Fitr (first day)", "eid_adha": "Eid al-Adha (first day)",
              "school_start": "School year starts", "coptic_easter": "Coptic Easter", "sham_el_nessim": "Sham El-Nessim",
              "islamic_new_year": "Islamic New Year", "prophet_birthday": "Prophet's Birthday"}
SOURCE_RANK = {"admin": 4, "synced": 3, "official": 2, "computed": 1}

# Announced dates in Egypt (Dar al-Ifta, Cabinet and Ministry of Education announcements).
OFFICIAL = {
    ("ramadan_start", 2023): "2023-03-23", ("eid_fitr", 2023): "2023-04-21",
    ("ramadan_start", 2024): "2024-03-11", ("eid_fitr", 2024): "2024-04-10",
    ("ramadan_start", 2025): "2025-03-01", ("eid_fitr", 2025): "2025-03-31",
    ("ramadan_start", 2026): "2026-02-19", ("eid_fitr", 2026): "2026-03-20",
    ("eid_adha", 2023): "2023-06-28", ("eid_adha", 2024): "2024-06-16", ("eid_adha", 2025): "2025-06-06", ("eid_adha", 2026): "2026-05-27",
    ("school_start", 2023): "2023-09-30", ("school_start", 2024): "2024-09-21", ("school_start", 2025): "2025-09-20",
    ("school_start", 2026): "2026-09-12",
    ("coptic_easter", 2023): "2023-04-16", ("coptic_easter", 2024): "2024-05-05", ("coptic_easter", 2025): "2025-04-20",
    ("coptic_easter", 2026): "2026-04-12",
    ("sham_el_nessim", 2023): "2023-04-17", ("sham_el_nessim", 2024): "2024-05-06", ("sham_el_nessim", 2025): "2025-04-21",
    ("sham_el_nessim", 2026): "2026-04-13",
    ("islamic_new_year", 2023): "2023-07-19", ("islamic_new_year", 2024): "2024-07-07", ("islamic_new_year", 2025): "2025-06-26",
    ("islamic_new_year", 2026): "2026-06-16",
    ("prophet_birthday", 2023): "2023-09-27", ("prophet_birthday", 2024): "2024-09-15", ("prophet_birthday", 2025): "2025-09-04",
    ("prophet_birthday", 2026): "2026-08-25",
}
EID_FITR_DAYS = 3
EID_ADHA_DAYS = 4

# Dates from the database (admin and synced), loaded by services/calendar_sync.load_overrides().
_overrides: dict[tuple[str, int], tuple[pd.Timestamp, str]] = {}


def set_overrides(rows) -> None:
    """rows: iterable of (key, year, date, source). Keeps the strongest source per (key, year)."""
    _overrides.clear()
    for key, year, d, source in rows:
        cur = _overrides.get((key, year))
        if cur is None or SOURCE_RANK[source] > SOURCE_RANK[cur[1]]:
            _overrides[(key, year)] = (D(d), source)


def _hijri_in_year(year: int, month: int, day: int) -> pd.Timestamp | None:
    if Hijri is None or not 1925 <= year <= 2076:
        return None
    h = Gregorian(year, 6, 30).to_hijri().year
    for hy in (h - 1, h, h + 1):
        g = Hijri(hy, month, day).to_gregorian()
        if g.year == year:
            return D(g.isoformat())
    return None


def coptic_easter(year: int) -> pd.Timestamp:
    """Orthodox (Coptic) Easter: Meeus' Julian-calendar rule, plus 13 days to the Gregorian calendar (1900-2099)."""
    a, b, c = year % 4, year % 7, year % 19
    d = (19 * c + 15) % 30
    e = (2 * a + 4 * b - d + 34) % 7
    month, day = divmod(d + e + 114, 31)
    return D(date(year, month, day + 1)) + TD(days=13)


def computed(key: str, year: int) -> pd.Timestamp | None:
    if key == "ramadan_start":
        return _hijri_in_year(year, 9, 1)
    if key == "eid_fitr":
        return _hijri_in_year(year, 10, 1)
    if key == "eid_adha":
        return _hijri_in_year(year, 12, 10)
    if key == "islamic_new_year":
        return _hijri_in_year(year, 1, 1)
    if key == "prophet_birthday":
        return _hijri_in_year(year, 3, 12)
    if key == "coptic_easter":
        return coptic_easter(year)
    if key == "sham_el_nessim":
        return coptic_easter(year) + TD(days=1)
    if key == "school_start":                      # third Saturday of September
        first = D(f"{year}-09-01")
        return first + TD(days=(5 - first.weekday()) % 7 + 14)
    raise KeyError(key)


def resolve(key: str, year: int) -> tuple[pd.Timestamp | None, str]:
    """The best known date for an event in a year, and where it came from."""
    best = _overrides.get((key, year))
    if best:
        return best
    if (key, year) in OFFICIAL:
        return D(OFFICIAL[(key, year)]), "official"
    return computed(key, year), "computed"


def ramadan(year: int) -> tuple[pd.Timestamp, pd.Timestamp, str] | None:
    """(first day, last day, weakest source). If only one of the start or Eid is confirmed, the other follows it."""
    start, s1 = resolve("ramadan_start", year)
    eid, s2 = resolve("eid_fitr", year)
    if start is None or eid is None:
        return None
    c_start, c_eid = computed("ramadan_start", year), computed("eid_fitr", year)
    length = (c_eid - c_start) if c_start is not None and c_eid is not None else TD(days=30)
    if s1 == "computed" and s2 != "computed":
        start = eid - length
    elif s2 == "computed" and s1 != "computed":
        eid = start + length
    if not TD(days=28) <= eid - start <= TD(days=31):   # a typing error must not break the calendar
        eid = start + length
    weakest = min((s1, s2), key=SOURCE_RANK.get)
    return start, eid - TD(days=1), weakest


EVENT_SOURCE_KEYS = {"Pre-Ramadan": "ramadan", "Ramadan": "ramadan", "Last 10 days of Ramadan": "ramadan",
                     "Eid al-Fitr": "ramadan", "Pre-Eid al-Adha": "eid_adha", "Eid al-Adha": "eid_adha",
                     "Back to school": "school_start"}


def event_source(event: str, year: int) -> str:
    k = EVENT_SOURCE_KEYS.get(event)
    if k is None:
        return "fixed"                                # same date every year (White Friday, Summer...)
    if k == "ramadan":
        r = ramadan(year)
        return r[2] if r else "computed"
    return resolve(k, year)[1]


FIXED_HOLIDAYS = {   # month-day -> name
    "01-07": "Coptic Christmas", "01-25": "Revolution Day (25 January)", "04-25": "Sinai Liberation Day",
    "05-01": "Labour Day", "06-30": "June 30 Revolution", "07-23": "Revolution Day (23 July)",
    "10-06": "Armed Forces Day",
}

EVENTS = ["Pre-Ramadan", "Ramadan", "Last 10 days of Ramadan", "Eid al-Fitr", "Pre-Eid al-Adha", "Eid al-Adha",
          "Back to school", "White Friday", "New Year & Coptic Christmas", "Mother's Day", "Valentine's Day",
          "Summer", "Post-holiday lull"]


def feature_name(event: str) -> str:
    return "ev_" + event.lower().replace("'", "").replace("&", "and").replace("-", "_").replace(" ", "_")


FEATURES = {e: feature_name(e) for e in EVENTS}

# Gift occasions only move gift-type categories. Without this rule, with each event seen only twice,
# models learn false effects (for example "Valentine's week lowers kitchen sales").
EVENT_CATEGORIES = {
    "ev_valentines_day": {"Party and gifts"},
    "ev_mothers_day": {"Party and gifts", "Bath and personal care", "Home decor and lighting"},
}


def _event_windows(year: int) -> list[tuple[str, pd.Timestamp, pd.Timestamp]]:
    w = []
    r = ramadan(year)
    if r:
        rs, re_, _ = r
        w += [("Pre-Ramadan", rs - TD(days=30), rs - TD(days=1)),
              ("Ramadan", rs, re_ - TD(days=10)),
              ("Last 10 days of Ramadan", re_ - TD(days=9), re_),
              ("Eid al-Fitr", re_ + TD(days=1), re_ + TD(days=EID_FITR_DAYS))]
    a, _ = resolve("eid_adha", year)
    if a is not None:
        w += [("Pre-Eid al-Adha", a - TD(days=10), a - TD(days=2)),
              ("Eid al-Adha", a, a + TD(days=EID_ADHA_DAYS - 1))]
    s, _ = resolve("school_start", year)
    if s is not None:
        w.append(("Back to school", s - TD(days=35), s + TD(days=5)))
    w += [("White Friday", D(f"{year}-11-15"), D(f"{year}-11-30")),
          ("Summer", D(f"{year}-07-01"), D(f"{year}-08-20")),
          ("Mother's Day", D(f"{year}-03-10"), D(f"{year}-03-20")),
          ("Valentine's Day", D(f"{year}-02-07"), D(f"{year}-02-13")),
          ("Post-holiday lull", D(f"{year}-01-08"), D(f"{year}-02-10")),
          ("New Year & Coptic Christmas", D(f"{year}-12-10"), D(f"{year + 1}-01-06"))]
    return w


def eid_days(year: int) -> dict[pd.Timestamp, str]:
    out = {}
    r = ramadan(year)
    if r:
        first = r[1] + TD(days=1)
        for i in range(EID_FITR_DAYS):
            out[first + TD(days=i)] = f"Eid al-Fitr (day {i + 1})"
    a, _ = resolve("eid_adha", year)
    if a is not None:
        for i in range(EID_ADHA_DAYS):
            out[a + TD(days=i)] = f"Eid al-Adha (day {i + 1})"
    return out


def daily_calendar(start, end, closed_weekday: int = 4) -> pd.DataFrame:
    """One row per day. closed_weekday: 4 = Friday (Python weekday numbers)."""
    days = pd.DataFrame({"date": pd.date_range(pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize())})
    years = range(days.date.dt.year.min() - 1, days.date.dt.year.max() + 1)
    holidays: dict[pd.Timestamp, str] = {}
    windows = []
    for y in years:
        holidays.update(eid_days(y))
        a, _ = resolve("eid_adha", y)
        if a is not None:
            holidays[a - TD(days=1)] = "Arafat Day"
        for md, name in FIXED_HOLIDAYS.items():
            holidays.setdefault(D(f"{y}-{md}"), name)
        for key, name in (("coptic_easter", "Coptic Easter"), ("sham_el_nessim", "Sham El-Nessim"),
                          ("islamic_new_year", "Islamic New Year"), ("prophet_birthday", "Prophet's Birthday")):
            d, _ = resolve(key, y)
            if d is not None:
                holidays.setdefault(d, name)
        windows += _event_windows(y)
    first_eid_days = {d for d, n in holidays.items() if n.endswith("(day 1)")}
    days["is_store_open"] = (days.date.dt.weekday != closed_weekday) & ~days.date.isin(first_eid_days)
    days["holiday_name"] = days.date.map(holidays)
    days["is_public_holiday"] = days.holiday_name.notna()
    days["events"] = ""
    for name, a, b in windows:
        m = days.date.between(a, b)
        days.loc[m, "events"] = days.loc[m, "events"].map(lambda s, n=name: f"{s}; {n}" if s else n)
    return days


def week_end(dates: pd.Series) -> pd.Series:
    """Saturday-Friday weeks, labelled by their Friday."""
    return pd.to_datetime(dates).dt.to_period("W-FRI").dt.end_time.dt.normalize()


def weekly_features(start, end) -> pd.DataFrame:
    """Calendar features per week (index = week-ending Friday)."""
    days = daily_calendar(start, end)
    x = pd.DataFrame({"week": week_end(days.date), "open_days": days.is_store_open.astype(int),
                      "public_holiday_days": (days.is_public_holiday & ~days.holiday_name.fillna("").str.startswith("Eid")).astype(int)})
    for e in EVENTS:
        x[FEATURES[e]] = days.events.map(lambda s, e=e: e in s.split("; ")).astype(int)
    return x.groupby("week").sum()


def series_features(features: pd.DataFrame, weeks, category: str | None) -> pd.DataFrame:
    """Features for one series; gift events are switched off for unrelated categories."""
    x = features.loc[weeks].copy()
    for col, cats in EVENT_CATEGORIES.items():
        if category not in cats:
            x[col] = 0
    return x


def key_dates(years) -> list[dict]:
    """Every season date for the given years with its source, for the Admin calendar screen."""
    out = []
    for y in years:
        for key in KEYS:
            d, src = resolve(key, y)
            if key in ("ramadan_start", "eid_fitr"):
                r = ramadan(y)
                if r:
                    d = r[0] if key == "ramadan_start" else r[1] + TD(days=1)
            if d is not None:
                out.append({"key": key, "label": KEY_LABELS[key], "year": y, "date": d.date().isoformat(), "source": src,
                            "computed": (computed(key, y).date().isoformat() if computed(key, y) is not None else None)})
    return sorted(out, key=lambda r: r["date"])


def upcoming_events(today, days_ahead: int = 120) -> list[dict]:
    """Next seasonal events, for alerts such as 'Pre-Ramadan starts 20 Jan'."""
    today = pd.Timestamp(today).normalize()
    out = []
    for y in (today.year, today.year + 1):
        for name, a, b in _event_windows(y):
            if today <= a <= today + TD(days=days_ahead):
                src = event_source(name, y)
                out.append({"event": name, "start": a.date().isoformat(), "end": b.date().isoformat(),
                            "source": src, "expected_date": src == "computed"})
    return sorted(out, key=lambda e: e["start"])
