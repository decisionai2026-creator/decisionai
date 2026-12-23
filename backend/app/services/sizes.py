"""Sizes, colours and end-of-season prices: how many of each size to buy, and when to start the sale.

Sizes come from a connected store, or are read from product names like "Linen shirt - Black / L". A name is only read as
a size when the same garment appears in at least two sizes, so "Kit Kat M" on its own stays an ordinary product.
"""
from __future__ import annotations

import math
import re
from datetime import date, timedelta

import pandas as pd

from ..ml.whatif import DEFAULT_E

LETTERS = ["XXS", "XS", "S", "M", "L", "XL", "XXL", "XXXL", "4XL", "5XL", "6XL"]
ALIAS = {"2XL": "XXL", "3XL": "XXXL", "2XS": "XXS", "SMALL": "S", "MEDIUM": "M", "LARGE": "L", "X-LARGE": "XL", "صغير": "S", "وسط": "M",
         "كبير": "L", "FREE SIZE": "One size", "ONE SIZE": "One size", "فري سايز": "One size", "مقاس واحد": "One size"}
COLOURS = {"black", "white", "red", "blue", "navy", "green", "olive", "yellow", "orange", "pink", "purple", "brown", "beige", "grey", "gray",
           "cream", "camel", "burgundy", "maroon", "turquoise", "silver", "gold", "khaki", "off white", "light blue", "dark blue",
           "اسود", "أسود", "ابيض", "أبيض", "احمر", "أحمر", "ازرق", "أزرق", "كحلي", "اخضر", "أخضر", "زيتي", "اصفر", "أصفر", "برتقالي", "بمبي",
           "وردي", "موف", "بنفسجي", "بني", "بيج", "رمادي", "رصاصي", "كريمي", "جملي", "نبيتي", "تركواز", "فضي", "ذهبي", "كاكي", "اوف وايت"}
SPLIT = re.compile(r"\s*[/|,،(]\s*|\s+[\-–]\s+")
LAST_WORD = re.compile(r"^(.*\S)\s+(\S+)$")
PULL = 20        # a garment's own size pattern counts fully once it clearly outweighs this many typical units
MAX_OFF, STEP = 50, 5


def size_of(text: str) -> str:
    t = re.sub(r"^(size|مقاس)\s*[:\-]?\s*", "", (text or "").strip(" )"), flags=re.I).strip().upper()
    t = ALIAS.get(t, t)
    if t in LETTERS or t == "One size":
        return t
    return t if re.fullmatch(r"\d{2}(\.5)?", t) and 16 <= float(t) <= 60 else ""


def size_order(s: str):
    if s in LETTERS:
        return (0, LETTERS.index(s), s)
    try:
        return (1, float(s), s)
    except ValueError:
        return (2, 0, s)


def read_name(name: str) -> tuple[str, str, str]:
    """(garment, size, colour) from a product name; size and colour are empty when there are none."""
    parts = [p.strip(" )") for p in SPLIT.split(name or "") if p.strip(" )")]
    size = colour = ""
    while len(parts) > 1:
        last = parts[-1]
        if not size and size_of(last):
            size = size_of(last)
        elif not colour and last.lower() in COLOURS:
            colour = last
        else:
            break
        parts.pop()
    base = " - ".join(parts)
    if not size and (m := LAST_WORD.match(base)) and size_of(m.group(2)):
        base, size = re.sub(r"\s+(size|مقاس)$", "", m.group(1), flags=re.I), size_of(m.group(2))
    return base.strip(), size, colour


def variant_table(products: pd.DataFrame, saved: pd.DataFrame) -> pd.DataFrame:
    """product_id, style, size, colour for every code that has a size or a colour."""
    cols = ["product_id", "style", "size", "colour"]
    got = saved[cols].copy() if saved is not None and not saved.empty else pd.DataFrame(columns=cols)
    got["size"] = [size_of(s) or s for s in got["size"]]
    rest = products[~products.product_id.isin(got.product_id)]
    read = pd.DataFrame([(p, *read_name(d)) for p, d in zip(rest.product_id, rest.description)], columns=cols)
    read = read[read["size"] != ""]
    if not read.empty:
        read = read[read.groupby(read["style"].str.lower())["size"].transform("nunique") >= 2]
    parts = [x for x in (got, read) if not x.empty]
    return pd.concat(parts, ignore_index=True) if parts else got


def split_whole(total: int, weights: dict[str, float]) -> dict[str, int]:
    """Shares a whole number out by weight, so the parts add up exactly."""
    s = sum(weights.values())
    if total <= 0 or s <= 0:
        return {k: 0 for k in weights}
    raw = {k: total * w / s for k, w in weights.items()}
    out = {k: math.floor(v) for k, v in raw.items()}
    for k in sorted(raw, key=lambda k: raw[k] - out[k], reverse=True)[:total - sum(out.values())]:
        out[k] += 1
    return out


