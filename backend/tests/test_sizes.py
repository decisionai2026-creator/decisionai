"""Sizes, colours and the end-of-season sale."""
from datetime import date

import pandas as pd
import pytest

from app.services.sizes import analyse, read_name, sale_plan, season_end, size_order, split_whole, variant_table


@pytest.mark.parametrize("name,want", [
    ("Linen Shirt - Black / L", ("Linen Shirt", "L", "Black")), ("Linen Shirt (2XL)", ("Linen Shirt", "XXL", "")),
    ("قميص كتان - أسود - مقاس L", ("قميص كتان", "L", "أسود")), ("Slim Jeans 32", ("Slim Jeans", "32", "")),
    ("Dress مقاس M", ("Dress", "M", "")), ("T-Shirt White XL", ("T-Shirt White", "XL", "")), ("House Shape Pencil", ("House Shape Pencil", "", ""))])
def test_sizes_in_names(name, want):
    assert read_name(name) == want


def _products(rows):
    return pd.DataFrame([{"product_id": p, "description": d, "category": "Shirts", "retail_price_egp": 500.0, "unit_cost_egp": 200.0, "case_size": 1}
                         for p, d in rows])


NONE = pd.DataFrame()


def test_a_single_product_with_a_letter_is_not_a_size():
    p = _products([("1", "Vitamin C"), ("2", "Battery Pack M"), ("3", "Lamp 40"), ("4", "Polo - S"), ("5", "Polo - M")])
    assert set(variant_table(p, NONE).product_id) == {"4", "5"}


def test_order_and_split():
    assert sorted(["XL", "42", "S", "M", "38"], key=size_order) == ["S", "M", "XL", "38", "42"]
    assert split_whole(10, {"S": 1, "M": 1, "L": 1}) == {"S": 4, "M": 3, "L": 3}
    assert split_whole(0, {"S": 1}) == {"S": 0} and season_end(date(2026, 12, 1)) == date(2027, 2, 28)
    assert season_end(date(2027, 2, 20)) == date(2027, 8, 31)


def test_when_to_start_the_sale():
    assert sale_plan(40, 10, 500, 200, 8, -1.5)["advice"] == "full_price"                      # sells out by itself
    later = sale_plan(95, 10, 500, 200, 8, -1.5)
    assert later["advice"] == "later" and later["discount_pct"] == 30
    w, lift = later["start_in_weeks"], 0.7 ** -1.5
    assert 10 * w + 10 * lift * (8 - w) >= 95 > 10 * (w + 1) + 10 * lift * (8 - w - 1)          # as late as possible, and it still clears
    now = sale_plan(170, 10, 500, 200, 8, -1.5)
    assert now["advice"] == "now" and 10 * 8 * (1 - now["discount_pct"] / 100) ** -1.5 >= 170 and now["discount_pct"] % 5 == 0
    assert sale_plan(5000, 10, 500, 300, 8, -1.5) == {"advice": "clear", "start_in_weeks": 0, "discount_pct": 50, "below_cost": True}
    assert sale_plan(20, 0, 500, 200, 8, -1.5)["advice"] == "clear" and sale_plan(0, 5, 500, 200, 8, -1.5)["advice"] == "sold_out"


def test_sizes_to_buy():
    p = _products([("S", "Polo - Black / S"), ("M", "Polo - Black / M"), ("L", "Polo - Black / L"), ("X", "Mug")])
    d = pd.Timestamp("2026-11-20")
    sales = pd.DataFrame([{"product_id": k, "quantity": q, "invoice_datetime": d} for k, q in (("S", 20), ("M", 60), ("L", 40), ("X", 9))])
    stock = pd.DataFrame([{"product_id": "S", "stock_on_hand": 30, "on_order_qty": 0}, {"product_id": "M", "stock_on_hand": 0, "on_order_qty": 0},
                          {"product_id": "L", "stock_on_hand": 10, "on_order_qty": 5}])
    recs = pd.DataFrame([{"product_id": k, "order_qty": q, "on_order_qty": o} for k, q, o in (("S", 10, 0), ("M", 40, 0), ("L", 10, 5), ("X", 4, 0))])   # the plan wants 60 polos
    r = analyse(sales, p, NONE, stock, recs, None, date(2026, 11, 30))
    s = r["styles"][0]
    got = {z["size"]: z["order"] for z in s["colours"][0]["sizes"]}
    assert len(r["styles"]) == 1 and s["style"] == "Polo" and s["colours"][0]["colour"] == "Black"
    assert got == {"S": 0, "M": 45, "L": 15}      # 60 pieces: S already has too many, so M and L end at 45 and 30, the 3:2 they sell in
    assert s["colours"][0]["missing_sizes"] == ["M"] and r["summary"]["units_to_order"] == 60 and r["summary"]["broken"] == 1
    assert [z["of_100"] for z in r["curve"][0]["sizes"]] == [17, 50, 33]


def test_pieces_ordered_since_the_plan_are_not_asked_for_again():
    p = _products([("S", "Polo / S"), ("M", "Polo / M")])
    sales = pd.DataFrame([{"product_id": k, "quantity": 50, "invoice_datetime": pd.Timestamp("2026-11-20")} for k in "SM"])
    recs = pd.DataFrame([{"product_id": k, "order_qty": 20, "on_order_qty": 0} for k in "SM"])
    stock = pd.DataFrame([{"product_id": k, "stock_on_hand": 0, "on_order_qty": 20} for k in "SM"])
    assert analyse(sales, p, NONE, stock, recs, None, date(2026, 11, 30))["summary"]["units_to_order"] == 0


def test_shop_without_sizes():
    p = _products([("X", "Mug")])
    s = pd.DataFrame([{"product_id": "X", "quantity": 1, "invoice_datetime": pd.Timestamp("2026-11-20")}])
    assert analyse(s, p, NONE, NONE, NONE)["styles"] == []
