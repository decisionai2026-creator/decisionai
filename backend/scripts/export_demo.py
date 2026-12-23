"""Runs the four AI models on the Decisionai v2 dataset and saves the API responses as JSON for the website's demo mode.

The demo site (npm run build:demo) then works with no server or database: handy for a presentation or GitHub Pages.
The JSON has the same shape as the real API (backend/app/routers), so the same React screens are used.

    python scripts/export_demo.py                 # writes frontend/public/demo/*.json
    python scripts/export_demo.py --no-backtest   # faster, without model accuracy
"""
from __future__ import annotations

import argparse
import io
import json
import math
import sys
import zipfile
from datetime import date, datetime
from types import SimpleNamespace
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.ml.pipeline import run_pipeline  # noqa: E402
from app.ml.segmentation import ORDER, PLAYBOOK  # noqa: E402
from app.services.answers import _rule_answer  # noqa: E402
from app.services.kpis import compute_kpis  # noqa: E402
from app.services.reports import build_report  # noqa: E402
from app.ml.whatif import DEFAULT_E, price_sensitivity  # noqa: E402
from app.routers.whatif import COLS as WHATIF_COLS  # noqa: E402
from app.services.notify import run_messages  # noqa: E402
from app.routers.billing import ANNUAL_PAID_MONTHS, PLANS  # noqa: E402

DATASET = ROOT.parent / "data" / "Decisionai_Dataset_v2.zip"
OUT = ROOT.parent / "frontend" / "public" / "demo"
SLUGS = {"urgent": "Restock – urgent", "restock": "Restock", "promote": "Promote", "discount": "Discount – overstock",
         "clear": "Clear – dead stock", "none": "No action"}
CARD_ORDER = ["Restock – urgent", "Restock", "Promote", "Discount – overstock", "Clear – dead stock"]
COLUMNS = ["product_id", "description", "category", "abc", "action", "reason", "stock_on_hand", "on_order_qty", "fc_4w", "fc_13w",
           "weeks_of_cover", "lead_time_days", "safety_stock", "reorder_point", "order_qty", "case_size", "order_value_egp",
           "supplier_id", "supplier_name", "order_day", "lost_units_if_ignored", "margin_at_risk_egp", "excess_units",
           "cash_tied_egp", "suggested_discount_pct", "wholesale_price_egp", "discounted_price_egp", "unit_cost_egp"]
PAGE = 25
QUESTIONS = ["What should I order this week?", "Which products need a discount?", "Who should I call today?",
             "Which categories grow before Ramadan?", "أطلب إيه الأسبوع ده؟", "إيه المنتجات اللي محتاجة خصم؟",
             "مين العملاء اللي أكلمهم النهارده؟", "إيه الأقسام اللي هتزيد قبل رمضان؟"]


