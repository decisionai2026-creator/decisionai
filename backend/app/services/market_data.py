"""Economic indicators that change what a shop pays and sells: the dollar, gold, the EGX 30, fuel, inflation and
interest rates.

* Live (fetched every MARKET_SYNC_MINUTES, default 15, and on demand from the Admin screen): the dollar in pounds
  (Yahoo Finance quote, with ExchangeRate-API as a backup), the world gold price converted to pounds per gram
  (21 and 24 carat), and the EGX 30 index.
* Announced (no data feed exists): fuel prices (fuel pricing committee), urban inflation (CAPMAS, monthly) and the
  Central Bank's interest rates. Every MARKET_CHECK_HOURS the AI reads the latest official announcements with web
  search; a value is taken only with its source link, inside sensible limits and newer than the one stored.
  An admin can also enter or correct them on the Admin screen.

Every value is stored with its date and source, plus one point per day so screens can show the change.
A failed fetch never stops the app: the last good value stays and is marked with its date.
"""
from __future__ import annotations

import logging
import threading
import time
from datetime import date, datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db as dbmod
from ..config import settings
from ..models import MarketPoint, MarketValue

log = logging.getLogger(__name__)

TROY_OUNCE_GRAMS = 31.1034768

# key, label, unit, live?, decimals
INDICATORS: list[dict] = [
    {"key": "usd_egp", "label": "US dollar", "unit": "EGP", "live": True, "decimals": 2},
    {"key": "gold_21k", "label": "Gold 21 carat", "unit": "EGP per gram", "live": True, "decimals": 0},
    {"key": "gold_24k", "label": "Gold 24 carat", "unit": "EGP per gram", "live": True, "decimals": 0},
    {"key": "egx30", "label": "EGX 30", "unit": "points", "live": True, "decimals": 0},
    {"key": "fuel_92", "label": "Petrol 92", "unit": "EGP per litre", "live": False, "decimals": 2},
    {"key": "fuel_95", "label": "Petrol 95", "unit": "EGP per litre", "live": False, "decimals": 2},
    {"key": "fuel_80", "label": "Petrol 80", "unit": "EGP per litre", "live": False, "decimals": 2},
    {"key": "diesel", "label": "Diesel", "unit": "EGP per litre", "live": False, "decimals": 2},
    {"key": "inflation", "label": "Inflation (urban, yearly)", "unit": "%", "live": False, "decimals": 1},
    {"key": "cbe_deposit", "label": "Central Bank deposit rate", "unit": "%", "live": False, "decimals": 2},
    {"key": "cbe_lending", "label": "Central Bank lending rate", "unit": "%", "live": False, "decimals": 2},
]
BY_KEY = {i["key"]: i for i in INDICATORS}

# Announced values, so the screen is right before an admin enters anything.
# (key, value, effective date, source, the value before it and its date)
DEFAULTS = [
    ("fuel_92", 24.50, date(2026, 12, 10), "Fuel pricing committee, from 10 Dec 2026", 22.25, date(2026, 12, 9)),
    ("fuel_95", 26.50, date(2026, 12, 10), "Fuel pricing committee, from 10 Dec 2026", 24.00, date(2026, 12, 9)),
    ("fuel_80", 22.75, date(2026, 12, 10), "Fuel pricing committee, from 10 Dec 2026", 20.75, date(2026, 12, 9)),
    ("diesel", 22.50, date(2026, 12, 10), "Fuel pricing committee, from 10 Dec 2026", 20.50, date(2026, 12, 9)),
    ("inflation", 14.3, date(2026, 11, 30), "CAPMAS, November 2026", 12.7, date(2026, 10, 31)),
    ("cbe_deposit", 20.00, date(2026, 11, 1), "Central Bank of Egypt, from 1 Nov 2026", 19.00, date(2026, 10, 31)),
    ("cbe_lending", 21.00, date(2026, 11, 1), "Central Bank of Egypt, from 1 Nov 2026", 20.00, date(2026, 10, 31)),
]

LAST_SYNC: dict = {"at": None, "results": {}}
HEADERS = {"User-Agent": "Mozilla/5.0 (Decisionai market data)", "Accept": "application/json"}


# ---------------------------------------------------------------- reading the feeds

def parse_fx(data: dict) -> tuple[float, date]:
    """Pounds per US dollar and its day, from a Yahoo Finance quote (EGP=X) or ExchangeRate-API."""
    if "chart" in data:
        return parse_egx(data)
    if data.get("result") != "success":
        raise ValueError(f"exchange rate feed answered {data.get('result')!r}")
    rate = float(data["rates"]["EGP"])
    ts = data.get("time_last_update_unix")
    day = datetime.fromtimestamp(ts, tz=timezone.utc).date() if ts else date.today()
    return rate, day


