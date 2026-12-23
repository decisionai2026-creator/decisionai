"""Cash on delivery: which orders are refused at the door, what they cost, and which waiting orders to call first.

The chance for a waiting order starts from the shop's own average and moves with the area, the customer's earlier orders
and the products in it. Small groups are pulled towards the average, so two refusals out of three do not brand an area.
It is an estimate to choose who to call, not a reason to refuse a customer.
"""
from __future__ import annotations

import io

import numpy as np
import pandas as pd

from ..ml.cleaning import GOVERNORATE, CleaningError
from ..ml.flexible import _code, norm, num, parse_dates, prepare

ENOUGH, MIN_GROUP = 30, 10
PULL = {"area": 20, "product": 20, "customer": 2}
COLS = {
    "order_id": ["order", "order id", "order number", "order no", "order reference", "business reference", "reference", "tracking number", "awb",
                 "shipment number", "رقم الطلب", "رقم الاوردر", "الاوردر", "رقم الشحنه", "رقم البوليصه", "كود الشحنه"],
    "date": ["date", "order date", "created at", "created", "creation date", "pickup date", "shipping date", "التاريخ", "تاريخ الطلب", "تاريخ الشحن", "تاريخ الانشاء"],
    "status": ["status", "delivery status", "order status", "shipment status", "state", "الحاله", "حاله الطلب", "حاله الشحنه", "حاله التوصيل"],
    "value": ["cod", "cod amount", "amount", "value", "total", "order value", "cash collected", "collection amount", "المبلغ", "قيمه الطلب", "الاجمالي", "مبلغ التحصيل"],
    "area": ["governorate", "city", "area", "zone", "province", "destination", "dropoff city", "المحافظه", "المدينه", "المنطقه"],
    "customer_id": ["customer id", "customer code", "كود العميل"],
    "product_id": ["product code", "sku", "item code", "product id", "كود الصنف", "كود المنتج"],
    "quantity": ["quantity", "qty", "items", "الكميه", "العدد"],
}
REFUSED = ["refused", "rejected", "returned", "return", "rto", "returned to business", "returned to origin", "returned to sender", "failed", "undelivered",
           "not delivered", "canceled by customer", "مرتجع", "مرفوض", "رفض", "رفض الاستلام", "مرتجعات", "لم يتم التسليم", "تم الارجاع", "راجع"]
DELIVERED = ["delivered", "completed", "successful", "success", "paid", "collected", "تم التسليم", "تم التوصيل", "تم", "مكتمل", "تم التحصيل", "وصل"]
DROPPED = ["cancelled", "canceled", "cancelled before pickup", "terminated", "ملغي", "ملغى", "الغاء", "تم الالغاء"]


def read_status(text: str) -> str | None:
    t = norm(text)
    if not t:
        return None
    for words, kind in ((REFUSED, "refused"), (DELIVERED, "delivered"), (DROPPED, "dropped")):
        if t in {norm(w) for w in words}:
            return kind
    if any(t.startswith(norm(w)) for w in ("returned", "refused", "rejected", "مرتجع", "مرفوض", "رفض")):
        return "refused"
    return None


def read_file(content: bytes, name: str) -> tuple[list[dict], dict]:
    """A courier's export (any column order, Arabic or English) as delivery rows. Names, phones and addresses are not read."""
    df, _, _ = prepare(content, name)
    look = {norm(w): k for k, ws in COLS.items() for w in ws}
    role: dict[str, str] = {}
    for c in df.columns:
        k = look.get(norm(c))
        if k and k not in role:
            role[k] = c
    missing = [k for k in ("order_id", "date", "status") if k not in role]
    if missing:
        words = {"order_id": "an order number", "date": "a date", "status": "a delivery status"}
        raise CleaningError("The file needs " + ", ".join(words[m] for m in missing) + " column. Columns found: " + ", ".join(map(str, df.columns[:12])))
    dates, _ = parse_dates(df[role["date"]])
    rows, other = {}, {}
    skipped = 0
    get = lambda i, k: "" if k not in role or df[role[k]].iloc[i] is None or str(df[role[k]].iloc[i]) in ("nan", "None") else str(df[role[k]].iloc[i]).strip()
    for i in range(len(df)):
        oid = get(i, "order_id").lstrip("#").removesuffix(".0")[:60]
        if not oid or pd.isna(dates.iloc[i]):
            skipped += 1
            continue
        raw = get(i, "status")
        st = read_status(raw)
        if st is None:
            other[raw] = other.get(raw, 0) + 1
            st = "pending"
        if st == "dropped":
            skipped += 1
            continue
        area = get(i, "area")
        r = rows.setdefault(oid, {"order_id": oid, "source": "file", "order_date": dates.iloc[i].date(), "status": st, "cod": True, "value_egp": 0.0,
                                  "governorate": GOVERNORATE.get(area, GOVERNORATE.get(area.lower(), area))[:60],
                                  "customer_id": get(i, "customer_id").removesuffix(".0")[:40], "items": []})
        v = num(get(i, "value")) if "value" in role else np.nan
        r["value_egp"] = max(r["value_egp"], float(v) if v == v else 0.0)
        if get(i, "product_id"):
            q = num(get(i, "quantity")) if "quantity" in role else 1
            r["items"].append([_code(get(i, "product_id"))[:40], int(q) if q == q and q > 0 else 1])
    if not rows:
        raise CleaningError("No orders could be read from this file.")
    return list(rows.values()), {"orders": len(rows), "skipped": skipped, "unknown_statuses": sorted(other, key=lambda k: -other[k])[:8]}


