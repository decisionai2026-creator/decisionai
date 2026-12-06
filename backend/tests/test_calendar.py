"""Season calendar: computed dates for any year, the online holiday feed, and admin corrections."""
from datetime import date

import pandas as pd
import pytest

from app.ml import calendar_eg as cal
from app.services.calendar_sync import parse_ics, season_dates

SAMPLE_ICS = """BEGIN:VCALENDAR
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270208
SUMMARY:Ramadan Start
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270310
SUMMARY:Eid al-Fitr
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270311
SUMMARY:Eid al-Fitr Holiday
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270515
SUMMARY:Arafat Day
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270516
SUMMARY:Eid al-Adha
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270502
SUMMARY:Coptic Easter Sunday
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270503
SUMMARY:Sham El Nessim
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270815
SUMMARY:Prophet Muhammad's
 Birthday
END:VEVENT
BEGIN:VEVENT
DTSTART;VALUE=DATE:20270125
SUMMARY:Revolution Day January 25
END:VEVENT
END:VCALENDAR
"""


@pytest.fixture(autouse=True)
def clean_overrides():
    cal.set_overrides([])
    yield
    cal.set_overrides([])


def test_official_dates_are_kept():
    start, last, src = cal.ramadan(2026)
    assert (start, last, src) == (pd.Timestamp("2026-02-19"), pd.Timestamp("2026-03-19"), "official")
    assert cal.resolve("eid_adha", 2026) == (pd.Timestamp("2026-05-27"), "official")
    assert cal.resolve("school_start", 2026) == (pd.Timestamp("2026-09-12"), "official")


def test_future_years_are_computed_without_code_changes():
    assert cal.computed("ramadan_start", 2027) == pd.Timestamp("2027-02-08")
    assert cal.computed("eid_adha", 2028) == pd.Timestamp("2028-05-05")
    assert [cal.coptic_easter(y).date().isoformat() for y in (2024, 2025, 2026, 2027)] == \
        ["2024-05-05", "2025-04-20", "2026-04-12", "2027-05-02"]
    assert cal.computed("school_start", 2027).weekday() == 5                # a Saturday
    ev = cal.upcoming_events("2026-12-06")
    ram = next(e for e in ev if e["event"] == "Ramadan")
    assert ram["start"] == "2027-02-08" and ram["expected_date"] is True and ram["source"] == "computed"


def test_online_feed_is_parsed():
    found = season_dates(parse_ics(SAMPLE_ICS))
    assert found[("ramadan_start", 2027)] == date(2027, 2, 8)
    assert found[("eid_fitr", 2027)] == date(2027, 3, 10)                    # the first day, not the holiday after
    assert found[("eid_adha", 2027)] == date(2027, 5, 16)                    # Arafat Day is not Eid
    assert found[("prophet_birthday", 2027)] == date(2027, 8, 15)            # folded line read
    assert ("coptic_easter", 2027) in found and ("sham_el_nessim", 2027) in found
    assert not any(k == "islamic_new_year" for k, _ in found)


def test_synced_and_admin_dates_override_in_order():
    cal.set_overrides([("eid_fitr", 2027, "2027-03-10", "synced")])
    start, last, src = cal.ramadan(2027)
    assert last == pd.Timestamp("2027-03-09") and src == "computed"         # start still expected
    cal.set_overrides([("eid_fitr", 2027, "2027-03-10", "synced"), ("ramadan_start", 2027, "2027-02-09", "synced"),
                       ("ramadan_start", 2027, "2027-02-08", "admin")])
    start, last, src = cal.ramadan(2027)
    assert start == pd.Timestamp("2027-02-08") and src == "synced"
    ev = next(e for e in cal.upcoming_events("2026-12-06") if e["event"] == "Ramadan")
    assert ev["expected_date"] is False


def test_only_eid_known_moves_ramadan_with_it():
    cal.set_overrides([("eid_fitr", 2027, "2027-03-11", "admin")])          # announced two days after the calculation
    start, last, _ = cal.ramadan(2027)
    assert last == pd.Timestamp("2027-03-10") and (last - start).days in (28, 29)


def test_daily_calendar_uses_the_resolved_dates():
    cal.set_overrides([("eid_adha", 2027, "2027-05-17", "admin")])
    days = cal.daily_calendar("2027-05-10", "2027-05-20").set_index("date")
    assert days.loc["2027-05-16", "holiday_name"] == "Arafat Day"
    assert days.loc["2027-05-17", "holiday_name"] == "Eid al-Adha (day 1)" and not days.loc["2027-05-17", "is_store_open"]
