"""Alert texts and phone numbers, without a database."""
from datetime import date
from types import SimpleNamespace

from app.services.notify import run_messages, whatsapp_number


def fake_run():
    return SimpleNamespace(today=date(2025, 11, 30), info={
        "kpis": {"purchase_plan_egp": 6_004_015, "products_to_order": 922, "suppliers_to_order": 12,
                 "actions": {"Restock – urgent": {"products": 649, "margin_at_risk_egp": 1_250_000}}},
        "high_value_lapsed": 3,
        "upcoming_events": [{"event": "White Friday", "start": "2025-11-28"}, {"event": "Pre-Ramadan", "start": "2026-01-20"}]})


def test_run_messages_in_english():
    msgs = {m["kind"]: m for m in run_messages(fake_run(), ar=False)}
    assert msgs["urgent_restock"]["title"] == "649 products need restocking now"
    assert msgs["weekly_plan"]["title"] == "This week's purchase plan: EGP 6.0M"
    assert msgs["high_value"]["link"] == "/customers"
    assert msgs["seasons"]["title"] == "Pre-Ramadan starts 20 Jan"        # past events are skipped


def test_run_messages_in_arabic():
    msgs = run_messages(fake_run(), ar=True)
    assert all(any("؀" <= c <= "ۿ" for c in m["title"]) for m in msgs)


def test_egyptian_numbers_for_whatsapp():
    assert whatsapp_number("010 1234 5678") == "201012345678"
    assert whatsapp_number("+20 100 000 0000") == "201000000000"
    assert whatsapp_number("00201112223334") == "201112223334"