def parse_gold(data: dict) -> float:
    """World gold price in US dollars per troy ounce (xaus spot, or a Yahoo Finance gold quote)."""
    if "chart" in data:
        return parse_egx(data)[0]
    for k in ("spot_usd_oz", "price", "price_usd"):
        if data.get(k):
            return float(data[k])
    if isinstance(data.get("xau"), dict) and data["xau"].get("price") and data["xau"].get("currency", "USD") == "USD":
        return float(data["xau"]["price"])
    raise ValueError("gold feed had no US dollar price")


def gold_per_gram(usd_per_ounce: float, usd_egp: float) -> tuple[float, float]:
    """(21 carat, 24 carat) in pounds per gram, from the world price. Shop prices add workmanship (مصنعية)."""
    k24 = usd_per_ounce * usd_egp / TROY_OUNCE_GRAMS
    return k24 * 21 / 24, k24


def parse_egx(data: dict) -> tuple[float, date]:
    """EGX 30 last value and its trading day from a Yahoo Finance chart answer."""
    meta = data["chart"]["result"][0]["meta"]
    value = float(meta["regularMarketPrice"])
    ts = meta.get("regularMarketTime")
    day = datetime.fromtimestamp(ts, tz=timezone.utc).date() if ts else date.today()
    return value, day


def yahoo_series(data: dict) -> list[tuple[date, float]]:
    """Daily closes from a Yahoo Finance chart answer, oldest first."""
    res = data["chart"]["result"][0]
    closes = res["indicators"]["quote"][0]["close"]
    out: dict[date, float] = {}
    for ts, c in zip(res.get("timestamp") or [], closes):
        if c:
            out[datetime.fromtimestamp(ts, tz=timezone.utc).date()] = float(c)
    return sorted(out.items())


# ---------------------------------------------------------------- storing

def _save(db: Session, key: str, value: float, day: date, source: str, note: str = "", user_id: int | None = None) -> None:
    row = db.get(MarketValue, key)
    if row is None:
        db.add(MarketValue(key=key, value=value, as_of=day, source=source, note=note[:300], updated_by=user_id))
    else:
        row.value, row.as_of, row.source, row.note, row.updated_by = value, day, source, note[:300], user_id
    point = db.scalar(select(MarketPoint).where(MarketPoint.key == key, MarketPoint.day == day))
    if point is None:
        db.add(MarketPoint(key=key, day=day, value=value))
    else:
        point.value = value


def _has_month(db: Session, key: str) -> bool:
    old = date.today() - timedelta(days=25)
    return db.scalar(select(MarketPoint.id).where(MarketPoint.key == key, MarketPoint.day <= old).limit(1)) is not None


def backfill(db: Session, client: httpx.Client) -> None:
    """A new installation has no history, so 'change in a month' would stay empty for weeks. Fill the last three months
    of daily closes for the dollar, gold and EGX 30 from the same Yahoo Finance charts (only when missing)."""
    def series(url: str) -> dict[date, float]:
        if "finance.yahoo.com" not in url:
            return {}
        return dict(yahoo_series(client.get(url.replace("range=5d", "range=3mo")).json()))

    def add(key: str, points: dict[date, float]) -> None:
        have = set(db.scalars(select(MarketPoint.day).where(MarketPoint.key == key)).all())
        for d, v in points.items():
            if d not in have and d < date.today():
                db.add(MarketPoint(key=key, day=d, value=v))

    usd = {}
    if not _has_month(db, "usd_egp"):
        usd = {d: v for d, v in series(settings.market_fx_url).items() if 5 < v < 1000}
        add("usd_egp", usd)
    if not _has_month(db, "gold_21k"):
        usd = usd or {d: v for d, v in series(settings.market_fx_url).items() if 5 < v < 1000}
        oz = series(settings.market_gold_backup_url)
        k21, k24 = {}, {}
        for d, o in oz.items():
            if d in usd and 500 < o < 50_000:
                k21[d], k24[d] = gold_per_gram(o, usd[d])
        add("gold_21k", k21)
        add("gold_24k", k24)
    if not _has_month(db, "egx30"):
        add("egx30", series(settings.market_egx_url))
    db.commit()


def seed_defaults(db: Session) -> None:
    """Announced fuel prices, inflation and interest rates, the first time the app starts."""
    for key, value, day, note, before, before_day in DEFAULTS:
        if db.get(MarketValue, key) is None:
            db.add(MarketPoint(key=key, day=before_day, value=before))
            _save(db, key, value, day, "default", note)
    db.commit()


