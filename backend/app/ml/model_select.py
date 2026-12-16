"""Candidate forecasting models, compared by scripts/benchmark_models.py.

The benchmark also tried choosing a model per shop on back-tests inside the training data; with two years of weekly
data that choice was too noisy and lost to a fixed average of Prophet and XGBoost-C, which is what production uses
(ml/forecasting.py: ensemble_forecast).

Candidates
  ma8          8-week moving average (the baseline every model must beat)
  snaive       same week last year, scaled to this year's level
  tsb          Teunter-Syntetos-Babai, for products that sell in bursts
  prophet      Prophet with Egyptian calendar regressors (ridge regression when Prophet is not installed)
  prophet_mult Prophet with multiplicative event effects (an Eid lifts a big category more than a small one)
  xgb_<k>      XGBoost pooled across the series, one candidate per setting in XGB_GRID
  (the benchmark adds: sum of category forecasts for the total, category share for products, and averages)
"""
from __future__ import annotations

import logging
import warnings
from typing import Callable

import numpy as np
import pandas as pd

from . import calendar_eg as cal

log = logging.getLogger(__name__)
SEED = 42
H = 13

XGB_GRID = {
    "A": dict(n_estimators=400, learning_rate=0.03, max_depth=4, min_child_weight=3),
    "B": dict(n_estimators=300, learning_rate=0.03, max_depth=3, min_child_weight=5, reg_lambda=5),
    "C": dict(n_estimators=200, learning_rate=0.05, max_depth=2, min_child_weight=10, reg_lambda=10),
    "D": dict(n_estimators=600, learning_rate=0.02, max_depth=3, min_child_weight=5, subsample=0.7),
    "E": dict(n_estimators=800, learning_rate=0.01, max_depth=5, min_child_weight=2, subsample=0.8, colsample_bytree=0.6),
    "F": dict(n_estimators=300, learning_rate=0.05, max_depth=3, min_child_weight=8, reg_lambda=20, reg_alpha=1),
}

Forecaster = Callable[[pd.DataFrame, pd.DatetimeIndex], pd.DataFrame]


def wape(actual, pred) -> float:
    a, p = np.asarray(actual, float), np.asarray(pred, float)
    return float(np.abs(p - a).sum() / max(a.sum(), 1e-9) * 100)


# ------------------------------------------------------------------------------------------------ candidates
def moving_average(y: pd.DataFrame, horizon, window: int = 8) -> pd.DataFrame:
    return pd.DataFrame({c: y[c].iloc[-window:].mean() for c in y}, index=horizon)


def seasonal_naive(y: pd.DataFrame, horizon) -> pd.DataFrame:
    """Same week last year x (last 8 weeks / the same 8 weeks a year before). Moving average without a year of history."""
    out = {}
    for c in y:
        s = y[c]
        if len(s) < 60:
            out[c] = np.repeat(s.iloc[-8:].mean(), len(horizon))
            continue
        recent, year_ago = s.iloc[-8:].mean(), s.iloc[-60:-52].mean()
        ratio = float(np.clip(recent / year_ago, 0.5, 2.0)) if year_ago > 0 else 1.0
        vals = []
        for w in horizon:
            ly = w - pd.Timedelta(weeks=52)
            v = s.get(ly)
            if v is None:                         # a week inside the horizon a year ago is beyond the data: use the nearest
                v = s.iloc[np.argmin(np.abs((s.index - ly).days))]
            vals.append(v * ratio)
        out[c] = np.array(vals, float)
    return pd.DataFrame(out, index=horizon)


def tsb(y: pd.DataFrame, horizon, alpha: float = 0.1, beta: float = 0.1) -> pd.DataFrame:
    """Teunter-Syntetos-Babai: smooths how often a product sells and how much when it does. Made for products that
    sell in bursts with empty weeks between; for steady sellers it behaves like exponential smoothing."""
    out = {}
    for c in y:
        v = y[c].values.astype(float)
        nz = v[v > 0]
        if len(nz) == 0:
            out[c] = np.zeros(len(horizon))
            continue
        prob, size = (v > 0).mean(), nz.mean()
        for x in v:
            prob += beta * ((x > 0) - prob)
            if x > 0:
                size += alpha * (x - size)
        out[c] = np.repeat(prob * size, len(horizon))
    return pd.DataFrame(out, index=horizon)


