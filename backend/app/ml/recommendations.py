"""Recommendation engine (from Notebook 4): one action per product, a purchase plan, and customer offers.

Rules are standard inventory methods fed by the AI forecasts, so every action can be explained:
  * product forecast  = category forecast x the product's share of its category (last 26 weeks)
  * safety stock      = z(ABC class) x weekly std x sqrt(lead time in weeks), capped at lead-time demand
  * reorder point     = lead-time demand + safety stock; order-up-to = demand over lead time + 2 weeks + safety stock
  * order quantity    = order-up-to - (stock + open orders), rounded up to whole cases
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import calendar_eg as cal
from .forecasting import BULK_QTY

ACTIONS = ["Restock – urgent", "Restock", "Promote", "Discount – overstock", "Clear – dead stock", "No action"]
Z = {"A": 1.96, "B": 1.65, "C": 1.28}
DAY = {d: i for i, d in enumerate(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"])}
DEAD_DAYS, OVERSTOCK_WEEKS, RISING_PCT = 90, 17, 15


def next_order_date(today: pd.Timestamp, day_name: str) -> pd.Timestamp:
    return today + pd.Timedelta(days=(DAY[day_name] - today.weekday()) % 7 or 7)


def products_plan(sales, products, suppliers, stock, cat_fc: pd.DataFrame, today, dead_days: int = DEAD_DAYS,
                  overstock_weeks: int = OVERSTOCK_WEEKS) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """
    sales:     invoice_datetime, product_id, category, quantity, line_total_egp
    products:  product_id, description, category, supplier_id, case_size, lead_time_days, unit_cost_egp, wholesale_price_egp
    suppliers: supplier_id, supplier_name, order_day
    stock:     product_id, stock_on_hand, on_order_qty
    cat_fc:    weekly category forecast (index = week_end, columns = categories)
    """
    today = pd.Timestamp(today).normalize()
    h = cat_fc.shape[0]
    s = sales[(sales.quantity < BULK_QTY) & (sales.quantity > 0)].copy()
    s["week"] = cal.week_end(s.invoice_datetime)
    last_week = cat_fc.index[0] - pd.Timedelta(days=7)
    last26 = pd.date_range(end=last_week, periods=26, freq="7D")
    pw = s[s.week.isin(last26)].pivot_table(index="week", columns="product_id", values="quantity", aggfunc="sum").reindex(last26).fillna(0)
    cw = s[s.week.isin(last26)].groupby("category").quantity.sum()

    p = (products.merge(stock[["product_id", "stock_on_hand", "on_order_qty"]], on="product_id", how="left")
         .merge(suppliers[["supplier_id", "supplier_name", "order_day"]], on="supplier_id", how="left"))
    p[["stock_on_hand", "on_order_qty"]] = p[["stock_on_hand", "on_order_qty"]].fillna(0)
    p["supplier_name"] = p.supplier_name.fillna("No supplier set")      # products added from a sales file
    p["order_day"] = p.order_day.fillna("Sunday")
    p["share"] = (p.product_id.map(pw.sum()).fillna(0) / p.category.map(cw)).fillna(0)
    p["weekly_sd"] = p.product_id.map(pw.std()).fillna(0)
    last_sale = sales.groupby("product_id").invoice_datetime.max()
    p["days_since_sale"] = (today - p.product_id.map(last_sale).dt.normalize()).dt.days.fillna(9999)

    fc = cat_fc.reindex(columns=sorted(set(cat_fc.columns) | set(p.category)), fill_value=0)
    F = pd.DataFrame(np.outer(p.share.values, np.ones(h)) * fc[p.category].T.values, index=p.product_id, columns=cat_fc.index)
    dead = (p.days_since_sale > dead_days).values
    F.loc[dead] = 0
    p["fc_4w"], p["fc_13w"] = F.iloc[:, :4].sum(axis=1).values, F.sum(axis=1).values
    p["fc_weekly"] = p.fc_13w / h

    def demand_over(days):
        w = days / 7
        full = int(np.floor(w))
        part = w - full
        out = F.iloc[:, :min(full, h)].sum(axis=1)
        if part > 0 and full < h:
            out = out + F.iloc[:, full] * part
        return out.values

    rev12 = sales[sales.invoice_datetime > today - pd.Timedelta(days=365)].groupby("product_id").line_total_egp.sum()
    rev12 = rev12[rev12 > 0]
    cum = rev12.sort_values(ascending=False).cumsum() / rev12.sum()
    abc = pd.cut(cum, [0, 0.8, 0.95, 1.0], labels=["A", "B", "C"], include_lowest=True)
    p["abc"] = p.product_id.map(abc).astype(object).fillna("C")

    L = p.lead_time_days.values
    cache = {}
    def over(days):
        if days not in cache:
            cache[days] = demand_over(days)
        return cache[days]
    p["lead_time_demand"] = [over(days)[i] for i, days in enumerate(L)]
    p["cover_demand"] = [over(days + 14)[i] for i, days in enumerate(L)]
    p["safety_stock"] = np.minimum(p.abc.map(Z).values * p.weekly_sd.values * np.sqrt(L / 7), p.lead_time_demand.values)
    p.loc[dead, "safety_stock"] = 0
    p["reorder_point"] = p.lead_time_demand + p.safety_stock
    p["order_up_to"] = p.cover_demand + p.safety_stock
    p["position"] = p.stock_on_hand + p.on_order_qty
    need = np.maximum(p.order_up_to - p.position, 0)
    p["order_qty"] = np.where(p.position < p.reorder_point, np.ceil(need / p.case_size) * p.case_size, 0).astype(int)
    p["weeks_of_cover"] = np.where(p.fc_weekly > 0, p.stock_on_hand / p.fc_weekly.replace(0, np.nan), np.inf)
    p["lead_time_weeks"] = p.lead_time_days / 7

    unit_margin = (p.wholesale_price_egp - p.unit_cost_egp).clip(lower=0)
    p["margin_pct"] = (unit_margin / p.wholesale_price_egp * 100).fillna(0)
    last8 = s[s.week.isin(last26[-8:])].groupby("category").quantity.sum()
    growth = ((cat_fc.iloc[:8].sum() / last8 - 1) * 100).replace([np.inf, -np.inf], np.nan).dropna()
    rising = set(growth[growth >= RISING_PCT].index)

    def decide(r):
        if r.stock_on_hand > 0 and r.days_since_sale > dead_days:
            return "Clear – dead stock"
        if r.order_qty > 0:
            return "Restock – urgent" if r.weeks_of_cover < r.lead_time_weeks else "Restock"
        if r.fc_weekly > 0 and r.weeks_of_cover > overstock_weeks:
            return "Discount – overstock"
        if r.category in rising and r.abc in ("A", "B") and min(4, overstock_weeks) <= r.weeks_of_cover <= overstock_weeks:
            return "Promote"
        return "No action"
    p["action"] = p.apply(decide, axis=1)

    excess = np.maximum(p.stock_on_hand - (p.fc_13w + p.safety_stock), 0)
    p["excess_units"] = np.where(p.action == "Clear – dead stock", p.stock_on_hand,
                                 np.where(p.action == "Discount – overstock", excess, 0)).astype(int)
    p["cash_tied_egp"] = (p.excess_units * p.unit_cost_egp).round(2)
    p["order_value_egp"] = (p.order_qty * p.unit_cost_egp).round(2)
    short = np.maximum(p.lead_time_demand - p.position, 0)
    p["lost_units_if_ignored"] = np.where(p.action == "Restock – urgent", np.ceil(short), 0).astype(int)
    p["margin_at_risk_egp"] = (p.lost_units_if_ignored * unit_margin).round(2)
    p["suggested_discount_pct"] = np.select(
        [p.action == "Discount – overstock", p.action == "Clear – dead stock"],
        [np.clip(p.margin_pct - 5, 5, 30).round(0), np.clip(p.margin_pct, 10, 50).round(0)], 0)
    p["discounted_price_egp"] = (p.wholesale_price_egp * (1 - p.suggested_discount_pct / 100)).round(2)

    def reason(r):
        cases = r.order_qty // max(r.case_size, 1)
        if r.action == "Restock – urgent":
            return (f"Only {r.weeks_of_cover:.1f} weeks of stock but the supplier needs {r.lead_time_weeks:.1f} weeks; "
                    f"order {r.order_qty:,} units ({cases} cases) on {r.order_day}.")
        if r.action == "Restock":
            return (f"Stock + open orders ({r.position:,.0f}) below the reorder point ({r.reorder_point:,.0f}); "
                    f"order {r.order_qty:,} units ({cases} cases) on {r.order_day}.")
        if r.action == "Promote":
            return f"{r.category} sales forecast {growth[r.category]:+.0f}% in the next 8 weeks and stock is healthy ({r.weeks_of_cover:.0f} weeks): feature it."
        if r.action == "Discount – overstock":
            cov = "over a year" if r.weeks_of_cover > 52 else f"{r.weeks_of_cover:.0f} weeks"
            return (f"{cov} of stock; {r.excess_units:,} units beyond 13 weeks of demand. "
                    f"Discount {r.suggested_discount_pct:.0f}% (still above cost) or bundle.")
        if r.action == "Clear – dead stock":
            return (f"No sale for {r.days_since_sale:.0f} days; {r.stock_on_hand:,.0f} units (EGP {r.cash_tied_egp:,.0f} at cost). "
                    f"Clearance up to {r.suggested_discount_pct:.0f}%, bundle with best-sellers, or offer to Champions as a lot.")
        return ""
    p["reason"] = p.apply(reason, axis=1)
    p["priority_egp"] = np.select(
        [p.action == "Restock – urgent", p.action == "Restock", p.action.str.startswith(("Discount", "Clear"))],
        [p.margin_at_risk_egp + p.order_value_egp * 0.1, p.order_value_egp * 0.1, p.cash_tied_egp],
        p.fc_13w * unit_margin * 0.1)

    orders = p[p.order_qty > 0]
    plan = orders.groupby(["supplier_id", "supplier_name", "order_day"]).agg(
        products=("product_id", "size"), urgent=("action", lambda a: int((a == "Restock – urgent").sum())),
        units=("order_qty", "sum"), order_value_egp=("order_value_egp", "sum"), lead_time_days=("lead_time_days", "first")).reset_index()
    plan["order_date"] = plan.order_day.map(lambda d: next_order_date(today, d))
    plan["expected_delivery"] = plan.order_date + pd.to_timedelta(plan.lead_time_days, unit="D")
    plan = plan.sort_values("order_date")
    p["weeks_of_cover"] = p.weeks_of_cover.replace(np.inf, np.nan)
    info = {"rising_categories": {c: round(float(growth[c]), 1) for c in sorted(rising)},
            "category_growth_pct": {c: round(float(v), 1) for c, v in growth.items()}}
    return p.sort_values("priority_egp", ascending=False), plan, info


def check_products(p: pd.DataFrame) -> dict:
    """Sanity checks shown on the Admin screen (same as the notebook)."""
    over = p[p.action == "Discount – overstock"]
    return {
        "every product has one action": bool(p.action.isin(ACTIONS).all()),
        "order quantities are whole cases": bool((p.order_qty % p.case_size == 0).all()),
        "orders only for restock actions": bool(((p.order_qty > 0) == p.action.str.startswith("Restock")).all()),
        "no order for dead stock": bool((p.loc[p.action == "Clear – dead stock", "order_qty"] == 0).all()),
        "overstock discount keeps price above cost": bool((over.discounted_price_egp > over.unit_cost_egp).all()),
        "after ordering, position reaches the reorder point": bool(((p.position + p.order_qty) >= p.reorder_point - 1e-9)[p.order_qty > 0].all()),
    }


def customer_offers(segments: pd.DataFrame, products_out: pd.DataFrame) -> pd.DataFrame:
    """Attach up to three products to offer each customer, from their favourite category."""
    offer = products_out[(products_out.stock_on_hand > 0) & products_out.abc.isin(["A", "B"])
                         & products_out.action.isin(["Discount – overstock", "Promote", "No action"])].copy()
    offer["rank"] = offer.action.map({"Discount – overstock": 0, "Promote": 1, "No action": 2})
    offer = offer.sort_values(["category", "rank", "fc_13w"], ascending=[True, True, False])
    top = offer.groupby("category").apply(lambda d: "; ".join(d.description.head(3).str.title()), include_groups=False).to_dict()
    out = segments.copy()
    out["suggested_products"] = out.favourite_category.map(top).fillna("")
    return out