def sync(db: Session, client: httpx.Client | None = None) -> dict:
    """Fetch the live indicators. Each feed is tried on its own; a failure keeps the last good value."""
    own = client is None
    client = client or httpx.Client(timeout=20, follow_redirects=True, headers=HEADERS)
    results: dict[str, str] = {}
    try:
        usd = None
        errors = []
        for url, name in ((settings.market_fx_url, "Yahoo Finance"), (settings.market_fx_backup_url, "ExchangeRate-API")):
            if not url:
                continue
            try:
                usd, day = parse_fx(client.get(url).json())
                if not 5 < usd < 1000:
                    raise ValueError(f"unlikely dollar price {usd}")
                _save(db, "usd_egp", usd, day, "live", name)
                results["usd_egp"] = "ok"
                break
            except Exception as e:  # noqa: BLE001 - a feed may be down; the app keeps working
                errors.append(f"{name}: {e}")
        if usd is None:
            results["usd_egp"] = f"failed: {'; '.join(errors)}"[:200]
            row = db.get(MarketValue, "usd_egp")
            usd = row.value if row else None
        try:
            if usd is None:
                raise ValueError("no dollar price yet to convert gold to pounds")
            ounce, errors = None, []
            for url, name in ((settings.market_gold_url, "spot"), (settings.market_gold_backup_url, "Yahoo Finance")):
                if not url:
                    continue
                try:
                    ounce = parse_gold(client.get(url).json())
                    if not 500 < ounce < 50_000:
                        raise ValueError(f"unlikely gold price {ounce}")
                    break
                except Exception as e:  # noqa: BLE001 - try the backup
                    ounce = None
                    errors.append(f"{name}: {e}")
            if ounce is None:
                raise ValueError("; ".join(errors))
            k21, k24 = gold_per_gram(ounce, usd)
            today = date.today()
            _save(db, "gold_21k", k21, today, "live", "World price converted to pounds; shop prices add workmanship")
            _save(db, "gold_24k", k24, today, "live", "World price converted to pounds; shop prices add workmanship")
            results["gold"] = "ok"
        except Exception as e:  # noqa: BLE001
            results["gold"] = f"failed: {e}"[:200]
        try:
            backfill(db, client)
        except Exception:  # noqa: BLE001 - history only feeds the monthly change
            log.warning("market history backfill failed", exc_info=True)
        try:
            value, day = parse_egx(client.get(settings.market_egx_url).json())
            _save(db, "egx30", value, day, "live", "Egyptian Exchange, delayed quote")
            results["egx30"] = "ok"
        except Exception as e:  # noqa: BLE001
            results["egx30"] = f"failed: {e}"[:200]
        db.commit()
    finally:
        if own:
            client.close()
    LAST_SYNC.update(at=datetime.now(timezone.utc).isoformat(timespec="seconds"), results=results)
    bad = [k for k, v in results.items() if v != "ok"]
    if bad:
        log.warning("market data: %s", {k: results[k] for k in bad})
    return results


def set_value(db: Session, key: str, value: float, day: date, note: str, user_id: int | None) -> None:
    """An admin enters an announced value (new fuel prices, this month's inflation, a rate decision)."""
    _save(db, key, value, day, "admin", note or "Entered by admin", user_id)
    db.commit()


# ---------------------------------------------------------------- announced values, read by the AI

CHECK_KEYS = ["fuel_92", "fuel_95", "fuel_80", "diesel", "inflation", "cbe_deposit", "cbe_lending"]
LIMITS = {"fuel_92": (5, 200), "fuel_95": (5, 200), "fuel_80": (5, 200), "diesel": (5, 200),
          "inflation": (-10, 100), "cbe_deposit": (0, 60), "cbe_lending": (0, 60)}
MAX_JUMP = {"inflation": 10.0, "cbe_deposit": 6.0, "cbe_lending": 6.0}      # in points; fuel: 60 % of the price
TRUSTED = ["cbe.org.eg", "capmas.gov.eg", "petroleum.gov.eg", "sis.gov.eg", "cabinet.gov.eg", "ahram.org.eg",
           "egypttoday.com", "dailynewsegypt.com", "zawya.com", "enterpriseam.com", "enterprise.press", "reuters.com",
           "bloomberg.com", "youm7.com", "masrawy.com", "almasryalyoum.com", "egyptindependent.com", "asharqbusiness.com"]
LAST_CHECK: dict = {"at": None, "results": {}}