def prophet(y: pd.DataFrame, horizon, feats, cat_of, mode: str = "additive") -> tuple[pd.DataFrame, str]:
    try:
        from prophet import Prophet
        logging.getLogger("cmdstanpy").setLevel(logging.WARNING)
        name = "Prophet" if mode == "additive" else "Prophet (multiplicative events)"
    except ImportError:          # pragma: no cover - depends on the environment
        Prophet, name = None, "Ridge (Prophet not installed)"
    out = {}
    for s in y:
        xtr = cal.series_features(feats, y.index, cat_of(s))
        regs = [c for c in xtr.columns if xtr[c].std() > 0]
        xfu = cal.series_features(feats, horizon, cat_of(s))
        if Prophet is not None:
            df = xtr[regs].reset_index(names="ds")
            df["y"] = y[s].values
            m = Prophet(growth="linear", yearly_seasonality=False, weekly_seasonality=False, daily_seasonality=False,
                        changepoint_prior_scale=0.05, uncertainty_samples=0)
            for r in regs:
                m.add_regressor(r, mode=mode)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                m.fit(df)
            pred = m.predict(xfu[regs].reset_index(names="ds"))["yhat"].values
        else:
            from sklearn.linear_model import Ridge
            t = np.arange(len(y) + len(horizon)) / 52
            a = np.column_stack([xtr[regs].values, t[: len(y)]])
            b = np.column_stack([xfu[regs].values, t[len(y):]])
            target = np.log1p(y[s].values) if mode == "multiplicative" else y[s].values
            pred = Ridge(alpha=1.0).fit(a, target).predict(b)
            pred = np.expm1(pred) if mode == "multiplicative" else pred
        out[s] = np.clip(pred, 0, None)
    return pd.DataFrame(out, index=horizon), name


def regressor(params):
    try:
        from xgboost import XGBRegressor
        return XGBRegressor(**{"subsample": 0.8, "colsample_bytree": 0.8, **params}, random_state=SEED, n_jobs=2), "XGBoost"
    except ImportError:          # pragma: no cover
        from sklearn.ensemble import HistGradientBoostingRegressor
        return (HistGradientBoostingRegressor(max_depth=params.get("max_depth", 3), learning_rate=params.get("learning_rate", 0.05),
                                              max_iter=params.get("n_estimators", 300), random_state=SEED),
                "Gradient boosting (XGBoost not installed)")


def _xgb_frame(y: pd.DataFrame, scale: pd.Series, feats: pd.DataFrame, cat_of) -> pd.DataFrame:
    parts = []
    for i, s in enumerate(y.columns):
        v = y[s] / scale[s]
        d = cal.series_features(feats, y.index, cat_of(s))
        d["series_id"] = i
        d["trend"] = np.arange(len(y)) / 52
        d["lag52"] = v.shift(52)
        d["lag13_mean8"] = v.shift(13).rolling(8).mean()
        d["lag13_mean26"] = v.shift(13).rolling(26).mean()
        d["lag52_mean4"] = v.shift(50).rolling(5).mean()          # the year-ago weeks around this one
        d["target"] = v
        parts.append(d)
    f = pd.concat(parts)
    return pd.concat([f, pd.get_dummies(f.series_id, prefix="s", dtype=int)], axis=1)


def xgb(y: pd.DataFrame, horizon, feats, cat_of, params) -> tuple[pd.DataFrame, str]:
    scale = y.mean().replace(0, 1)
    y_all = y.reindex(y.index.append(pd.DatetimeIndex(horizon)))
    f = _xgb_frame(y_all, scale, feats, cat_of)
    cols = [c for c in f.columns if c not in ("target", "series_id")]
    train = f[f.index.isin(y.index) & f.target.notna() & f.lag13_mean8.notna()]
    model, name = regressor(params)
    model.fit(train[cols], train.target)
    test = f[f.index.isin(horizon)]
    pred = np.clip(model.predict(test[cols]), 0, None)
    sid = test.series_id.values
    return pd.DataFrame({s: pred[sid == i] * scale[s] for i, s in enumerate(y.columns)}, index=horizon), name


def candidates(feats, cat_of, prophet_ok: bool = True) -> dict[str, Forecaster]:
    c: dict[str, Forecaster] = {"ma8": moving_average, "snaive": seasonal_naive, "tsb": tsb}
    if prophet_ok:
        c["prophet"] = lambda y, h: prophet(y, h, feats, cat_of)[0]
        c["prophet_mult"] = lambda y, h: prophet(y, h, feats, cat_of, "multiplicative")[0]
    for k, p in XGB_GRID.items():
        c[f"xgb_{k}"] = lambda y, h, p=p: xgb(y, h, feats, cat_of, p)[0]
    return c