def fill_sizes(total: int, have: dict[str, float], share: dict[str, float]) -> dict[str, int]:
    """Gives each piece to the size that would run out first, so the shelf ends up close to what customers buy."""
    out = {z: 0 for z in share}
    want = {z: s for z, s in share.items() if s > 0}
    if not want:
        return out
    for _ in range(max(0, int(total))):
        z = min(want, key=lambda k: (have.get(k, 0) + out[k] + 1) / want[k])
        out[z] += 1
    return out


def season_end(today: date) -> date:
    """Summer clothes should be gone by the end of August, winter clothes by the end of February."""
    ends = [date(y, m, 1) - timedelta(days=1) for y in (today.year, today.year + 1) for m in (3, 9)]
    return min(e for e in ends if (e - today).days >= 14)


def sale_plan(stock: float, weekly: float, price: float, cost: float, weeks_left: float, e: float) -> dict:
    """When to start the sale, and at what discount, to sell the stock by the end of the season.

    Full price for as long as a 30% sale in the remaining weeks still clears everything; if even starting today is too
    late for 30%, a deeper cut now. e is how strongly customers react to price (units x (1-d)^e).
    """
    if stock <= 0:
        return {"advice": "sold_out", "start_in_weeks": None, "discount_pct": 0}
    if weekly <= 0:
        d = MAX_OFF
        advice = "clear"
    elif stock <= weekly * weeks_left:
        return {"advice": "full_price", "start_in_weeks": None, "discount_pct": 0}
    else:
        lift = 0.7 ** e
        wait = (lift * weeks_left - stock / weekly) / (lift - 1)
        if wait >= 1:
            return {"advice": "later", "start_in_weeks": int(wait), "discount_pct": 30, "below_cost": bool(cost > 0 and price * 0.7 < cost)}
        need = 1 - (stock / (weekly * weeks_left)) ** (1 / e)
        d = min(MAX_OFF, max(10, math.ceil(need * 100 / STEP) * STEP))
        advice = "clear" if need * 100 > MAX_OFF else "now"
    return {"advice": advice, "start_in_weeks": 0, "discount_pct": d, "below_cost": bool(cost > 0 and price * (1 - d / 100) < cost)}


