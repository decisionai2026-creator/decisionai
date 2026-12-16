"""What the market changes mean for one shop, by its business type.

Each business type has a sensitivity profile (research: "How Egyptian businesses react to the economy"):
  usd    share of restock cost that moves with the dollar (0-1)
  fuel   share of cost that moves with fuel (transport, ovens, delivery)
  gold   share of the selling price that moves with the gold price (jewellery)
  capped the state sets the selling price (bread, medicines): cost rises cut margin instead of prices
  wait   how easily customers postpone buying (0 essential - 1 easily postponed)
  credit how much sales or working capital depend on instalments or credit (CBE rate moves)
  lag    weeks until a cost change reaches the shop's shelf
The numbers are starting estimates from that research, not measurements; they are labelled as such on screen.
"""
from __future__ import annotations

from datetime import date, timedelta

# Business field -> its specialisations (the same names as frontend/src/lib/businessTypes.ts).
GROUPS: dict[str, list[str]] = {
    "Food and grocery": ["Grocery", "Supermarket or mini-market", "Butcher and poultry", "Bakery", "Fruit and vegetables",
                         "Nuts, coffee and spices", "Sweets and pastries", "Dairy and cheese", "Kiosk"],
    "Fashion": ["Clothing", "Shoes and bags", "Underwear and lingerie", "Sportswear", "Veils and abayas", "Fabrics and textiles"],
    "Electronics": ["General electronics", "Mobiles and accessories", "Computers and laptops", "Home appliances", "Electrical supplies"],
    "Home": ["Home and kitchen", "Furniture", "Home decor", "Bedding and carpets", "Lighting"],
    "Health and beauty": ["Pharmacy", "Cosmetics and perfumes", "Optical shop", "Medical supplies"],
    "Gifts and personal items": ["Gold and jewellery", "Watches and accessories", "Gifts", "Toys", "Flowers"],
    "Books, sports and pets": ["Books and stationery", "Sports equipment", "Pet shop", "Tobacco"],
    "Hardware and building": ["Building materials", "Paint", "Tools and hardware", "Sanitary ware"],
    "Cars": ["Car spare parts", "Tyres and oils"],
    "Online selling": ["Online store", "Marketplace seller (Amazon, Noon, Jumia)",
                       "Social media seller (Facebook, Instagram, TikTok, WhatsApp)", "Home-based business"],
    "Wholesale and distribution": ["Wholesale", "Distributor"],
    "Services, food service and making": ["Restaurant or cafe", "Beauty salon", "Repair shop", "Small factory", "Handicrafts",
                                          "Farm and agriculture"],
    "Other": ["Other"],
}
GROUP_OF = {t: g for g, types in GROUPS.items() for t in types}
# Older names still stored by earlier versions of the sign-up form.
GROUP_OF.update({"Electronics and mobiles": "Electronics", "Fashion and clothing": "Fashion", "Pharmacy and beauty": "Health and beauty"})


def _p(usd, fuel, wait, credit, lag, gold=0.0, capped=False, tip="general"):
    return {"usd": usd, "fuel": fuel, "gold": gold, "capped": capped, "wait": wait, "credit": credit, "lag_weeks": lag, "tip": tip}


