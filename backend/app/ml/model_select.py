"""Automatic model selection for the weekly forecasts.

For each level (categories, store total, top products) a set of candidate models is scored on rolling back-tests
inside the training data only (the last 13-week windows before the forecast point), never on the weeks being
forecast. The best candidate, or the average of the best few when that scores better, is then refitted on all the
data. So every shop gets the model that works best on its own sales, and a weaker model is never kept just because
it was the default.

Candidates
  ma8          8-week moving average (the baseline every model must beat)
  snaive       same week last year, scaled to this year's level
  prophet      Prophet with Egyptian calendar regressors (ridge regression when Prophet is not installed)
  prophet_mult Prophet with multiplicative event effects (an Eid lifts a big category more than a small one)
  xgb_<k>      XGBoost pooled across the series, one candidate per setting in XGB_GRID
  sum:<m>      store total = sum of the category forecasts of model m (bottom-up)
  share:<m>    product = its category's forecast from model m x the product's share of the category (last 26 weeks)
  avg(<a>+<b>) average of the best candidates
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
    c: dict[str, Forecaster] = {"ma8": moving_average, "snaive": seasonal_naive}
    if prophet_ok:
        c["prophet"] = lambda y, h: prophet(y, h, feats, cat_of)[0]
        c["prophet_mult"] = lambda y, h: prophet(y, h, feats, cat_of, "multiplicative")[0]
    for k, p in XGB_GRID.items():
        c[f"xgb_{k}"] = lambda y, h, p=p: xgb(y, h, feats, cat_of, p)[0]
    return c


# ------------------------------------------------------------------------------------------------ selection
def folds(n: int, n_folds: int = 2, h: int = H, min_train: int = 39) -> list[int]:
    """End positions (exclusive) of the training part for each inner fold, most recent last."""
    ends = [n - h * k for k in range(n_folds, 0, -1)]
    return [e for e in ends if e >= min_train]


def backtest(y: pd.DataFrame, cands: dict[str, Forecaster], ends: list[int], h: int = H) -> dict[str, list[pd.DataFrame]]:
    """Predictions of every candidate for every inner fold."""
    out: dict[str, list[pd.DataFrame]] = {}
    for name, fn in cands.items():
        try:
            out[name] = [fn(y.iloc[:e], y.index[e:e + h]) for e in ends]
        except Exception:  # noqa: BLE001 - a candidate that fails on this data is simply left out
            log.warning("candidate %s failed", name, exc_info=True)
    return out


def score(y: pd.DataFrame, preds: dict[str, list[pd.DataFrame]], ends: list[int], h: int = H) -> dict[str, float]:
    act = [y.iloc[e:e + h] for e in ends]
    return {n: float(np.mean([wape(a.values, p[a.columns].values) for a, p in zip(act, ps)])) for n, ps in preds.items()}


def add_ensembles(preds: dict[str, list[pd.DataFrame]], scores: dict[str, float], top: int = 4) -> None:
    """Averages of the 2, 3 and 4 best candidates, scored like the others."""
    best = sorted(scores, key=scores.get)[:top]
    for k in range(2, len(best) + 1):
        names = best[:k]
        preds[f"avg({'+'.join(names)})"] = [sum(preds[n][i] for n in names) / k for i in range(len(preds[names[0]]))]


def choose(y: pd.DataFrame, preds: dict[str, list[pd.DataFrame]], ends: list[int]) -> tuple[str, dict[str, float]]:
    scores = score(y, preds, ends)
    add_ensembles(preds, scores)
    scores = score(y, preds, ends)
    return min(scores, key=scores.get), scores


def members(name: str) -> list[str]:
    return name[4:-1].split("+") if name.startswith("avg(") else [name]


def predict(name: str, y: pd.DataFrame, horizon, cands: dict[str, Forecaster],
            derived: dict[str, Callable[[str], pd.DataFrame]] | None = None) -> pd.DataFrame:
    """Refit the chosen candidate (or each member of an average) on all of y and forecast the horizon."""
    parts = []
    for m in members(name):
        if derived and m.split(":")[0] in derived:
            parts.append(derived[m.split(":")[0]](m.split(":", 1)[1]))
        else:
            parts.append(cands[m](y, horizon))
    return sum(parts) / len(parts)


def label(name: str) -> str:
    """Readable model name for the screens and the report."""
    names = {"ma8": "Moving average (8 weeks)", "snaive": "Same week last year", "prophet": "Prophet",
             "prophet_mult": "Prophet (multiplicative events)"}

    def one(m: str) -> str:
        if m.startswith("xgb_"):
            return f"XGBoost ({m[4:]})"
        if m.startswith("sum:"):
            return f"Sum of categories ({one(m[4:])})"
        if m.startswith("share:"):
            return f"Category share ({one(m[6:])})"
        return names.get(m, m)
    ms = members(name)
    return one(ms[0]) if len(ms) == 1 else "Average of " + " + ".join(one(m) for m in ms)
