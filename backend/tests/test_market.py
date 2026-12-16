"""Market data: reading the dollar, gold and EGX 30 feeds, announced values, and the change shown on screen."""
import dataclasses
from datetime import date, timedelta

import httpx
import pytest

from app import db as dbmod
from app.db import init_db
from app.models import MarketPoint, MarketValue
from app.services import market_data as md

FX = {"result": "success", "time_last_update_unix": 1797465601, "rates": {"USD": 1, "EGP": 52.4}}
GOLD = {"spot_usd_oz": 4200.0, "per_gram_usd": 135.03}
EGX = {"chart": {"result": [{"meta": {"regularMarketPrice": 41234.5, "regularMarketTime": 1797430000}}]}}


def yahoo(price: float) -> dict:
    return {"chart": {"result": [{"meta": {"regularMarketPrice": price, "regularMarketTime": 1797430000}}]}}


def _client(fx=FX, gold=GOLD, egx=EGX, yfx=yahoo(52.4), fail=()):
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        name = ("fx" if "er-api" in host else "gold" if "xaus" in host
                else "yfx" if "EGP" in str(request.url) else "ygold" if "GC" in str(request.url) else "egx")
        if name in fail:
            return httpx.Response(503, json={"error": "down"})
        return httpx.Response(200, json={"fx": fx, "gold": gold, "egx": egx, "yfx": yfx, "ygold": yahoo(4150.0)}[name])
    return httpx.Client(transport=httpx.MockTransport(handler))


@pytest.fixture()
def db():
    init_db()
    with dbmod.SessionLocal() as s:
        for t in (MarketPoint, MarketValue):
            s.query(t).delete()
        s.commit()
        yield s


def test_feeds_are_read():
    rate, day = md.parse_fx(FX)
    assert rate == 52.4 and isinstance(day, date)
    assert md.parse_gold(GOLD) == 4200.0
    assert md.parse_gold({"xau": {"price": 4100, "currency": "USD"}}) == 4100
    value, _ = md.parse_egx(EGX)
    assert value == 41234.5
    with pytest.raises(ValueError):
        md.parse_fx({"result": "error"})
    with pytest.raises(ValueError):
        md.parse_gold({})


def test_gold_is_converted_to_pounds_per_gram():
    k21, k24 = md.gold_per_gram(4200.0, 52.4)
    assert k24 == pytest.approx(4200 * 52.4 / 31.1034768)
    assert k21 == pytest.approx(k24 * 21 / 24)


def test_sync_saves_live_values(db):
    with _client() as c:
        results = md.sync(db, c)
    assert results == {"usd_egp": "ok", "gold": "ok", "egx30": "ok"}
    p = {i["key"]: i for i in md.payload(db)["indicators"]}
    assert p["usd_egp"]["value"] == 52.4 and p["usd_egp"]["source"] == "live" and p["usd_egp"]["note"] == "Yahoo Finance"
    assert p["gold_21k"]["value"] == pytest.approx(4200 * 52.4 / 31.1034768 * 21 / 24, rel=1e-3)
    assert p["egx30"]["value"] == 41234.5


def test_a_failed_feed_keeps_the_last_value(db):
    with _client() as c:
        md.sync(db, c)
    with _client(yfx=yahoo(53.0), fail=("egx",)) as c:
        results = md.sync(db, c)
    assert results["usd_egp"] == "ok" and results["egx30"].startswith("failed")
    p = {i["key"]: i for i in md.payload(db)["indicators"]}
    assert p["usd_egp"]["value"] == 53.0
    assert p["egx30"]["value"] == 41234.5                      # last good value stays


def test_gold_waits_for_a_dollar_price(db):
    with _client(fail=("fx", "yfx")) as c:
        results = md.sync(db, c)
    assert results["usd_egp"].startswith("failed") and results["gold"].startswith("failed")


def test_gold_falls_back_to_the_second_feed(db):
    with _client(fail=("gold",)) as c:
        assert md.sync(db, c)["gold"] == "ok"
    assert db.get(MarketValue, "gold_24k").value == pytest.approx(4150 * 52.4 / 31.1034768)
    with _client(fail=("gold", "ygold")) as c:
        assert md.sync(db, c)["gold"].startswith("failed")
    assert db.get(MarketValue, "gold_24k").value == pytest.approx(4150 * 52.4 / 31.1034768)   # last good value stays


