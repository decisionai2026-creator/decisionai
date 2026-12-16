"""Runs the four AI steps in order, the same way the notebooks did, on whatever data the store has."""
from __future__ import annotations

import time
from dataclasses import dataclass

import pandas as pd

from . import calendar_eg as cal
from .forecasting import ForecastResult, forecast
from .recommendations import check_products, customer_offers, products_plan
from .segmentation import segment


@dataclass
class PipelineResult:
    today: pd.Timestamp
    forecast: ForecastResult
    products: pd.DataFrame
    purchase_plan: pd.DataFrame
    customers: pd.DataFrame
    info: dict
    checks: dict
    seconds: dict


def run_pipeline(sales, products, suppliers, stock, today=None, run_backtest: bool = True,
                 business_type: str | None = None) -> PipelineResult:
    """business_type sets the trade rules (when stock counts as dead or overstocked, which seasons matter)."""
    from ..services.business_impact import rules_for
    rules = rules_for(business_type)
    t0 = time.time()
    sales = sales.copy()
    sales["invoice_datetime"] = pd.to_datetime(sales.invoice_datetime)
    if "category" not in sales:
        sales = sales.merge(products[["product_id", "category"]], on="product_id", how="left")
    today = pd.Timestamp(today).normalize() if today is not None else sales.invoice_datetime.max().normalize()
    sec = {}
    fc = forecast(sales, run_backtest=run_backtest)
    sec["forecasting"] = round(time.time() - t0, 1)
    t1 = time.time()
    seg = segment(sales, today)
    sec["segmentation"] = round(time.time() - t1, 1)
    t2 = time.time()
    prod, plan, info = products_plan(sales, products, suppliers, stock, fc.categories, today,
                                     dead_days=rules["dead_days"], overstock_weeks=rules["overstock_weeks"])
    info["rules"] = rules
    cust = customer_offers(seg, prod)
    sec["recommendations"] = round(time.time() - t2, 1)
    info["upcoming_events"] = cal.upcoming_events(today)
    return PipelineResult(today=today, forecast=fc, products=prod, purchase_plan=plan, customers=cust, info=info,
                          checks=check_products(prod), seconds=sec)
