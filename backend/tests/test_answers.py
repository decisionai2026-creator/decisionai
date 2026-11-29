"""The assistant's built-in answers pick the right topic, in the language of the question."""
import pytest

from app.services.answers import _rule_answer, is_arabic

CTX = {
    "kpis": {"period_label": "Jan–Nov 2025", "sales_ytd_egp": 123_406_094, "sales_growth_pct": 22.3, "units_growth_pct": 12.8,
             "gross_margin_pct": 30.6, "stock_value_egp": 12_649_757, "dead_stock_share_pct": 34.3},
    "actions": {"Promote": {"products": 149}, "Discount – overstock": {"products": 307, "cash_tied_egp": 1_030_000},
                "Clear – dead stock": {"products": 1753, "cash_tied_egp": 4_340_000}},
    "purchase_plan": [{"supplier": "Alex Home Decor Import", "order_date": "2025-12-01", "products": 289, "urgent": 234, "order_value_egp": 1_572_314}],
    "restock_urgent_top": [{"name": "Antique Silver Tea Glass", "reason": "Only 4.3 weeks of stock."}],
    "discount_top": [{"name": "Green Fern Notebook", "discount_pct": 20}], "dead_stock_top": [],
    "promote_top": [{"name": "Lunch Bag Vintage Doily"}],
    "rising_categories_pct": {"Kitchen and dining": 42.7}, "upcoming_events": [{"event": "Pre-Ramadan", "start": "2026-01-20"}],
    "segments": {"Champions": 45, "Loyal customers": 152, "New & occasional": 130, "At risk": 205, "Lost": 146},
    "high_value_lapsed_customers": [{"customer_id": "13902"}, {"customer_id": "14828"}, {"customer_id": "12377"}],
    "model_accuracy": [{"level": "Categories", "model": "Prophet", "wape": 33.0, "baseline_wape": 39.0}],
}

CASES = [
    ("What should I order this week?", "Purchase plan"), ("أطلب إيه الأسبوع ده؟", "Purchase plan"),
    ("Which products need a discount?", "overstock"), ("المخزون الراكد كام؟", "dead stock"),
    ("Who should I call today?", "Customer segments"), ("Which customers stopped buying?", "Customer segments"),
    ("How many champions do I have?", "Customer segments"), ("Which products should I promote?", "promote"),
    ("إيه المنتجات اللي أروّج لها؟", "promote"), ("How accurate is the forecast?", "back-test"),
    ("التوقع دقيق قد إيه؟", "back-test"), ("Is the store growing?", "Sales history"),
    ("Which categories grow before Ramadan?", "category forecast"), ("الموسم الجاي إيه؟", "category forecast"),
]


@pytest.mark.parametrize("question,source", CASES)
def test_topic_and_language(question, source):
    answer, src = _rule_answer(question, CTX)
    assert source in src
    assert is_arabic(answer) == is_arabic(question)


def test_accuracy_answer_quotes_the_back_test():
    answer, _ = _rule_answer("How accurate is the forecast?", CTX)
    assert "33.0%" in answer and "39.0%" in answer
