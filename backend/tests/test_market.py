"""Market data: reading the dollar, gold and EGX 30 feeds, announced values, and the change shown on screen."""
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


def _client(fx=FX, gold=GOLD, egx=EGX, fail=()):
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        name = "fx" if "er-api" in host else "gold" if "xaus" in host else "egx"
        if name in fail:
            return httpx.Response(503, json={"error": "down"})
        return httpx.Response(200, json={"fx": fx, "gold": gold, "egx": egx}[name])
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
    assert p["usd_egp"]["value"] == 52.4 and p["usd_egp"]["source"] == "live"
    assert p["gold_21k"]["value"] == pytest.approx(4200 * 52.4 / 31.1034768 * 21 / 24, rel=1e-3)
    assert p["egx30"]["value"] == 41234.5


def test_a_failed_feed_keeps_the_last_value(db):
    with _client() as c:
        md.sync(db, c)
    with _client(fx={**FX, "rates": {"EGP": 53.0}}, fail=("egx",)) as c:
        results = md.sync(db, c)
    assert results["usd_egp"] == "ok" and results["egx30"].startswith("failed")
    p = {i["key"]: i for i in md.payload(db)["indicators"]}
    assert p["usd_egp"]["value"] == 53.0
    assert p["egx30"]["value"] == 41234.5                      # last good value stays


def test_gold_waits_for_a_dollar_price(db):
    with _client(fail=("fx",)) as c:
        results = md.sync(db, c)
    assert results["usd_egp"].startswith("failed") and results["gold"].startswith("failed")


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