GROUP_PROFILE = {
    "Food and grocery": _p(0.35, 0.10, 0.2, 0.1, 4, tip="food"),
    "Fashion": _p(0.50, 0.05, 0.7, 0.1, 8, tip="fashion"),
    "Electronics": _p(0.85, 0.03, 0.7, 0.6, 2, tip="instalments"),
    "Home": _p(0.50, 0.05, 0.7, 0.4, 6, tip="home"),
    "Health and beauty": _p(0.75, 0.03, 0.6, 0.2, 3, tip="beauty"),
    "Gifts and personal items": _p(0.75, 0.05, 0.8, 0.2, 6, tip="gifts"),
    "Books, sports and pets": _p(0.60, 0.05, 0.5, 0.1, 5, tip="general"),
    "Hardware and building": _p(0.45, 0.25, 0.8, 0.6, 1, tip="building"),
    "Cars": _p(0.85, 0.03, 0.3, 0.2, 3, tip="cars"),
    "Online selling": _p(0.50, 0.15, 0.6, 0.2, 3, tip="online"),
    "Wholesale and distribution": _p(0.40, 0.10, 0.3, 0.7, 2, tip="wholesale"),
    "Services, food service and making": _p(0.45, 0.15, 0.6, 0.2, 3, tip="general"),
    "Other": _p(0.50, 0.10, 0.5, 0.2, 4, tip="general"),
}
TYPE_PROFILE = {
    "Butcher and poultry": _p(0.55, 0.10, 0.4, 0.1, 3, tip="food"),
    "Bakery": _p(0.50, 0.15, 0.1, 0.1, 1, capped=True, tip="bakery"),
    "Fruit and vegetables": _p(0.15, 0.20, 0.2, 0.1, 1, tip="food"),
    "Nuts, coffee and spices": _p(0.70, 0.05, 0.5, 0.1, 4, tip="food"),
    "Sweets and pastries": _p(0.40, 0.10, 0.6, 0.1, 3, tip="food"),
    "Fabrics and textiles": _p(0.60, 0.05, 0.6, 0.2, 6, tip="fashion"),
    "Mobiles and accessories": _p(0.80, 0.03, 0.7, 0.5, 2, tip="instalments"),
    "Home appliances": _p(0.70, 0.05, 0.7, 0.7, 3, tip="instalments"),
    "Electrical supplies": _p(0.70, 0.05, 0.5, 0.2, 3, tip="building"),
    "Furniture": _p(0.50, 0.08, 0.8, 0.5, 8, tip="instalments"),
    "Pharmacy": _p(0.85, 0.03, 0.1, 0.1, 26, capped=True, tip="pharmacy"),
    "Optical shop": _p(0.80, 0.03, 0.4, 0.2, 4, tip="beauty"),
    "Medical supplies": _p(0.80, 0.03, 0.4, 0.2, 4, tip="beauty"),
    "Gold and jewellery": _p(0.0, 0.01, 0.8, 0.1, 0, gold=0.90, tip="jewellery"),
    "Flowers": _p(0.10, 0.20, 0.8, 0.1, 1, tip="gifts"),
    "Books and stationery": _p(0.40, 0.05, 0.4, 0.1, 6, tip="general"),
    "Sports equipment": _p(0.70, 0.05, 0.5, 0.1, 4, tip="general"),
    "Pet shop": _p(0.70, 0.05, 0.5, 0.1, 4, tip="general"),
    "Tobacco": _p(0.30, 0.05, 0.1, 0.1, 4, tip="food"),
    "Tools and hardware": _p(0.80, 0.05, 0.6, 0.4, 3, tip="building"),
    "Restaurant or cafe": _p(0.35, 0.15, 0.7, 0.1, 2, tip="restaurant"),
    "Beauty salon": _p(0.55, 0.05, 0.5, 0.1, 4, tip="general"),
    "Repair shop": _p(0.55, 0.05, 0.5, 0.1, 4, tip="general"),
    "Small factory": _p(0.45, 0.20, 0.5, 0.4, 4, tip="wholesale"),
    "Handicrafts": _p(0.45, 0.20, 0.5, 0.4, 4, tip="general"),
    "Farm and agriculture": _p(0.50, 0.20, 0.2, 0.3, 4, tip="food"),
}


def profile_for(business_type: str | None) -> dict:
    t = (business_type or "").strip()
    group = GROUP_OF.get(t, "Other")
    return {"business_type": t or "Other", "group": group, **(TYPE_PROFILE.get(t) or GROUP_PROFILE[group])}


# ------------------------------------------------------------ advice texts (English, Egyptian Arabic)