def test_dollar_falls_back_to_the_daily_feed(db):
    with _client(fail=("yfx",)) as c:
        assert md.sync(db, c)["usd_egp"] == "ok"
    row = db.get(MarketValue, "usd_egp")
    assert row.value == 52.4 and row.note == "ExchangeRate-API"
    with _client(yfx=yahoo(0.0191), fx={**FX, "rates": {"EGP": 52.6}}) as c:   # an upside-down quote is refused
        assert md.sync(db, c)["usd_egp"] == "ok"
    assert db.get(MarketValue, "usd_egp").value == 52.6


def test_announced_values_and_their_change(db):
    md.seed_defaults(db)
    md.seed_defaults(db)                                       # running twice adds nothing
    p = {i["key"]: i for i in md.payload(db)["indicators"]}
    assert p["fuel_92"]["value"] == 24.5 and p["fuel_92"]["source"] == "default"
    assert p["fuel_92"]["change_pct"] == pytest.approx((24.5 - 22.25) / 22.25 * 100, abs=0.01)
    assert p["inflation"]["value"] == 14.3 and p["cbe_deposit"]["value"] == 20.0
    assert p["inflation"]["change_pts"] == pytest.approx(1.6) and p["cbe_deposit"]["change_pts"] == pytest.approx(1.0)
    assert p["usd_egp"]["value"] is None                       # live values wait for the first fetch
    md.set_value(db, "inflation", 15.1, date(2026, 12, 31), "CAPMAS, December 2026", None)
    p = {i["key"]: i for i in md.payload(db)["indicators"]}
    assert p["inflation"]["value"] == 15.1 and p["inflation"]["source"] == "admin"
    assert p["inflation"]["change_pts"] == pytest.approx(0.8) and p["inflation"]["change_pct"] is None   # in points


def test_live_change_is_against_about_a_month_ago(db):
    today = date.today()
    for days, v in ((40, 48.0), (30, 50.0), (10, 51.0)):
        db.add(MarketPoint(key="usd_egp", day=today - timedelta(days=days), value=v))
    db.commit()
    md._save(db, "usd_egp", 52.5, today, "live")
    db.commit()
    p = {i["key"]: i for i in md.payload(db)["indicators"]}
    assert p["usd_egp"]["change_pct"] == pytest.approx(5.0)    # 50 -> 52.5
    assert p["usd_egp"]["change_since"] == (today - timedelta(days=30)).isoformat()


def test_demo_shows_the_announced_values():
    p = {i["key"]: i for i in md.demo_payload()["indicators"]}
    assert p["fuel_95"]["value"] == 26.5 and p["usd_egp"]["value"] is None


# ---------------------------------------------------------------- announced values checked by the AI

CBE = "https://www.cbe.org.eg/en/news/2026/12/mpc"
FUEL = "https://www.youm7.com/story/2026/12/10/fuel"


def found(**over):
    base = {"fuel_92": {"value": 24.5, "as_of": "2026-12-10", "source": FUEL},
            "fuel_95": {"value": 26.5, "as_of": "2026-12-10", "source": FUEL},
            "fuel_80": {"value": 22.75, "as_of": "2026-12-10", "source": FUEL},
            "diesel": {"value": 22.5, "as_of": "2026-12-10", "source": FUEL},
            "inflation": {"value": 14.9, "as_of": "2026-11-30", "source": "https://www.capmas.gov.eg/Pages/cpi.aspx"},
            "cbe_deposit": {"value": 19.0, "as_of": "2026-12-25", "source": CBE},
            "cbe_lending": {"value": 20.0, "as_of": "2026-12-25", "source": CBE}}
    base.update(over)
    return base


