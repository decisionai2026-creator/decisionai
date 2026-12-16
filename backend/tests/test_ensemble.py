"""The forecasting recipe: Prophet + XGBoost average for categories, coherent store total, product shares."""
import numpy as np
import pandas as pd

from app.ml import calendar_eg as cal
from app.ml import forecasting as F
from app.ml import model_select as ms


def _data(weeks=70, seed=1):
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2024-01-05", periods=weeks, freq="7D")
    y_cat = pd.DataFrame({c: np.clip(base + 10 * np.sin(np.arange(weeks) / 8) + rng.normal(0, 5, weeks), 0, None)
                          for c, base in (("Kitchen", 120), ("Toys", 60), ("Decor", 40))}, index=idx)
    y_prod = pd.DataFrame({"P1": y_cat.Kitchen * 0.3, "P2": y_cat.Toys * 0.5}, index=idx)
    prod_cat = {"P1": "Kitchen", "P2": "Toys"}
    horizon = pd.date_range(idx[-1] + pd.Timedelta(days=7), periods=13, freq="7D")
    feats = cal.weekly_features(idx[0] - pd.Timedelta(days=6), horizon[-1])
    return y_cat, y_prod, prod_cat, horizon, feats


def test_store_total_is_the_sum_of_the_categories():
    y_cat, y_prod, prod_cat, horizon, feats = _data()
    out = F.ensemble_forecast(y_cat, y_prod, horizon, feats, lambda s: prod_cat.get(s, s))
    assert list(out["cat"].columns) == list(y_cat.columns) and len(out["cat"]) == 13
    assert np.allclose(out["tot"]["Store total"].values, out["cat"].sum(axis=1).values)
    assert (out["cat"].values >= 0).all() and (out["prod"].values >= 0).all()
    assert list(out["prod"].columns) == ["P1", "P2"]
    # a steady series is forecast near its level, not wildly off
    assert abs(out["cat"]["Kitchen"].mean() - y_cat.Kitchen.iloc[-26:].mean()) < 40
    assert len(out["Categories"]) <= 60 and len(out["Top products"]) <= 60


def test_candidates_cover_the_benchmark():
    y_cat, _, _, horizon, feats = _data(weeks=80)
    c = ms.candidates(feats, lambda s: s)
    assert {"ma8", "snaive", "prophet", "prophet_mult", "xgb_C"} <= set(c)
    sn = ms.seasonal_naive(y_cat, horizon)
    assert sn.shape == (13, 3) and (sn.values >= 0).all()
    assert ms.wape([10, 10], [5, 15]) == 50.0


def test_guard_falls_back_only_when_clearly_worse():
    bt = [{"level": "Categories", "wape": 30.0, "baseline_wape": 29.0}, {"level": "Top products", "wape": 90.0, "baseline_wape": 70.0}]
    assert F.guard(bt) == {"Top products"}
    y_cat, y_prod, prod_cat, horizon, feats = _data()
    res = F.ensemble_forecast(y_cat, y_prod, horizon, feats, lambda s: prod_cat.get(s, s))
    g = F.apply_guard(dict(res), {"Store total"}, y_cat, y_prod, horizon)
    assert np.allclose(g["tot"]["Store total"].values, g["cat"].sum(axis=1).values)          # still coherent
    assert np.allclose(g["tot"]["Store total"].values, F.moving_average(y_cat, horizon).sum(axis=1).values)


def test_tsb_handles_burst_sellers():
    idx = pd.date_range("2025-01-03", periods=30, freq="7D")
    y = pd.DataFrame({"burst": [0, 0, 6, 0, 0, 0, 5, 0, 0, 7] * 3, "none": [0] * 30}, index=idx)
    out = ms.tsb(y, pd.date_range("2025-08-01", periods=4, freq="7D"))
    assert 0.5 < out["burst"].iloc[0] < 4 and (out["none"] == 0).all()