def analyse(sales: pd.DataFrame, products: pd.DataFrame, saved: pd.DataFrame, stock: pd.DataFrame, recs: pd.DataFrame,
            elasticity: dict | None = None, today: date | None = None, end: date | None = None,
            seasonal: bool = True) -> dict:
    """The number of pieces is the purchase plan's (order_qty in recs), less what was ordered since; this only decides the
    sizes. Products bought in cases keep the plan's own split. seasonal: clothes and shoes lose value when the season ends; a wicker basket does not, so it gets no sale advice."""
    v = variant_table(products, saved)
    if v.empty:
        return {"styles": [], "curve": [], "summary": None}
    s = sales.copy()
    s["invoice_datetime"] = pd.to_datetime(s.invoice_datetime)
    today = today or s.invoice_datetime.max().date()
    end = end or season_end(today)
    weeks_left = max(1.0, (end - today).days / 7)
    info = products.set_index("product_id")
    v = v[v.product_id.isin(info.index)].copy()
    v["key"] = v["style"].str.strip().str.lower()
    s = s[s.product_id.isin(v.product_id)]
    now = pd.Timestamp(today) + pd.Timedelta(days=1)
    recent = s[s.invoice_datetime >= now - pd.Timedelta(days=28)].groupby("product_id").quantity.sum()
    hand = stock.set_index("product_id") if not stock.empty else pd.DataFrame(columns=["stock_on_hand", "on_order_qty"])
    plan = recs.set_index("product_id") if recs is not None and not recs.empty else pd.DataFrame(columns=["order_qty", "on_order_qty"], dtype=float)
    pick = lambda table, how=0.0: v.product_id.map(table).astype(float).fillna(how)
    v["sold"] = pick(s.groupby("product_id").quantity.sum()).clip(lower=0)
    v["recent"] = pick(recent).clip(lower=0)
    v["hand"], v["coming"] = pick(hand.stock_on_hand), pick(hand.on_order_qty)
    v["plan"], v["then"] = pick(plan.order_qty), pick(plan.on_order_qty)
    v["case"] = pick(info.case_size, 1)
    v["price"], v["cost"] = pick(info.retail_price_egp), pick(info.unit_cost_egp)
    v["category"] = v.product_id.map(info.category).fillna("Uncategorised")
    v["system"] = ["letters" if x in LETTERS else "numbers" if x[:1].isdigit() else "other" for x in v["size"]]

    typical = v[v["size"] != ""].groupby(["category", "system", "size"]).sold.sum()
    styles = []
    for _, g in v.groupby("key"):
        colours = []
        for colour, c in g.groupby("colour"):
            sized = c[c["size"] != ""]
            total = round(max(0.0, float(c.plan.sum() - (c.coming - c["then"]).clip(lower=0).sum())))
            if sized.empty:
                rows = [{"size": "", "sold": c.sold.sum(), "hand": c.hand.sum(), "coming": c.coming.sum(), "order": total, "ids": list(c.product_id)}]
            else:
                by = sized.groupby("size")[["sold", "hand", "coming"]].sum()
                cat, sysm = sized.category.iloc[0], sized.system.mode().iloc[0]
                usual = typical.get((cat, sysm), pd.Series(dtype=float)).reindex(by.index).fillna(0)
                usual = usual / usual.sum() if usual.sum() > 0 else pd.Series(1 / len(by), index=by.index)
                share = (by.sold + PULL * usual) / (by.sold.sum() + PULL)       # its own pattern, steadied by the category's
                order = (fill_sizes(total, (by.hand + by.coming).to_dict(), share.to_dict()) if sized["case"].max() <= 1 and len(sized) == len(c)
                         else (c.plan - (c.coming - c["then"]).clip(lower=0)).clip(lower=0).groupby(c["size"]).sum().round().astype(int).to_dict())
                rows = [{"size": z, **by.loc[z].to_dict(), "order": int(order.get(z, 0)), "ids": list(sized.product_id[sized["size"] == z])}
                        for z in sorted(by.index, key=size_order)]
            gaps = [r["size"] for r in rows if r["size"] and r["hand"] <= 0 and r["sold"] > 0]
            colours.append({"colour": colour, "sizes": [{k: (round(x) if isinstance(x, float) else x) for k, x in r.items()} for r in rows],
                            "order": sum(r["order"] for r in rows), "missing_sizes": gaps if any(r["hand"] > 0 for r in rows) else []})
        colours.sort(key=lambda c: -sum(r["sold"] for r in c["sizes"]))
        units, left, weekly = float(g.sold.sum()), float(g.hand.sum()), float(g.recent.sum()) / 4
        price = float(g.price[g.price > 0].median()) if (g.price > 0).any() else 0.0
        cost = float(g.cost[g.cost > 0].median()) if (g.cost > 0).any() else 0.0
        cat = g.category.iloc[0]
        e = float(((elasticity or {}).get(cat) or {}).get("elasticity", DEFAULT_E))
        e = min(e, -0.5)
        styles.append({"style": g["style"].iloc[0], "category": cat, "sold": round(units), "stock": round(left), "weekly": round(weekly, 1),
                       "sell_through_pct": round(units / (units + left) * 100, 1) if units + left else 0.0,
                       "weeks_to_sell": round(left / weekly, 1) if weekly > 0 else None, "price_egp": round(price, 2), "cost_egp": round(cost, 2),
                       "stock_cost_egp": round(float((g.hand * g.cost).sum()), 2), "order": sum(c["order"] for c in colours),
                       "colours": colours, "sale": sale_plan(left, weekly, price, cost, weeks_left, e) if seasonal else None})
    styles.sort(key=lambda r: (-r["order"], -r["sold"]))
    curve = []
    for (cat, sysm), c in typical.groupby(level=[0, 1]):
        c = c.droplevel([0, 1])
        if c.sum() >= 30 and len(c) >= 2:                  # too few sales say nothing about sizes
            parts = split_whole(100, c.to_dict())
            curve.append({"category": cat, "units": round(float(c.sum())), "sizes": [
                {"size": z, "pct": round(float(c[z] / c.sum() * 100), 1), "of_100": parts[z]} for z in sorted(c.index, key=size_order)]})
    curve.sort(key=lambda c: -c["units"])
    marked = [r for r in styles if r["sale"] and r["sale"]["advice"] in ("now", "clear")]
    return {"today": today.isoformat(), "season_end": end.isoformat(), "weeks_left": round(weeks_left, 1), "seasonal": seasonal,
            "summary": {"styles": len(styles), "units_to_order": sum(r["order"] for r in styles),
                        "broken": sum(any(c["missing_sizes"] for c in r["colours"]) for r in styles),
                        "to_mark_down": len(marked), "cash_in_markdown_egp": round(sum(r["stock_cost_egp"] for r in marked), 2)},
            "curve": curve, "styles": styles}
