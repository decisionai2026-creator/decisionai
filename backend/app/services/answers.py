"""Built-in answers to common questions (Arabic or English), from the store summary built by assistant.build_context."""
from __future__ import annotations

import re

ARABIC = re.compile("[\u0600-\u06FF]")


def is_arabic(text: str) -> bool:
    return bool(ARABIC.search(text))


def _fmt_egp(v: float, ar: bool) -> str:
    if v >= 1e6:
        return f"{v / 1e6:,.2f} مليون جنيه" if ar else f"EGP {v / 1e6:,.2f}M"
    return f"{v:,.0f} جنيه" if ar else f"EGP {v:,.0f}"


def _rule_answer(q: str, ctx: dict) -> tuple[str, str]:
    ar = is_arabic(q)
    t = q.lower()
    acts = ctx["actions"]
    has = lambda *w: any(x in t for x in w)
    if has("accura", "error", "wape", "reliab", "trust", "دقيق", "دقة", "خطأ", "غلط", "أثق", "اثق"):
        rows = [b for b in ctx.get("model_accuracy") or [] if b.get("wape") is not None]
        if not rows:
            return ("لسه ماتقاسناش دقة النماذج. شغّل إعادة التدريب من صفحة الإدارة." if ar else
                    "Model accuracy has not been measured yet. Run a retrain from the Admin page."), "Model back-test"
        if ar:
            parts = [f"{b['level']} ({b['model']}): خطأ {b['wape']}% مقابل {b['baseline_wape']}% للمتوسط المتحرك" for b in rows]
            msg = "دقة التوقع على آخر 13 أسبوع (WAPE، كل ما يقل أحسن): " + "؛ ".join(parts) + "."
        else:
            parts = [f"{b['level']} ({b['model']}): {b['wape']}% error vs {b['baseline_wape']}% for the moving average" for b in rows]
            msg = "Forecast error on the last 13 weeks (WAPE, lower is better): " + "; ".join(parts) + "."
        return msg, "Model back-test on the last 13 weeks"
    if has("promot", "advertis", "feature", "push", "روّج", "اروج", "أروج", "ترويج", "إعلان", "اعلان"):
        a = acts.get("Promote", {})
        top = ", ".join(p["name"] for p in ctx.get("promote_top", [])[:3])
        msg = (f"روّج لـ {int(a.get('products', 0))} منتج متوقع يزيد الطلب عليهم وعندك مخزون كفاية. أهمهم: {top}." if ar else
               f"Promote {int(a.get('products', 0))} products whose demand is forecast to rise and that have enough stock. Top picks: {top}.")
        return msg, "Inventory actions: promote"
    if has("champion", "segment", "loyal", "at risk", "how many customers", "شريحة", "شرائح", "الأبطال", "الأوفياء", "كام عميل"):
        seg = ctx["segments"]
        msg = ("شرائح العملاء: " + "، ".join(f"{k}: {v}" for k, v in seg.items()) + "." if ar else
               "Customer segments: " + ", ".join(f"{k}: {v}" for k, v in seg.items()) + ".")
        return msg, "Customer segments (RFM + K-Means)"
    if has("stopped", "lapsed", "inactive", "lost customer", "بطلوا", "وقفوا", "مبقوش"):
        return _customers(ctx, ar), "Customer segments (RFM + K-Means)"
    if has("order", "restock", "buy", "purchase", "اطلب", "أطلب", "طلب", "نطلب", "شراء", "نفاد", "تخلص", "يخلص"):
        plan = ctx["purchase_plan"]
        total = sum(p["order_value_egp"] for p in plan)
        first = plan[0] if plan else None
        urgent = ctx["restock_urgent_top"]
        if ar:
            msg = f"عندك {len(plan)} طلبات توريد بقيمة {_fmt_egp(total, True)}."
            if first:
                msg += f" ابدأ بـ {first['supplier']} يوم {first['order_date']} ({first['products']} منتج)."
            if urgent:
                msg += f" أهم منتج: {urgent[0]['name']} — {urgent[0]['reason']}"
        else:
            msg = f"Place {len(plan)} supplier orders worth {_fmt_egp(total, False)}."
            if first:
                msg += f" The largest is {first['supplier']} on {first['order_date']} ({first['products']} products)."
            if urgent:
                msg += f" Most urgent: {urgent[0]['name']}. {urgent[0]['reason']}"
        return msg, "Purchase plan, 13-week forecast, current stock and open orders"
    if has("discount", "overstock", "sale price", "خصم", "تخفيض", "زيادة"):
        a = acts.get("Discount – overstock", {})
        top = ctx["discount_top"][:1]
        if ar:
            msg = f"عندك {int(a.get('products', 0))} منتج مخزونهم أكتر من 17 أسبوع، وفلوس متجمدة فيهم حوالي {_fmt_egp(a.get('cash_tied_egp', 0), True)}."
            if top:
                msg += f" أكبرهم {top[0]['name']}: خصم مقترح {top[0]['discount_pct']:.0f}% والسعر لسه أعلى من التكلفة."
        else:
            msg = f"{int(a.get('products', 0))} products have more than 17 weeks of stock, with {_fmt_egp(a.get('cash_tied_egp', 0), False)} of cash tied up."
            if top:
                msg += f" The biggest is {top[0]['name']}: suggested {top[0]['discount_pct']:.0f}% off, still above cost."
        return msg, "Inventory actions: overstock"
    if has("dead", "clear", "not selling", "راكد", "مش بيتباع", "واقف"):
        a = acts.get("Clear – dead stock", {})
        msg = (f"عندك {int(a.get('products', 0))} منتج مابيعش من أكتر من 90 يوم، قيمتهم {_fmt_egp(a.get('cash_tied_egp', 0), True)} بالتكلفة." if ar else
               f"{int(a.get('products', 0))} products have not sold for 90+ days, worth {_fmt_egp(a.get('cash_tied_egp', 0), False)} at cost. "
               "Clear them with a discount, bundle them with best-sellers, or offer them to Champions as a lot.")
        return msg, "Inventory actions: dead stock"
    if has("call", "customer", "contact", "client", "عميل", "عملاء", "اتصل", "أكلم", "اكلم"):
        return _customers(ctx, ar), "Customer segments (RFM + K-Means)"
    if has("forecast", "ramadan", "season", "next month", "grow before", "رمضان", "توقع", "الموسم", "الشهر الجاي"):
        rising = ctx["rising_categories_pct"]
        ev = ctx["upcoming_events"][0] if ctx["upcoming_events"] else None
        cats = ", ".join(f"{c} ({v:+.0f}%)" for c, v in rising.items()) or ("مفيش" if ar else "none")
        if ar:
            msg = f"الأقسام اللي متوقع تزيد في الـ8 أسابيع الجاية: {cats}."
            if ev:
                msg += f" أقرب موسم: {ev['event']} يبدأ {ev['start']}."
        else:
            msg = f"Categories forecast to rise over the next 8 weeks: {cats}."
            if ev:
                msg += f" Next season: {ev['event']} starts {ev['start']}."
        return msg, "13-week category forecast and Egyptian calendar"
    if has("sales", "revenue", "growth", "growing", "margin", "doing", "مبيعات", "إيراد", "ربح", "نمو"):
        k = ctx["kpis"]
        msg = (f"مبيعات {k['period_label']}: {_fmt_egp(k['sales_ytd_egp'] or 0, True)}، بزيادة {k['sales_growth_pct']}% عن نفس الفترة السنة اللي فاتت. هامش الربح الإجمالي {k['gross_margin_pct']}%." if ar else
               f"Sales {k['period_label']}: {_fmt_egp(k['sales_ytd_egp'] or 0, False)}, {k['sales_growth_pct']:+}% on the same period last year "
               f"(units {k['units_growth_pct']:+}%). Gross margin over the last 12 months: {k['gross_margin_pct']}%.")
        return msg, "Sales history"
    msg = ("ممكن تسألني: أطلب إيه الأسبوع ده؟ إيه المنتجات اللي محتاجة خصم؟ مين العملاء اللي أكلمهم؟ إيه اللي هيزيد في رمضان؟" if ar else
           "You can ask: What should I order this week? Which products need a discount? Who should I call? "
           "Which categories grow before Ramadan? How are sales this year?")
    return msg, ""


def _customers(ctx: dict, ar: bool) -> str:
    lapsed = ctx["high_value_lapsed_customers"]
    ids = ", ".join(c["customer_id"] for c in lapsed[:3])
    at_risk = ctx["segments"].get("At risk", 0)
    msg = (f"اتصل بالعملاء {ids}: من أعلى 10% صرفاً ومطلبوش من أكتر من 6 شهور. وكمان فيه {at_risk} عميل معرضين للفقد، ابعتلهم رسالة واتساب بعرض لفترة محدودة." if ar else
           f"Call customers {ids}: they are in your top 10% by spend but have not ordered for 6+ months. "
           f"Also send the {at_risk} At-risk customers a time-limited WhatsApp offer.")
    return msg