CHECK_SYSTEM = ("You check official economic figures for Egypt for a business app. Search the web, read the newest "
                "official announcements (or major news reports of them) and answer with JSON only, no other text.")


def check_prompt(today: date) -> str:
    return (f"Today is {today.isoformat()}. Find the values in force today in Egypt:\n"
            "- fuel_92, fuel_95, fuel_80, diesel: retail price in EGP per litre set by the fuel pricing committee\n"
            "- inflation: the latest annual URBAN headline inflation in percent (CAPMAS / Central Bank of Egypt)\n"
            "- cbe_deposit, cbe_lending: the Central Bank of Egypt overnight deposit and lending rates in percent\n"
            "For each give the value, as_of (the date it took effect; for inflation, the last day of the month it "
            "measures) and source (the URL of the page you read). Use null for anything you cannot confirm. Answer as "
            '{"fuel_92": {"value": 0, "as_of": "YYYY-MM-DD", "source": "https://..."}, ...} with all seven keys.')


def ask_ai(client: httpx.Client | None = None) -> dict:
    """One Messages API call with web search; returns the JSON the model gave."""
    import json
    import re
    body = {"model": settings.anthropic_model, "max_tokens": 3000, "system": CHECK_SYSTEM,
            "tools": [{"type": "web_search_20250305", "name": "web_search", "max_uses": 8, "allowed_domains": TRUSTED}],
            "messages": [{"role": "user", "content": check_prompt(date.today())}]}
    own = client is None
    client = client or httpx.Client(timeout=180)
    try:
        text = ""
        for _ in range(3):                      # a long search can pause; send it back to continue
            r = client.post("https://api.anthropic.com/v1/messages", json=body,
                            headers={"x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01",
                                     "content-type": "application/json"})
            r.raise_for_status()
            out = r.json()
            text += "".join(b.get("text", "") for b in out.get("content", []) if b.get("type") == "text")
            if out.get("stop_reason") != "pause_turn":
                break
            body["messages"] = body["messages"] + [{"role": "assistant", "content": out["content"]}]
    finally:
        if own:
            client.close()
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("the AI did not answer with figures")
    return json.loads(m.group(0))


def _trusted(url: str) -> bool:
    from urllib.parse import urlparse
    host = (urlparse(url).hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in TRUSTED)


def apply_check(db: Session, found: dict, today: date | None = None) -> dict:
    """Take each value only if it has a trusted source, sits inside sensible limits, is not a huge jump and is
    newer than the stored one (an admin's correction for the same or a later date always wins)."""
    today = today or date.today()
    results: dict[str, str] = {}
    for key in CHECK_KEYS:
        item = found.get(key)
        try:
            if not isinstance(item, dict) or item.get("value") is None:
                results[key] = "not found"
                continue
            value, source = float(item["value"]), str(item.get("source") or "")
            as_of = date.fromisoformat(str(item.get("as_of"))[:10])
            lo, hi = LIMITS[key]
            if not lo <= value <= hi:
                raise ValueError(f"{value} is outside {lo}-{hi}")
            if as_of > today + timedelta(days=1) or as_of < today - timedelta(days=400):
                raise ValueError(f"date {as_of} is not believable")
            if not _trusted(source):
                raise ValueError("no trusted source link")
            row = db.get(MarketValue, key)
            if row is not None:
                if as_of < row.as_of or (as_of == row.as_of and row.source == "admin"):
                    results[key] = "kept (stored value is as new)"
                    continue
                if as_of == row.as_of and abs(value - row.value) < 1e-9:
                    results[key] = "same"
                    continue
                jump = abs(value - row.value) if key in MAX_JUMP else abs(value - row.value) / row.value * 100
                if jump > MAX_JUMP.get(key, 60.0):
                    raise ValueError(f"jump from {row.value} to {value} is too big; check it by hand")
            _save(db, key, value, as_of, "auto", source)
            results[key] = "updated"
        except Exception as e:  # noqa: BLE001 - one doubtful figure never blocks the others
            results[key] = f"rejected: {e}"[:200]
    db.commit()
    return results


def check_announced(db: Session, client: httpx.Client | None = None) -> dict:
    """Read the latest fuel prices, inflation and Central Bank rates. Never raises."""
    if not settings.anthropic_api_key:
        results = {"all": "off (no ANTHROPIC_API_KEY)"}
    else:
        try:
            results = apply_check(db, ask_ai(client))
        except Exception as e:  # noqa: BLE001
            db.rollback()
            results = {"all": f"failed: {e}"[:200]}
    LAST_CHECK.update(at=datetime.now(timezone.utc).isoformat(timespec="seconds"), results=results)
    log.info("market announcements: %s", results)
    return results


