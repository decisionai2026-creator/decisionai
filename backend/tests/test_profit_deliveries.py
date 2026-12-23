"""Real profit, refused deliveries and the courier's file."""
import pandas as pd
import pytest

from app.ml.cleaning import CleaningError
from app.services.deliveries import analyse, read_file, read_status, template
from app.services.profit import calculate

T = pd.Timestamp("2026-12-10")


def _row(inv, pid, qty, price, channel="Website", pay="Cash on delivery", cost=None, days=0):
    return {"invoice_id": inv, "product_id": pid, "quantity": qty, "line_total_egp": qty * price, "unit_cost_egp": cost or 0, "channel": channel,
            "payment_method": pay, "invoice_datetime": T - pd.Timedelta(days=days)}


PRODUCTS = pd.DataFrame([{"product_id": "A", "description": "Shirt", "unit_cost_egp": 200.0}, {"product_id": "B", "description": "Socks", "unit_cost_egp": 30.0},
                         {"product_id": "C", "description": "Belt", "unit_cost_egp": 0.0}])
COSTS = {"shipping_per_order": 60, "return_shipping": 40, "packaging_per_order": 10, "cod_fee_pct": 1, "payment_fee_pct": 3, "ads_per_month": 300, "fixed_per_month": 3000}
NONE = pd.DataFrame()


def test_every_cost_is_taken_once():
    s = pd.DataFrame([_row("1", "A", 1, 500, days=29), _row("2", "B", 1, 50), _row("3", "A", 1, 500, "Showroom", "Cash"), _row("1", "A", -1, 500, days=1), _row("4", "C", 1, 100, "Showroom", "Cash")])
    extra = pd.DataFrame([{"line_type": "shipping", "line_total_egp": 50, "invoice_datetime": T}, {"line_type": "discount", "line_total_egp": -20, "invoice_datetime": T}])
    d = pd.DataFrame([{"order_id": "9", "status": "refused", "order_date": T, "items": [["A", 1]]}])
    r = calculate(s, PRODUCTS, extra, d, COSTS, 90)
    st = {x["key"]: x["egp"] for x in r["steps"]}
    assert r["days_covered"] == 30                                                              # a month of data pays a month of rent
    assert st == {"sales": 1150, "shipping_charged": 50, "discounts": -20, "returns": -500, "goods": -230, "shipping": -120, "packaging": -20,
                  "fees": -5.5, "refused": -110, "ads": -300, "fixed": -3000}
    assert r["profit_egp"] == round(sum(st.values()), 2)
    socks = next(x for x in r["worst"] if x["product_id"] == "B")
    assert socks["looks_fine"] and socks["profit_egp"] == pytest.approx(50 - 30 - 60 - 10 - 0.5 - 300 * 50 / 550, abs=0.02)      # 20 pounds of margin, but a loss
    assert r["no_cost"]["products"] == 1 and "C" not in {x["product_id"] for x in r["best"] + r["worst"]}


def test_without_costs_it_is_the_plain_margin():
    r = calculate(pd.DataFrame([_row("1", "A", 2, 500)]), PRODUCTS, NONE, NONE, {}, 30)
    assert r["profit_egp"] == 600 and not r["costs_set"] and r["losing"] == 0


def test_the_cost_at_the_time_of_sale_is_used():
    r = calculate(pd.DataFrame([_row("1", "A", 1, 500, cost=150)]), PRODUCTS, NONE, NONE, {}, 30)
    assert r["profit_egp"] == 350


@pytest.mark.parametrize("text,want", [("Returned to business", "refused"), ("تم التسليم", "delivered"), ("مرتجع", "refused"), ("Cancelled", "dropped"),
                                       ("Not Delivered", "refused"), ("Out for delivery", None), ("", None)])
def test_courier_words(text, want):
    assert read_status(text) == want


def test_courier_file_in_arabic():
    f = "رقم الطلب,التاريخ,الحالة,المبلغ,المحافظة,اسم العميل,الهاتف\n#1001,2026-12-01,تم التسليم,650,القاهرة,Test Person,000\n1002,2026-12-02,مرتجع,420,الجيزة,Test Person,000\n1003,2026-12-03,في الطريق,300,الجيزة,,\n"
    rows, rep = read_file(f.encode(), "b.csv")
    assert [(r["order_id"], r["status"], r["value_egp"], r["governorate"]) for r in rows] == [
        ("1001", "delivered", 650, "Cairo"), ("1002", "refused", 420, "Giza"), ("1003", "pending", 300, "Giza")]
    assert rep["unknown_statuses"] == ["في الطريق"] and "Test Person" not in str(rows)
    assert len(read_file(template().encode(), "t.csv")[0]) == 2
    with pytest.raises(CleaningError, match="delivery status"):
        read_file(b"order,date\n1,2026-12-01\n", "x.csv")


def _deliveries():
    rows = []
    for k in range(200):
        area = "Cairo" if k < 100 else "Qena"
        bad = k % 10 == 0 if area == "Cairo" else k % 10 < 4
        rows.append({"order_id": str(k), "order_date": T, "status": "refused" if bad else "delivered", "cod": True, "value_egp": 500, "governorate": area,
                     "customer_id": "", "items": [["A", 1]]})
    for oid, area, cust in (("w1", "Cairo", ""), ("w2", "Qena", ""), ("w3", "Cairo", "bad")):
        rows.append({"order_id": oid, "order_date": T, "status": "pending", "cod": True, "value_egp": 400, "governorate": area, "customer_id": cust, "items": []})
    rows += [{"order_id": f"b{k}", "order_date": T, "status": "refused", "cod": True, "value_egp": 500, "governorate": "", "customer_id": "bad", "items": []} for k in range(3)]
    return pd.DataFrame(rows)


def test_refusals_and_who_to_call():
    r = analyse(_deliveries(), {"A": "Shirt"}, {"shipping_per_order": 60, "return_shipping": 40})
    assert (r["finished"], r["refused"], r["waiting"], r["cost_egp"]) == (203, 53, 3, 5300)
    assert r["areas"][0] == {"name": "Qena", "orders": 100, "refused": 40, "rate_pct": 40.0, "cost_egp": 4000}
    risk = {c["order_id"]: c for c in r["calls"]}
    assert risk["w3"]["risk_pct"] > risk["w1"]["risk_pct"] and risk["w2"]["risk_pct"] > risk["w1"]["risk_pct"]
    assert risk["w3"]["why"] == ["customer"] and risk["w2"]["why"] == ["area"] and risk["w1"]["why"] == []


def test_too_few_deliveries_give_no_guess():
    d = _deliveries().iloc[[0, 1, 2, 200]]
    r = analyse(d, {}, {})
    assert not r["enough"] and r["calls"] == [] and r["areas"] == [] and analyse(NONE, {}, {}) == {"orders": 0}