INFLATION_TIP = {
    "food": ("Stock smaller packs and the cheaper brands customers switch to.",
             "وفّر العبوات الصغيرة والماركات الأرخص اللي الزبون بيتحول لها."),
    "bakery": ("Keep bread moving and earn more on items without a price cap, such as sweets and pastries.",
               "خلي العيش ماشي، واكسب أكتر من الأصناف اللي مالهاش تسعيرة جبرية زي الحلويات والمعجنات."),
    "fashion": ("Order less for next season and plan early discounts on slow lines.",
                "قلل طلبية الموسم الجاي وخطط لخصومات بدري على الأصناف البطيئة."),
    "instalments": ("Offer instalment plans and keep cheaper models in stock.",
                    "قدّم أنظمة تقسيط ووفّر الموديلات الأرخص."),
    "home": ("Push essentials and smaller items; hold back on bulky stock.",
             "ركّز على الأساسيات والقطع الصغيرة وقلل المخزون الكبير الحجم."),
    "pharmacy": ("Medicine sales hold up; cosmetics and supplements slow first.",
                 "مبيعات الأدوية بتفضل ثابتة؛ مستحضرات التجميل والمكملات بتقل الأول."),
    "beauty": ("Keep cheaper sizes and local brands on the shelf.",
               "وفّر الأحجام الأصغر والماركات المحلية."),
    "jewellery": ("Families buy gold to protect savings: keep bars and coins in stock and light jewellery pieces.",
                  "الناس بتشتري دهب تحمي بيه فلوسها: وفّر السبائك والجنيهات الدهب والقطع الخفيفة."),
    "gifts": ("Offer cheaper gift options and bundles.", "قدّم هدايا أرخص وعروض مجمعة."),
    "building": ("Building slows: keep fast sizes in stock and avoid large orders of slow items.",
                 "البناء بيبطأ: وفّر المقاسات السريعة وماتطلبش كميات كبيرة من الأصناف البطيئة."),
    "cars": ("People repair old cars instead of buying new ones: keep common service parts in stock.",
             "الناس بتصلح عربياتها بدل ما تشتري جديد: وفّر قطع الصيانة الأساسية."),
    "online": ("Confirm orders before shipping: more cash-on-delivery orders get refused when money is tight.",
               "أكّد الطلب قبل الشحن: رفض الاستلام بيزيد لما الفلوس بتقل."),
    "wholesale": ("Shops will ask for longer credit: set limits per customer.",
                  "المحلات هتطلب آجل أطول: حدد سقف لكل عميل."),
    "restaurant": ("Eating out is cut first: add value meals and smaller portions.",
                   "الأكل برا أول حاجة بتتقطع: أضف وجبات اقتصادية وأحجام أصغر."),
    "general": ("Keep cheaper options in stock and watch slow items.", "وفّر بدائل أرخص وراقب الأصناف البطيئة."),
}
CAPPED_TIP = {
    "pharmacy": ("Medicine prices are set by the Drug Authority, so this comes out of your margin. Order fast-moving medicines "
                 "before shortages and earn more on items with free prices (cosmetics, supplements, care products).",
                 "أسعار الأدوية بتحددها هيئة الدواء، فده بيتخصم من هامش ربحك. اطلب الأدوية السريعة بدري قبل النواقص، "
                 "واكسب أكتر من الأصناف اللي سعرها حر (تجميل، مكملات، عناية)."),
    "bakery": ("Bread prices are capped by the Ministry of Supply, so this comes out of your margin. Buy flour ahead when you "
               "can and earn more on items without a cap.",
               "سعر العيش محدد من وزارة التموين، فده بيتخصم من هامش ربحك. اشتري الدقيق بدري لو تقدر، "
               "واكسب أكتر من الأصناف اللي مالهاش تسعيرة."),
}
CREDIT_TIP = {
    "instalments": ("Instalments now cost customers more: offer short plans with your finance partners or a cash discount.",
                    "التقسيط بقى أغلى على الزبون: قدّم أنظمة قصيرة مع شركات التمويل أو خصم للكاش."),
    "wholesale": ("The credit you give shops costs you more: shorten payment terms and follow up late payers in the Credit book.",
                  "الآجل اللي بتديه للمحلات بقى بيكلفك أكتر: قصّر مدة السداد وتابع المتأخرين في دفتر الآجل."),
    "building": ("Contractors postpone projects and ask for more credit: keep credit limits and check the Credit book.",
                 "المقاولين بيأجلوا المشاريع ويطلبوا آجل أكتر: التزم بسقف الآجل وراجع دفتر الآجل."),
}