def test_ai_check_takes_new_values_with_a_source(db):
    md.seed_defaults(db)
    r = md.apply_check(db, found(), today=date(2026, 12, 26))
    assert r["inflation"] == "updated" and r["cbe_deposit"] == "updated" and r["cbe_lending"] == "updated"
    assert r["fuel_92"] == "same"                                  # already the stored price for that date
    row = db.get(MarketValue, "cbe_deposit")
    assert row.value == 19.0 and row.source == "auto" and row.note == CBE
    p = {i["key"]: i for i in md.payload(db)["indicators"]}
    assert p["cbe_deposit"]["change_pts"] == pytest.approx(-1.0)   # 20 -> 19


def test_ai_check_refuses_doubtful_values(db):
    md.seed_defaults(db)
    today = date(2026, 12, 26)
    r = md.apply_check(db, found(
        fuel_92={"value": 2450, "as_of": "2026-12-10", "source": FUEL},                     # piastres, not pounds
        fuel_95={"value": 26.5, "as_of": "2027-03-01", "source": FUEL},                     # in the future
        fuel_80={"value": 23.5, "as_of": "2026-12-12", "source": "https://randomblog.example/fuel"},
        diesel={"value": 45.0, "as_of": "2026-12-12", "source": FUEL},                      # doubled overnight
        inflation={"value": 13.0, "as_of": "2026-10-31", "source": "https://www.capmas.gov.eg/x"},  # older
        cbe_deposit=None, cbe_lending={"value": None}), today=today)
    assert r["fuel_92"].startswith("rejected") and r["fuel_95"].startswith("rejected")
    assert r["fuel_80"].startswith("rejected") and r["diesel"].startswith("rejected")
    assert r["inflation"].startswith("kept") and r["cbe_deposit"] == "not found" and r["cbe_lending"] == "not found"
    assert db.get(MarketValue, "fuel_92").value == 24.5 and db.get(MarketValue, "inflation").value == 14.3


def test_an_admin_correction_is_not_overwritten(db):
    md.seed_defaults(db)
    md.set_value(db, "inflation", 15.0, date(2026, 11, 30), "CAPMAS", None)
    r = md.apply_check(db, found(), today=date(2026, 12, 26))
    assert r["inflation"].startswith("kept") and db.get(MarketValue, "inflation").value == 15.0


def test_check_is_off_without_a_key(db, monkeypatch):
    monkeypatch.setattr(md, "settings", dataclasses.replace(md.settings, anthropic_api_key=""))
    assert md.check_announced(db) == {"all": "off (no ANTHROPIC_API_KEY)"}
    assert md.payload(db)["auto_check"] is False


def test_check_asks_claude_with_web_search(db, monkeypatch):
    import json
    monkeypatch.setattr(md, "settings", dataclasses.replace(md.settings, anthropic_api_key="test-key"))
    md.seed_defaults(db)
    sent = []
    answer = json.dumps(found(inflation={"value": 14.9, "as_of": (date.today() - timedelta(days=5)).isoformat(),
                                         "source": "https://www.capmas.gov.eg/Pages/cpi.aspx"}))

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        sent.append(body)
        assert request.headers["x-api-key"] == "test-key"
        assert body["tools"][0]["type"] == "web_search_20250305"
        if len(sent) == 1:                                       # a long search pauses once
            return httpx.Response(200, json={"stop_reason": "pause_turn", "content": [{"type": "text", "text": "Searching"}]})
        return httpx.Response(200, json={"stop_reason": "end_turn",
                                         "content": [{"type": "text", "text": f"Here are the figures: {answer}"}]})

    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        r = md.check_announced(db, c)
    assert len(sent) == 2 and sent[1]["messages"][-1]["role"] == "assistant"
    assert r["inflation"] == "updated" and db.get(MarketValue, "inflation").source == "auto"
    assert md.payload(db)["check_results"]["inflation"] == "updated"


def test_a_failed_check_changes_nothing(db, monkeypatch):
    monkeypatch.setattr(md, "settings", dataclasses.replace(md.settings, anthropic_api_key="test-key"))
    md.seed_defaults(db)
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(529, json={}))) as c:
        r = md.check_announced(db, c)
    assert r["all"].startswith("failed") and db.get(MarketValue, "inflation").value == 14.3