def clean(v):
    if isinstance(v, dict):
        return {str(k): clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [clean(x) for x in v]
    if isinstance(v, (np.floating, float)):
        return None if (math.isnan(v) or math.isinf(v)) else round(float(v), 4)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    if isinstance(v, (pd.Timestamp, datetime, date)):
        return v.date().isoformat() if isinstance(v, (pd.Timestamp, datetime)) else v.isoformat()
    return v


def csv(name: str, **kw) -> pd.DataFrame:
    with zipfile.ZipFile(DATASET) as z:
        member = next(m for m in z.namelist() if m.endswith(f"{name}.csv"))
        return pd.read_csv(io.BytesIO(z.read(member)), encoding="utf-8-sig", **kw)


def save(name: str, data) -> None:
    path = OUT / f"{name}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(clean(data), ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def new_screens(s, products, stock, recs, now, today) -> None:
    """Sizes (from the real product names), real profit (sample costs) and deliveries (simulated, and marked as such)."""
    from app.services import deliveries as dl
    from app.services.profit import calculate
    from app.services.sizes import analyse
    r = analyse(s, products, pd.DataFrame(), stock, recs, price_sensitivity(s), now.date(), seasonal=False)
    save("sizes", {**r, "total": len(r["styles"]), "page": 1, "page_size": 20})

    # The dataset has no delivery results: outcomes below are drawn at random, only to show the screen.
    rng = np.random.default_rng(7)
    x = s[(s.channel == "Website") & (s.payment_method == "Cash on delivery") & (s.quantity > 0) & (s.invoice_datetime > now - pd.Timedelta(days=180))]
    base = {"Cairo": .09, "Giza": .11, "Alexandria": .12}
    rows = []
    for inv, g in x.groupby("invoice_id"):
        first = g.iloc[0]
        waiting = first.invoice_datetime > now - pd.Timedelta(days=3)
        refused = rng.random() < base.get(first.governorate, .2)
        rows.append({"order_id": inv, "order_date": first.invoice_datetime.date(), "status": "pending" if waiting else "refused" if refused else "delivered", "cod": True,
                     "value_egp": float(g.line_total_egp.sum()), "governorate": first.governorate or "", "customer_id": "", "items": [[p, int(q)] for p, q in zip(g.product_id, g.quantity)]})
    d = pd.DataFrame(rows)
    costs = {"shipping_per_order": 60, "return_shipping": 40, "packaging_per_order": 10, "cod_fee_pct": 1, "payment_fee_pct": 2.75, "ads_per_month": 25000, "fixed_per_month": 60000}
    save("deliveries", {**dl.analyse(d, dict(zip(products.product_id, products.description)), costs), "sample": True})
    for n in (30, 90, 365):
        save(f"profit/{n}", {**calculate(s, products, pd.DataFrame(), pd.DataFrame(), costs, n), "sample": True})
    save("purchase-orders", {"orders": [], "can_edit": True})


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-backtest", action="store_true")
    ap.add_argument("--today", default="2025-11-30")
    args = ap.parse_args()

    sales = csv("sales_transactions", dtype={"invoice_id": str, "product_id": str, "customer_id": str}, parse_dates=["invoice_datetime"])
    products = csv("products", dtype={"product_id": str})
    suppliers = csv("suppliers")
    stock = csv("inventory_snapshot", dtype={"product_id": str})
    customers = csv("customers", dtype={"customer_id": str})
    res = run_pipeline(sales, products, suppliers, stock, today=args.today, run_backtest=not args.no_backtest)
    s = sales.merge(products[["product_id", "category"]], on="product_id", how="left") if "category" not in sales else sales
    kpis = compute_kpis(s, products, stock, res.products, res.purchase_plan, res.today)
    fc, recs, plan, cust = res.forecast, res.products.copy(), res.purchase_plan, res.customers.copy()
    today = res.today.date().isoformat()
    events = res.info.get("upcoming_events", [])
    recs = recs.sort_values("priority_egp", ascending=False) if "priority_egp" in recs else recs

    def series(frame: pd.Series) -> list[dict]:
        return [{"week_end": w.date().isoformat(), "units": round(float(v), 1)} for w, v in frame.items()]

    # Overview + sales
    urgent = recs[recs.action == "Restock – urgent"].head(5)
    save("overview", {
        "data_up_to": today, "forecast_weeks": [w.date().isoformat() for w in fc.weeks],
        "kpis": {x: kpis.get(x) for x in ("period_label", "sales_ytd_egp", "sales_growth_pct", "units_growth_pct", "gross_margin_pct",
                                          "revenue_12m_egp", "stock_value_egp", "dead_stock_share_pct", "purchase_plan_egp",
                                          "products_to_order", "suppliers_to_order")},
        "actions": [{"action": a, **kpis.get("actions", {}).get(a, {"products": 0, "order_value_egp": 0, "margin_at_risk_egp": 0, "cash_tied_egp": 0})}
                    for a in CARD_ORDER],
        "season_alert": next((e for e in events if e["event"] in ("Pre-Ramadan", "Back to school", "White Friday", "Pre-Eid al-Adha")), None),
        "rising_categories": res.info.get("rising_categories", {}),
        "chart": {"history": series(fc.history_total), "forecast": series(fc.store_total), "model": fc.models["Store total"]},
        "restock_urgent": urgent[["product_id", "description", "category", "weeks_of_cover", "lead_time_days", "order_qty",
                                  "supplier_name", "order_day"]].to_dict("records"),
    })
    save("sales", {"data_up_to": today, **{x: kpis.get(x) for x in (
        "period_label", "sales_ytd_egp", "sales_growth_pct", "units_growth_pct", "revenue_12m_egp", "gross_margin_pct",
        "monthly_sales", "sales_by_category", "sales_by_channel", "registered_sales_share_pct", "customers_12m", "invoices_12m")}})

    # Credit book (sample customers and what the shop owes)
    from types import SimpleNamespace as NS
    from app.services.credit import book, demo_entries
    accs, ents, eid = [], [], 0
    sup_rows = suppliers.sort_values("supplier_id").head(2)
    for i, (acc, lines) in enumerate(demo_entries(date.today(), list(zip(sup_rows.supplier_id.astype(str), sup_rows.supplier_name))), start=1):
        accs.append(NS(id=i, **acc))
        for e in lines:
            eid += 1
            ents.append(NS(id=eid, account_id=i, **e))
    b = book(accs, ents, date.today())
    save("credit", b)
    for a in accs:
        mine = sorted([e for e in ents if e.account_id == a.id], key=lambda e: (e.entry_date, e.id), reverse=True)
        row = next(r for r in b["accounts"] if r["id"] == a.id)
        save(f"credit/account/{a.id}", {**row, "entries": [{"id": e.id, "kind": e.kind, "amount_egp": e.amount_egp,
             "entry_date": e.entry_date.isoformat(), "due_date": e.due_date.isoformat() if e.due_date else None,
             "note": e.note} for e in mine]})

    # Money leaks for 30, 90 and 365 days
    from app.services.leakage import detect
    late = {"overdue_egp": b["owed_to_you"]["overdue_egp"], "people_overdue": b["owed_to_you"]["people_overdue"],
            "items": [{"name": a["name"], "overdue_egp": a["overdue_egp"], "days_overdue": a["days_overdue"]}
                      for a in b["accounts"] if a["side"] == "receivable" and a["overdue_egp"] > 0.005]}
    for d in (30, 90, 365):
        save(f"leakage/{d}", detect(s, products, recs, late, d))
    from app.services.health import score as health_score
    save("health-score", health_score(s, recs, detect(s, products, recs, {**late, "items": []}, 90), b))

    # What if simulator: every product's plan and each category's price sensitivity
    sens = price_sensitivity(s)
    wi = recs[(recs.fc_13w > 0) | (recs.stock_on_hand > 0)]
    save("whatif", {"run_id": 1, "today": today, "cols": WHATIF_COLS,
                    "products": [[r.product_id, r.description, r.category, r.abc, round(r.fc_4w, 2), round(r.fc_13w, 2),
                                  round(r.wholesale_price_egp, 2), round(r.unit_cost_egp, 2), round(r.stock_on_hand, 1),
                                  round(r.on_order_qty, 1), int(r.case_size or 1)] for r in wi.itertuples()],
                    "categories": [{"name": c, **sens.get(c, {"elasticity": DEFAULT_E, "source": "typical", "observations": 0})}
                                   for c in sorted(wi.category.unique())]})

    # Reports: recent weeks, months and years (the demo can page through these)
    keep = {"week": 12, "month": 24, "year": 5}
    for period, n in keep.items():
        latest = build_report(s, products, period)
        starts = [p["start"] for p in latest["periods"][:n]]
        for st in starts:
            r = build_report(s, products, period, st)
            r["periods"] = latest["periods"][:n]
            if r["previous_start"] not in starts:
                r["previous_start"] = None
            save(f"reports/{period}/{st}", r)
        save(f"reports/{period}/latest", build_report(s, products, period) | {"periods": latest["periods"][:n]})

    # Forecasts: one file per series
    backtest = {b["level"]: b for b in fc.backtest}
    cats = list(fc.categories.columns)
    table = []
    for c in cats:
        last, nxt = float(fc.history_categories[c].tail(13).sum()), float(fc.categories[c].sum())
        table.append({"category": c, "last_13_weeks": round(last), "next_13_weeks": round(nxt),
                      "change_pct": round((nxt / last - 1) * 100, 1) if last else None, "model": fc.models["Categories"]})
    table.sort(key=lambda t: -t["next_13_weeks"])
    common = {"data_up_to": today, "series_options": ["Store total", *cats], "by_category": table, "upcoming_events": events,
              "top_products": [{"series": str(p), "next_13_weeks": round(float(fc.top_products[p].sum()))} for p in fc.top_products.columns]}
    save("forecasts/Store total", {**common, "series": "Store total", "history": series(fc.history_total), "forecast": series(fc.store_total),
                                   "model": fc.models["Store total"], "accuracy": backtest.get("Store total")})
    for c in cats:
        save(f"forecasts/{c}", {**common, "series": c, "history": series(fc.history_categories[c]), "forecast": series(fc.categories[c]),
                                "model": fc.models["Categories"], "accuracy": backtest.get("Categories")})

    from app.services.proof import summary as proof_summary
    save("proof", proof_summary(fc.proof))

    # Inventory: first 4 pages per action (the demo search filters within these)
    counts = {slug: int((recs.action == name).sum()) for slug, name in SLUGS.items()}
    highlights = {slug: (recs[recs.action == SLUGS[slug]].head(1)[COLUMNS].to_dict("records") or [None])[0]
                  for slug in ("discount", "clear", "promote")}
    for slug, name in SLUGS.items():
        rows = recs[recs.action == name][COLUMNS].head(PAGE * 4).to_dict("records")
        save(f"inventory/{slug}", {"data_up_to": today, "action": slug, "counts": counts, "total": counts[slug], "page": 1,
                                   "page_size": PAGE, "items": rows, "highlights": highlights})
    plan_rows = plan.sort_values("order_date").to_dict("records")
    owed = {}
    for r in b["accounts"]:
        if r["side"] == "payable" and r["supplier_id"]:
            o = owed.setdefault(r["supplier_id"], {"balance_egp": 0.0, "overdue_egp": 0.0})
            o["balance_egp"] += r["balance_egp"]
            o["overdue_egp"] += r["overdue_egp"]
    for row in plan_rows:
        o = owed.get(str(row.get("supplier_id")), {})
        row["owed_egp"], row["owed_overdue_egp"] = round(o.get("balance_egp", 0), 2), round(o.get("overdue_egp", 0), 2)
    save("purchase-plan", {"data_up_to": today, "total_egp": round(float(plan.order_value_egp.sum()), 2), "suppliers": plan_rows})

    # Customers
    channel = dict(zip(customers.customer_id, customers.preferred_channel))
    cust["favourite_category"] = cust["favourite_category"].fillna("")
    cust = cust.sort_values(["alert_high_value_lapsed", "priority_egp"], ascending=[False, False])

    def contacts(df: pd.DataFrame) -> list[dict]:
        return [{"customer_id": str(r.customer_id), "segment": r.segment, "alert_high_value_lapsed": bool(r.alert_high_value_lapsed),
                 "recency_days": int(r.recency_days), "frequency": int(r.frequency), "monetary_egp": float(r.monetary_egp),
                 "favourite_category": r.favourite_category, "action": r.action, "message": r.message,
                 "suggested_products": getattr(r, "suggested_products", "") or "", "preferred_channel": channel.get(str(r.customer_id), "")}
                for r in df.head(50).itertuples()]
    segs = [{"segment": sg, "customers": int((cust.segment == sg).sum()), "past_spend_egp": round(float(cust.loc[cust.segment == sg, "monetary_egp"].sum()), 2),
             "action": PLAYBOOK[sg][0], "message": PLAYBOOK[sg][1]} for sg in ORDER]
    base = {"data_up_to": today, "total": len(cust), "high_value_lapsed": int(cust.alert_high_value_lapsed.sum()), "segments": segs}
    save("customers/all", {**base, "contacts": contacts(cust)})
    for sg in ORDER:
        save(f"customers/{sg}", {**base, "contacts": contacts(cust[cust.segment == sg])})

    # Assistant: built-in answers to the suggested questions
    item = lambda r: {"product_id": r["product_id"], "name": str(r["description"]).title(), "category": r["category"], "reason": r["reason"],
                      "order_qty": r["order_qty"], "supplier": r["supplier_name"], "order_day": r["order_day"],
                      "weeks_of_cover": None if pd.isna(r["weeks_of_cover"]) else round(float(r["weeks_of_cover"]), 1),
                      "cash_tied_egp": r["cash_tied_egp"], "discount_pct": r["suggested_discount_pct"]}
    top = lambda name: [item(r) for r in recs[recs.action == name].head(5).to_dict("records")]
    lapsed = cust[cust.alert_high_value_lapsed].sort_values("monetary_egp", ascending=False)
    ctx = clean({
        "data_up_to": today, "kpis": {x: kpis.get(x) for x in ("period_label", "sales_ytd_egp", "sales_growth_pct", "units_growth_pct",
                                                              "gross_margin_pct", "stock_value_egp", "dead_stock_share_pct")},
        "actions": kpis.get("actions", {}),
        "purchase_plan": [{"supplier": p["supplier_name"], "order_date": p["order_date"], "products": p["products"], "urgent": p["urgent"],
                           "order_value_egp": round(float(p["order_value_egp"]))} for p in plan.sort_values("order_value_egp", ascending=False).to_dict("records")],
        "restock_urgent_top": top("Restock – urgent"), "discount_top": top("Discount – overstock"),
        "dead_stock_top": top("Clear – dead stock"), "promote_top": top("Promote"),
        "rising_categories_pct": res.info.get("rising_categories", {}), "upcoming_events": events[:5],
        "segments": {sg: int((cust.segment == sg).sum()) for sg in ORDER},
        "high_value_lapsed_customers": [{"customer_id": str(c.customer_id), "days_since_order": int(c.recency_days), "spend_egp": round(float(c.monetary_egp)),
                                         "favourite_category": c.favourite_category} for c in lapsed.head(5).itertuples()],
        "model_accuracy": fc.backtest,
    })
    answers = {}
    for q in QUESTIONS:
        text, source = _rule_answer(q, ctx)
        answers[q] = {"answer": text, "sources": source or "Latest Decisionai analysis", "engine": "built-in"}
    save("assistant", answers)

    # Notifications (what the users see after this run) and billing
    fake_run = SimpleNamespace(today=res.today.date(), info={"kpis": kpis, "high_value_lapsed": int(cust.alert_high_value_lapsed.sum()),
                                                             "upcoming_events": events})
    for lang in ("en", "ar"):
        items = [{"id": i + 1, **m, "read": False, "created_at": f"{today}T06:01:00"} for i, m in enumerate(run_messages(fake_run, lang == "ar"))]
        items.append({"id": len(items) + 1, "kind": "billing", "level": "good", "link": "/billing", "read": True,
                      "created_at": "2025-11-01T10:00:00",
                      "title": "تم استلام الدفع: خطة Pro لحد 30 نوفمبر 2026" if lang == "ar" else "Payment received: Pro plan until 30 Nov 2026",
                      "body": "فاتورة DA-2025-00012، 9,990 ج.م." if lang == "ar" else "Invoice DA-2025-00012, EGP 9,990."})
        save(f"notifications_{lang}", {"unread": sum(not n["read"] for n in items), "items": items,
                                        "channels": {"email": True, "whatsapp": True}, "channels_available": {"email": True, "whatsapp": True},
                                        "deliveries": [{"channel": "email", "kind": "alerts", "recipient": "owner@decisionai.app", "status": "sent",
                                                        "subject": f"Decisionai: {len(items) - 1} new alerts", "created_at": f"{today}T06:01:05"},
                                                       {"channel": "whatsapp", "kind": "alerts", "recipient": "010 1234 5678", "status": "sent",
                                                        "subject": f"Decisionai: {len(items) - 1} new alerts", "created_at": f"{today}T06:01:06"}]})
    save("billing", {"plan": "Pro", "paid_until": "2026-11-30",
                     "plans": [{"name": k, **v, "annual_price_egp": v["price_egp"] * ANNUAL_PAID_MONTHS} for k, v in PLANS.items()],
                     "invoices": [{"id": 1, "number": "DA-2025-00012", "plan": "Pro", "billing_cycle": "annual", "months": 12, "amount_egp": 9990,
                                   "status": "paid", "payment_method": "instapay", "payment_reference": "IPN-778812",
                                   "period_start": "2025-12-01", "period_end": "2026-11-30", "created_at": "2025-11-01T09:30:00",
                                   "paid_at": "2025-11-01T10:00:00"}],
                     "payment_methods": {"instapay": "decisionai@instapay", "bank_transfer": "Banque Misr · Decisionai · EG38 0002 …",
                                         "wallet": "010 0000 0000 (Vodafone Cash)"},
                     "can_manage": True, "can_confirm": False})

    # Settings, admin, uploads
    save("me", {"id": 1, "name": "Mohamed Elgebaly", "email": "owner@decisionai.app", "role": "owner", "store_id": 1,
                "store_name": "Nile Home Store", "plan": "Pro", "avatar": "", "preferences": {}, "phone": "010 1234 5678",
                "last_active": f"{today}T09:00:00", "member_since": "2025-09-01T10:00:00"})
    save("settings", {"store": {"name": "Nile Home Store", "business_type": "Home and kitchen", "city": "Cairo", "phone": "",
                                "currency": "EGP", "week_ends_on": "Thursday", "plan": "Pro"},
                      "preferences": {"language": "en", "theme": "light", "notifications": {k: True for k in ("urgent_restock", "weekly_plan", "high_value", "seasons")},
                                      "channels": {"email": True, "whatsapp": True}},
                      "channels_available": {"email": True, "whatsapp": True}, "phone": "010 1234 5678"})
    save("admin", {
        "model_health": fc.backtest, "models": fc.models,
        "last_run": {"id": 1, "status": "done", "started_at": f"{today}T06:00:00", "finished_at": f"{today}T06:01:00",
                     "seconds": res.seconds, "error": "", "trigger": "demo"},
        "checks": res.checks, "data_up_to": today,
        "users": [{"id": i + 1, "name": n, "email": f"{r}@decisionai.app", "role": r, "is_active": True, "last_active": today}
                  for i, (n, r) in enumerate([("Mohamed Elgebaly", "owner"), ("Youssef Sherif", "manager"),
                                              ("Wesal Mostafa", "staff"), ("Ahmed Emad", "admin")])],
        "uploads": [{"file_name": "sales_transactions.csv", "status": "analysed", "created_at": today}], "runs_total": 1,
        "alerts": {"channels_available": {"email": True, "whatsapp": True},
                   "deliveries": [{"channel": "email", "kind": "alerts", "recipient": "owner@decisionai.app", "status": "sent", "created_at": today}]},
        "payments_to_confirm": 0,
    })
    save("uploads", {"uploads": [{"id": 1, "file_name": "sales_transactions.csv", "kind": "sales", "detected_format": "standard",
                                  "status": "analysed", "lines": len(sales), "net_sales_egp": float((sales.quantity * sales.unit_price_egp).sum()) if "unit_price_egp" in sales else 0,
                                  "error": "", "created_at": today, "report": {}}], "analysis_status": "done"})
    new_screens(s, products, stock, recs, res.today, today)
    from app.services.market_data import demo_payload
    save("market", demo_payload())
    from app.services.business_impact import impact
    save("market_impact", impact("Home and kitchen", demo_payload(), kpis))
    print(f"Demo data written to {OUT} ({sum(1 for _ in OUT.rglob('*.json'))} files)")
    # Results summary (also used for the Chapter 7 test results)
    print("RESULTS models", json.dumps(clean(fc.models)))
    for b in fc.backtest:
        print("RESULTS backtest", json.dumps(clean(b)))
    print("RESULTS actions", json.dumps({k: int(v) for k, v in recs.action.value_counts().items()}, ensure_ascii=False))
    print("RESULTS plan", round(float(plan.order_value_egp.sum()), 2), len(plan))
    print("RESULTS segments", json.dumps({sg: int((cust.segment == sg).sum()) for sg in ORDER}), int(cust.alert_high_value_lapsed.sum()))
    print("RESULTS checks", json.dumps(clean(res.checks)))
    print("RESULTS seconds", json.dumps(clean(res.seconds)))


if __name__ == "__main__":
    main()
