"""Egyptian retail calendar: store opening days, public holidays and the seasonal events that move sales.

The same rules were used to build the Decisionai v2 dataset and the forecasting notebook, so the
models see the same features in training and in production.

Dates for 2023-2025 are the official ones. Dates from 2026 onwards are the expected (astronomical)
dates; update them in EXPECTED below when the official announcement is made.
"""
from __future__ import annotations

import pandas as pd

D = pd.Timestamp
TD = pd.Timedelta

# first day of Ramadan, last day of Ramadan (Eid al-Fitr starts the next day)
RAMADAN = {
    2023: (D("2023-03-23"), D("2023-04-20")),
    2024: (D("2024-03-11"), D("2024-04-09")),
    2025: (D("2025-03-01"), D("2025-03-30")),
    2026: (D("2026-02-19"), D("2026-03-19")),   # expected
    2027: (D("2027-02-08"), D("2027-03-09")),   # expected
}
EID_FITR_DAYS = 3
EID_ADHA = {   # first day of Eid al-Adha
    2023: D("2023-06-28"), 2024: D("2024-06-16"), 2025: D("2025-06-06"),
    2026: D("2026-05-27"), 2027: D("2027-05-16"),   # expected
}
EID_ADHA_DAYS = 4
SCHOOL_START = {
    2023: D("2023-09-30"), 2024: D("2024-09-21"), 2025: D("2025-09-20"),
    2026: D("2026-09-19"), 2027: D("2027-09-18"),   # expected
}
MOVING_HOLIDAYS = {   # date -> name; 2026+ expected
    **{D(d): "Coptic Easter" for d in ["2023-04-16", "2024-05-05", "2025-04-20", "2026-04-12", "2027-05-02"]},
    **{D(d): "Sham El-Nessim" for d in ["2023-04-17", "2024-05-06", "2025-04-21", "2026-04-13", "2027-05-03"]},
    **{D(d): "Islamic New Year" for d in ["2023-07-19", "2024-07-07", "2025-06-26", "2026-06-16", "2027-06-06"]},
    **{D(d): "Prophet's Birthday" for d in ["2023-09-27", "2024-09-15", "2025-09-04", "2026-08-25", "2027-08-14"]},
}
EXPECTED = {"ramadan": [2026, 2027], "eid_adha": [2026, 2027], "school_start": [2026, 2027]}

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
    if year in RAMADAN:
        rs, re_ = RAMADAN[year]
        w += [("Pre-Ramadan", rs - TD(days=30), rs - TD(days=1)),
              ("Ramadan", rs, re_ - TD(days=10)),
              ("Last 10 days of Ramadan", re_ - TD(days=9), re_),
              ("Eid al-Fitr", re_ + TD(days=1), re_ + TD(days=EID_FITR_DAYS))]
    if year in EID_ADHA:
        a = EID_ADHA[year]
        w += [("Pre-Eid al-Adha", a - TD(days=10), a - TD(days=2)),
              ("Eid al-Adha", a, a + TD(days=EID_ADHA_DAYS - 1))]
    if year in SCHOOL_START:
        s = SCHOOL_START[year]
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
    if year in RAMADAN:
        first = RAMADAN[year][1] + TD(days=1)
        for i in range(EID_FITR_DAYS):
            out[first + TD(days=i)] = f"Eid al-Fitr (day {i + 1})"
    if year in EID_ADHA:
        for i in range(EID_ADHA_DAYS):
            out[EID_ADHA[year] + TD(days=i)] = f"Eid al-Adha (day {i + 1})"
    return out


def daily_calendar(start, end, closed_weekday: int = 4) -> pd.DataFrame:
    """One row per day. closed_weekday: 4 = Friday (Python weekday numbers)."""
    days = pd.DataFrame({"date": pd.date_range(pd.Timestamp(start).normalize(), pd.Timestamp(end).normalize())})
    years = range(days.date.dt.year.min() - 1, days.date.dt.year.max() + 1)
    holidays: dict[pd.Timestamp, str] = {}
    windows = []
    for y in years:
        holidays.update(eid_days(y))
        if y in EID_ADHA:
            holidays[EID_ADHA[y] - TD(days=1)] = "Arafat Day"
        for md, name in FIXED_HOLIDAYS.items():
            holidays.setdefault(D(f"{y}-{md}"), name)
        windows += _event_windows(y)
    for d, name in MOVING_HOLIDAYS.items():
        holidays.setdefault(d, name)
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


def upcoming_events(today, days_ahead: int = 120) -> list[dict]:
    """Next seasonal events, for alerts such as 'Pre-Ramadan starts 20 Jan'."""
    today = pd.Timestamp(today).normalize()
    out = []
    for y in (today.year, today.year + 1):
        for name, a, b in _event_windows(y):
            if today <= a <= today + TD(days=days_ahead):
                out.append({"event": name, "start": a.date().isoformat(), "end": b.date().isoformat(),
                            "expected_date": y in EXPECTED["ramadan"] and "Ramadan" in name})
    return sorted(out, key=lambda e: e["start"])
