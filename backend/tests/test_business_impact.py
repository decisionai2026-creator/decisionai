"""Business profiles and 'what this means for your shop' (services/business_impact.py)."""
import re
from datetime import date, timedelta
from pathlib import Path

from app.services import business_impact as bi

TODAY = date.today().isoformat()
OLD = (date.today() - timedelta(days=200)).isoformat()


def market(usd=None, gold=None, fuel=None, infl=None, cbe=None, fuel_day=TODAY, infl_day=TODAY, cbe_day=TODAY):
    def ind(key, pct=None, pts=None, day=TODAY):
        return {"key": key, "as_of": day, "change_pct": pct, "change_pts": pts}
    return {"indicators": [ind("usd_egp", usd), ind("gold_21k", gold), ind("fuel_92", fuel, day=fuel_day),
                           ind("diesel", fuel, day=fuel_day), ind("inflation", pts=infl, day=infl_day),
                           ind("cbe_deposit", pts=cbe, day=cbe_day)]}


KPIS = {"purchase_plan_egp": 1_000_000, "stock_value_egp": 2_000_000}


def kinds(res):
    return [i["kind"] for i in res["items"]]


def test_every_type_in_the_sign_up_form_has_a_profile():
    src = Path(__file__).resolve().parents[2] / "frontend" / "src" / "lib" / "businessTypes.ts"
    names = re.findall(r"\{ en: '([^']+)', ar:", src.read_text(encoding="utf-8"))
    groups = [n for n in names if n in bi.GROUPS]
    types = [n for n in names if n not in bi.GROUPS]
    assert len(set(groups)) == 13 and len(types) >= 55
    for t in types:
        assert t in bi.GROUP_OF, t
        p = bi.profile_for(t)
        assert 0 <= p["usd"] <= 1 and 0 <= p["fuel"] <= 1 and 0 <= p["wait"] <= 1 and 0 <= p["credit"] <= 1
    assert bi.profile_for("Something new")["group"] == "Other"


def test_profiles_follow_the_research():
    assert bi.profile_for("Pharmacy")["capped"] and bi.profile_for("Bakery")["capped"]
    assert bi.profile_for("Gold and jewellery")["gold"] > 0.8 and bi.profile_for("Gold and jewellery")["usd"] == 0
    assert bi.profile_for("General electronics")["usd"] > bi.profile_for("Grocery")["usd"] > bi.profile_for("Fruit and vegetables")["usd"]
    assert bi.profile_for("Home appliances")["credit"] > bi.profile_for("Clothing")["credit"]


def test_a_dollar_rise_costs_an_electronics_shop_more_than_a_grocery():
    m = market(usd=5.0)
    e = bi.impact("General electronics", m, KPIS)
    g = bi.impact("Grocery", m, KPIS)
    ce, cg = e["items"][0], g["items"][0]
    assert ce["kind"] == "cost" and ce["egp"] == round(1_000_000 * 0.85 * 5 / 100)   # EGP 42,500 on the purchase plan
    assert cg["egp"] == round(1_000_000 * 0.35 * 5 / 100)
    assert "stock" in kinds(e)                                                       # sell old stock at the new price
    assert "EGP 42,500" in ce["en"] and "ج.م" in ce["ar"]


def test_a_price_capped_shop_gets_a_margin_warning_not_a_price_rise():
    r = bi.impact("Pharmacy", market(usd=5.0), KPIS)
    assert kinds(r) == ["cost", "margin"]
    assert "Drug Authority" in r["items"][1]["en"]
    assert "official price review" in r["items"][0]["en"]                            # 6-month lag


def test_gold_moves_the_jewellers_stock():
    r = bi.impact("Gold and jewellery", market(usd=5.0, gold=4.0), KPIS)
    assert kinds(r) == ["gold"]
    assert r["items"][0]["egp"] == round(2_000_000 * 0.9 * 4 / 100)


def test_inflation_hits_postponable_shops_harder_and_helps_gold():
    m = market(infl=1.6)
    assert bi.impact("Clothing", m)["items"][0]["tone"] == "bad"
    assert bi.impact("Grocery", m)["items"][0]["tone"] == "warning"
    assert bi.impact("Gold and jewellery", m)["items"][0]["tone"] == "info"
    assert bi.impact("Grocery", market(infl=-1.2))["items"][0]["tone"] == "good"
    assert bi.impact("Grocery", market(infl=1.6, infl_day=OLD))["items"] == []      # an old announcement is not news


def test_interest_matters_for_instalments_and_credit_only():
    m = market(cbe=1.0)
    assert kinds(bi.impact("Home appliances", m)) == ["interest"]
    assert "Credit book" in bi.impact("Wholesale", m)["items"][0]["en"]
    assert "Instalments" in bi.impact("Furniture", m)["items"][0]["en"]
    assert bi.impact("Grocery", m)["items"] == []


def test_fuel_counts_only_after_a_recent_hike():
    assert kinds(bi.impact("Building materials", market(fuel=10.0), KPIS))[0] == "cost"
    assert bi.impact("Building materials", market(fuel=10.0, fuel_day=OLD), KPIS)["items"] == []


def test_small_changes_say_nothing():
    assert bi.impact("Clothing", market(usd=0.2, infl=0.4), KPIS)["items"] == []


def test_trade_rules():
    assert bi.rules_for("Home and kitchen")["dead_days"] == 90          # the validated defaults stay for the sample shop
    assert bi.rules_for("Bakery")["dead_days"] < bi.rules_for("Grocery")["dead_days"] < bi.rules_for("Clothing")["dead_days"]
    assert bi.rules_for("Gold and jewellery")["dead_days"] == 365
    assert "Eid al-Fitr" in bi.rules_for("Clothing")["seasons"] and "Back to school" in bi.rules_for("Books and stationery")["seasons"]
    from app.ml.calendar_eg import EVENTS
    for t in list(bi.TYPE_RULES) + [ts[0] for ts in bi.GROUPS.values()]:
        assert set(bi.rules_for(t)["seasons"]) <= set(EVENTS), t