def analyse(d: pd.DataFrame, names: dict[str, str], costs: dict, days: int = 180) -> dict:
    trip = costs.get("shipping_per_order", 0) + costs.get("return_shipping", 0) + costs.get("packaging_per_order", 0)
    if d.empty:
        return {"orders": 0}
    d = d.copy()
    d["order_date"] = pd.to_datetime(d.order_date)
    end = d.order_date.max()
    d = d[d.order_date > end - pd.Timedelta(days=days)]
    done = d[d.status.isin(["delivered", "refused"])].copy()
    done["no"] = (done.status == "refused").astype(int)
    n, k = len(done), int(done.no.sum())
    base = k / n if n else 0.0

    def rates(frame, key, pull):
        g = frame.groupby(key).agg(orders=("no", "size"), refused=("no", "sum"), value=("value_egp", "sum"))
        g["est"] = (g.refused + pull * base) / (g.orders + pull)
        return g
    areas = rates(done[done.governorate != ""], "governorate", PULL["area"])
    people = rates(done[done.customer_id != ""], "customer_id", PULL["customer"])
    flat = [(p, r, v) for items, r, v in zip(done["items"], done.no, done.value_egp) for p in {i[0] for i in items}]
    goods = rates(pd.DataFrame(flat, columns=["product_id", "no", "value_egp"]), "product_id", PULL["product"])

    def table(g, label):
        g = g[(g.orders >= MIN_GROUP) & (g.refused > 0)].assign(cost=lambda x: x.refused * trip)
        g = g.sort_values(["refused", "est"], ascending=False).head(10)
        return [{"name": label(i), "orders": int(r.orders), "refused": int(r.refused), "rate_pct": round(r.refused / r.orders * 100, 1),
                 "cost_egp": round(r.cost, 2)} for i, r in g.iterrows()]

    calls = []
    wait = d[(d.status == "pending") & d.cod]
    if n >= ENOUGH and 0 < base < 1:
        odds = lambda p: p / (1 - p)
        for o in wait.itertuples():
            x, why = odds(base), []
            for g, key, tag in ((areas, o.governorate, "area"), (people, o.customer_id, "customer")):
                if key and key in g.index:
                    x *= odds(g.est[key]) / odds(base)
                    if g.est[key] > base * 1.25 and (tag != "customer" or g.refused[key] > 0):
                        why.append(tag)
            worst = max((goods.est[i[0]] for i in o.items if i[0] in goods.index), default=base)
            x *= odds(worst) / odds(base)
            if worst > base * 1.25:
                why.append("product")
            calls.append({"order_id": o.order_id, "date": o.order_date.date().isoformat(), "value_egp": round(o.value_egp, 2), "governorate": o.governorate,
                          "risk_pct": round(x / (1 + x) * 100), "why": why})
        calls.sort(key=lambda r: (-r["risk_pct"], -r["value_egp"]))
    month = done.assign(m=done.order_date.dt.strftime("%Y-%m")).groupby("m").agg(orders=("no", "size"), refused=("no", "sum"))
    return {"orders": int(len(d)), "finished": n, "refused": k, "waiting": int(len(wait)), "rate_pct": round(base * 100, 1), "cost_set": trip > 0,
            "cost_per_refusal_egp": round(trip, 2), "cost_egp": round(k * trip, 2), "sales_lost_egp": round(float(done.value_egp[done.no == 1].sum()), 2),
            "start": (end - pd.Timedelta(days=days - 1)).date().isoformat(), "end": end.date().isoformat(), "enough": n >= ENOUGH, "needed": ENOUGH,
            "areas": table(areas, str), "products": table(goods, lambda i: names.get(i, i)),
            "repeat_refusers": int(((people.refused >= 2)).sum()), "calls": calls[:50],
            "months": [{"month": m, "orders": int(r.orders), "refused": int(r.refused), "rate_pct": round(r.refused / r.orders * 100, 1)} for m, r in month.iterrows()]}


def template() -> str:
    buf = io.StringIO()
    buf.write("order_number,date,status,amount,governorate,sku,quantity\n1001,2026-12-01,Delivered,650,Cairo,SHIRT-BLK-M,1\n1002,2026-12-01,Returned,420,Giza,DRESS-RED-L,1\n")
    return buf.getvalue()