# ---------------------------------------------------------------- reading for the screens

def _change(points: list[MarketPoint], live: bool, in_points: bool = False) -> tuple[float | None, str | None]:
    """Change against about a month ago for live values, against the previous value for announced ones.
    In percent, or in percentage points for values that are already percentages (inflation, interest rates)."""
    if len(points) < 2:
        return None, None
    last = points[-1]
    if live:
        target = last.day - timedelta(days=30)
        base = next((p for p in points if p.day >= target and p.day < last.day), None)
    else:
        base = next((p for p in reversed(points[:-1]) if p.value != last.value), None)
    if base is None or not base.value:
        return None, None
    if in_points:
        return round(last.value - base.value, 2), base.day.isoformat()
    return round((last.value - base.value) / base.value * 100, 2), base.day.isoformat()


def payload(db: Session) -> dict:
    rows = {r.key: r for r in db.scalars(select(MarketValue)).all()}
    since = date.today() - timedelta(days=400)
    hist: dict[str, list[MarketPoint]] = {}
    for p in db.scalars(select(MarketPoint).where(MarketPoint.day >= since).order_by(MarketPoint.key, MarketPoint.day)).all():
        hist.setdefault(p.key, []).append(p)
    out = []
    for ind in INDICATORS:
        r = rows.get(ind["key"])
        pts = hist.get(ind["key"], [])
        in_points = ind["unit"] == "%"
        change, change_since = _change(pts, ind["live"], in_points)
        out.append({**ind, "value": None if r is None else round(r.value, 4), "as_of": None if r is None else r.as_of.isoformat(),
                    "source": None if r is None else r.source, "note": "" if r is None else r.note,
                    "change_pct": None if in_points else change, "change_pts": change if in_points else None,
                    "change_since": change_since,
                    "stale": bool(ind["live"] and r is not None and (date.today() - r.as_of).days > 4),
                    "history": [{"day": p.day.isoformat(), "value": round(p.value, 4)} for p in pts[-60:]]})
    return {"indicators": out, "live": settings.market_sync_minutes > 0, "every_minutes": settings.market_sync_minutes,
            "last_sync": LAST_SYNC["at"], "results": LAST_SYNC["results"],
            "auto_check": bool(settings.anthropic_api_key and settings.market_check_hours > 0),
            "check_every_hours": settings.market_check_hours, "last_check": LAST_CHECK["at"], "check_results": LAST_CHECK["results"],
            "attribution": {"label": "Rates by ExchangeRate-API", "url": "https://www.exchangerate-api.com"}}


def demo_payload() -> dict:
    """What the demo website shows (no server): the announced values only."""
    ind = []
    for i in INDICATORS:
        d = next((x for x in DEFAULTS if x[0] == i["key"]), None)
        pts = i["unit"] == "%"
        change = None if d is None else round(d[1] - d[4], 2) if pts else round((d[1] - d[4]) / d[4] * 100, 2)
        ind.append({**i, "value": None if d is None else d[1], "as_of": None if d is None else d[2].isoformat(),
                    "source": None if d is None else "default", "note": "" if d is None else d[3],
                    "change_pct": None if pts else change, "change_pts": change if pts else None,
                    "change_since": None if d is None else d[5].isoformat(), "stale": False, "history": []})
    return {"indicators": ind, "live": False, "every_minutes": 0, "last_sync": None, "results": {},
            "auto_check": False, "check_every_hours": 0, "last_check": None, "check_results": {},
            "attribution": {"label": "Rates by ExchangeRate-API", "url": "https://www.exchangerate-api.com"}}


# ---------------------------------------------------------------- background refresh

def _loop() -> None:
    last_check = 0.0
    while True:
        try:
            with dbmod.SessionLocal() as db:
                if settings.market_sync_minutes > 0:
                    sync(db)
                if (settings.anthropic_api_key and settings.market_check_hours > 0
                        and time.time() - last_check >= settings.market_check_hours * 3600):
                    last_check = time.time()
                    check_announced(db)
        except Exception:  # noqa: BLE001
            log.exception("market data loop")
        time.sleep(max(5, settings.market_sync_minutes or 60) * 60)


def start_background_sync() -> None:
    """Seed announced values now, then fetch live values in a background thread (startup never waits)."""
    with dbmod.SessionLocal() as db:
        seed_defaults(db)
    if settings.market_sync_minutes > 0 or (settings.anthropic_api_key and settings.market_check_hours > 0):
        threading.Thread(target=_loop, name="market-sync", daemon=True).start()