def _egp(x: float) -> str:
    return f"EGP {abs(x):,.0f}"


def _egp_ar(x: float) -> str:
    return f"{abs(x):,.0f} ج.م"


def _weeks_ar(n: int) -> str:
    return "أسبوعين" if n == 2 else f"{n} أسابيع" if n <= 10 else f"{n} أسبوع"


def _pct(x: float) -> str:
    return f"{abs(x):.1f}%"


def _recent(ind: dict, days: int) -> bool:
    try:
        return ind.get("as_of") is not None and date.fromisoformat(ind["as_of"]) >= date.today() - timedelta(days=days)
    except ValueError:
        return False


def impact(business_type: str | None, market: dict, kpis: dict | None = None) -> dict:
    """The items for the 'What this means for you' box. `market` is market_data.payload(); `kpis` the latest run's."""
    prof = profile_for(business_type)
    ind = {i["key"]: i for i in market.get("indicators", [])}
    kpis = kpis or {}
    plan = float(kpis.get("purchase_plan_egp") or 0)
    stock = float(kpis.get("stock_value_egp") or 0)
    items: list[dict] = []

    usd = (ind.get("usd_egp") or {}).get("change_pct")
    gold = (ind.get("gold_21k") or {}).get("change_pct")
    fuels = [ind[k]["change_pct"] for k in ("fuel_92", "diesel") if k in ind and ind[k].get("change_pct") is not None
             and _recent(ind[k], 60)]
    fuel = sum(fuels) / len(fuels) if fuels else None
    infl = ind.get("inflation") or {}
    cbe = ind.get("cbe_deposit") or {}

    # 1. Cost of the next restock (dollar and fuel)
    parts = []
    if usd is not None and prof["usd"]:
        parts.append(("dollar", "الدولار", usd, prof["usd"] * usd))
    if fuel is not None and prof["fuel"]:
        parts.append(("fuel", "الوقود", fuel, prof["fuel"] * fuel))
    cost = sum(p[3] for p in parts)
    if parts and abs(cost) >= 0.3:
        up = cost > 0
        why_en = ", ".join(f"{n} {'+' if c >= 0 else '−'}{_pct(c)}" for n, _, c, _ in parts)
        why_ar = "، ".join(f"{a} {'+' if c >= 0 else '−'}{_pct(c)}" for _, a, c, _ in parts)
        egp = plan * cost / 100
        weeks = prof["lag_weeks"]
        when_en = "this week" if weeks <= 1 else f"within about {weeks} weeks" if weeks < 20 else "after the next official price review"
        when_ar = "الأسبوع ده" if weeks <= 1 else f"خلال حوالي {_weeks_ar(weeks)}" if weeks < 20 else "بعد مراجعة الأسعار الرسمية الجاية"
        en = (f"Your restock cost is likely {'up' if up else 'down'} about {_pct(cost)} ({why_en})"
              + (f": about {_egp(egp)} {'more' if up else 'less'} on your purchase plan" if plan else "")
              + f", reaching your suppliers' prices {when_en}.")
        ar = (f"تكلفة البضاعة الجاية غالباً {'هتزيد' if up else 'هتقل'} حوالي {_pct(cost)} ({why_ar})"
              + (f": يعني حوالي {_egp_ar(egp)} {'زيادة' if up else 'أقل'} على خطة الشراء" if plan else "")
              + f"، وده هيوصل لأسعار الموردين {when_ar}.")
        items.append({"kind": "cost", "tone": "bad" if up else "good", "egp": round(egp), "pct": round(cost, 2), "en": en, "ar": ar})
        if up and prof["capped"]:
            t = CAPPED_TIP[prof["tip"]]
            items.append({"kind": "margin", "tone": "bad", "egp": round(egp), "pct": round(cost, 2), "en": t[0], "ar": t[1]})
        elif up and stock:
            gain = stock * cost / 100
            items.append({"kind": "stock", "tone": "info", "egp": round(gain), "pct": round(cost, 2),
                          "en": f"Stock you already have (bought at the old cost) will cost about {_egp(gain)} more to replace. "
                                "Price it at today's replacement cost, not what you paid.",
                          "ar": f"البضاعة اللي عندك (اتشرت بالتكلفة القديمة) تعويضها هيكلف حوالي {_egp_ar(gain)} زيادة. "
                                "سعّرها بتكلفة النهارده، مش باللي دفعته."})

    # 2. Gold (jewellery)
    if prof["gold"] and gold is not None and abs(gold) >= 0.5:
        up = gold > 0
        val = stock * prof["gold"] * gold / 100
        en = (f"Gold is {'up' if up else 'down'} {_pct(gold)} in a month"
              + (f": the gold in your stock is worth about {_egp(val)} {'more' if up else 'less'}" if stock else "")
              + (". Buyers move from jewellery to bars and coins as gold rises: keep workmanship competitive and price new sales "
                 "at today's gram price." if up else ". Lower gold brings jewellery buyers back: stock popular light pieces."))
        ar = (f"الدهب {'زاد' if up else 'نزل'} {_pct(gold)} في شهر"
              + (f": الدهب اللي في مخزونك قيمته {'زادت' if up else 'قلت'} حوالي {_egp_ar(val)}" if stock else "")
              + (". لما الدهب يغلى الناس بتروح للسبائك والجنيهات بدل المشغولات: خلي المصنعية منافسة وسعّر بسعر جرام النهارده."
                 if up else ". نزول الدهب بيرجّع زباين المشغولات: وفّر القطع الخفيفة المطلوبة."))
        items.append({"kind": "gold", "tone": "info", "egp": round(val), "pct": round(gold, 2), "en": en, "ar": ar})

    # 3. Customers and inflation
    pts = infl.get("change_pts")
    if pts is not None and abs(pts) >= 1 and _recent(infl, 75):
        tip = INFLATION_TIP.get(prof["tip"], INFLATION_TIP["general"])
        if pts > 0:
            if prof["tip"] == "jewellery":
                en, ar, tone = f"Inflation rose {pts:.1f} points. {tip[0]}", f"التضخم زاد {pts:.1f} نقطة. {tip[1]}", "info"
            elif prof["wait"] >= 0.5:
                en = f"Inflation rose {pts:.1f} points. Your customers can postpone what you sell, so expect slower sales. {tip[0]}"
                ar = f"التضخم زاد {pts:.1f} نقطة. زباينك يقدروا يأجلوا الشرا، فتوقع بيع أبطأ. {tip[1]}"
                tone = "bad"
            else:
                en = f"Inflation rose {pts:.1f} points. Customers keep buying but switch to cheaper choices. {tip[0]}"
                ar = f"التضخم زاد {pts:.1f} نقطة. الزباين هيفضلوا يشتروا بس هيختاروا الأرخص. {tip[1]}"
                tone = "warning"
        else:
            en = f"Inflation fell {abs(pts):.1f} points: customers have a little more room to spend."
            ar = f"التضخم قل {abs(pts):.1f} نقطة: الزباين عندهم مساحة أكبر شوية للصرف."
            tone = "good"
        items.append({"kind": "customers", "tone": tone, "egp": None, "pct": pts, "en": en, "ar": ar})

    # 4. Interest rates
    rp = cbe.get("change_pts")
    if rp and prof["credit"] >= 0.4 and _recent(cbe, 75):
        tip = CREDIT_TIP.get(prof["tip"], CREDIT_TIP["instalments"])
        if rp > 0:
            en = f"The Central Bank raised rates by {rp:.1f} {'point' if rp == 1 else 'points'}. {tip[0]}"
            ar = f"البنك المركزي رفع الفايدة {rp:.1f} نقطة. {tip[1]}"
        else:
            en = f"The Central Bank cut rates by {abs(rp):.1f} {'point' if abs(rp) == 1 else 'points'}: instalments and credit get cheaper, a good time to push them."
            ar = f"البنك المركزي خفّض الفايدة {abs(rp):.1f} نقطة: التقسيط والآجل أرخص، وقت مناسب تروّج لهم."
        items.append({"kind": "interest", "tone": "warning" if rp > 0 else "good", "egp": None, "pct": rp, "en": en, "ar": ar})

    return {"profile": prof, "items": items, "plan_egp": plan or None, "stock_egp": stock or None,
            "note": "Estimates from the business profile; they get more exact as your own data grows."}


