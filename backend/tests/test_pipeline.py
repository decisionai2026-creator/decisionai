"""End-to-end run of the four AI steps on the Decisionai v2 dataset."""
import pandas as pd
import pytest

from app.ml.pipeline import run_pipeline
from app.ml.recommendations import ACTIONS
from tests.conftest import read_dataset_csv


@pytest.fixture(scope="module")
def result():
    sales = read_dataset_csv("sales_transactions", dtype={"invoice_id": str, "product_id": str, "customer_id": str},
                             parse_dates=["invoice_datetime"])
    products = read_dataset_csv("products", dtype={"product_id": str})
    suppliers = read_dataset_csv("suppliers")
    stock = read_dataset_csv("inventory_snapshot", dtype={"product_id": str})
    return run_pipeline(sales, products, suppliers, stock, today="2025-11-30")


def test_forecast_shape(result):
    fc = result.forecast
    assert fc.categories.shape == (13, 12)
    assert fc.weeks[0] == pd.Timestamp("2025-12-05")
    assert (fc.categories.values >= 0).all()
    assert {b["level"] for b in fc.backtest} == {"Categories", "Store total", "Top products"}


def test_category_model_beats_baseline(result):
    cat = next(b for b in result.forecast.backtest if b["level"] == "Categories")
    assert cat["wape"] < cat["baseline_wape"]


def test_every_product_has_an_action_and_checks_pass(result):
    p = result.products
    assert p.action.isin(ACTIONS).all()
    assert all(result.checks.values()), result.checks
    counts = p.action.value_counts()
    for a in ACTIONS:
        assert counts.get(a, 0) > 0, a


def test_purchase_plan_and_customers(result):
    assert result.purchase_plan.order_value_egp.sum() > 1_000_000
    assert set(result.customers.segment) == {"Champions", "Loyal customers", "New & occasional", "At risk", "Lost"}
    assert result.customers.alert_high_value_lapsed.sum() >= 1