# ------------------------------------------------------------ trade rules for the recommendations
# dead_days: no sale for this many days -> "Clear - dead stock"; overstock_weeks: more cover than this -> discount.
# seasons: the events the Overview warns about first for this trade (names from ml/calendar_eg.EVENTS).
# The home-and-gift defaults (90 days, 17 weeks) are the ones the notebook validated on the sample data.
_DEFAULT_RULES = {"dead_days": 90, "overstock_weeks": 17,
                  "seasons": ["Pre-Ramadan", "Back to school", "White Friday", "Pre-Eid al-Adha"]}
GROUP_RULES = {
    "Food and grocery": {"dead_days": 21, "overstock_weeks": 6, "seasons": ["Pre-Ramadan", "Ramadan", "Pre-Eid al-Adha", "Summer"]},
    "Fashion": {"dead_days": 120, "overstock_weeks": 26, "seasons": ["Last 10 days of Ramadan", "Eid al-Fitr", "Back to school", "Summer"]},
    "Electronics": {"dead_days": 90, "overstock_weeks": 12, "seasons": ["White Friday", "Back to school", "Pre-Ramadan"]},
    "Home": {"dead_days": 90, "overstock_weeks": 17, "seasons": ["Pre-Ramadan", "Back to school", "White Friday", "Pre-Eid al-Adha"]},
    "Health and beauty": {"dead_days": 120, "overstock_weeks": 17, "seasons": ["Pre-Ramadan", "Eid al-Fitr", "Summer", "Mother's Day"]},
    "Gifts and personal items": {"dead_days": 180, "overstock_weeks": 26,
                                 "seasons": ["Valentine's Day", "Mother's Day", "Eid al-Fitr", "New Year & Coptic Christmas"]},
    "Books, sports and pets": {"dead_days": 150, "overstock_weeks": 26, "seasons": ["Back to school", "Summer"]},
    "Hardware and building": {"dead_days": 180, "overstock_weeks": 26, "seasons": ["Summer", "Post-holiday lull"]},
    "Cars": {"dead_days": 180, "overstock_weeks": 30, "seasons": ["Summer", "White Friday"]},
    "Online selling": {"dead_days": 90, "overstock_weeks": 17, "seasons": ["White Friday", "Pre-Ramadan", "Back to school"]},
    "Wholesale and distribution": {"dead_days": 60, "overstock_weeks": 12, "seasons": ["Pre-Ramadan", "Back to school", "Pre-Eid al-Adha"]},
    "Services, food service and making": {"dead_days": 60, "overstock_weeks": 12, "seasons": ["Ramadan", "Summer"]},
}
TYPE_RULES = {
    "Bakery": {"dead_days": 7, "overstock_weeks": 2},
    "Fruit and vegetables": {"dead_days": 7, "overstock_weeks": 2},
    "Butcher and poultry": {"dead_days": 10, "overstock_weeks": 3},
    "Dairy and cheese": {"dead_days": 14, "overstock_weeks": 3},
    "Nuts, coffee and spices": {"dead_days": 60, "overstock_weeks": 12},
    "Mobiles and accessories": {"dead_days": 60, "overstock_weeks": 10},
    "Furniture": {"dead_days": 180, "overstock_weeks": 26},
    "Pharmacy": {"dead_days": 120, "overstock_weeks": 13},
    "Gold and jewellery": {"dead_days": 365, "overstock_weeks": 52},
    "Flowers": {"dead_days": 5, "overstock_weeks": 1},
    "Tobacco": {"dead_days": 30, "overstock_weeks": 6},
    "Restaurant or cafe": {"dead_days": 10, "overstock_weeks": 3},
}


def rules_for(business_type: str | None) -> dict:
    t = (business_type or "").strip()
    group = GROUP_OF.get(t, "Other")
    return {"business_type": t or "Other", **_DEFAULT_RULES, **GROUP_RULES.get(group, {}), **TYPE_RULES.get(t, {})}
