"""Weekly demand forecasting (from Notebook 2).

Levels and models (chosen in the notebook by test-set WAPE):
  * categories     -> Prophet with Egyptian calendar regressors (fallback: ridge regression on the same features)
  * store total    -> XGBoost, settings chosen on the last 13 training weeks (fallback: sklearn gradient boosting)
  * top products   -> XGBoost pooled across products
Every run also back-tests on the last 13 known weeks and compares with an 8-week moving average, so the
Admin screen can show whether the models beat the baseline on the store's own data.
"""
from __future__ import annotations

import logging
import warnings
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import calendar_eg as cal

log = logging.getLogger(__name__)
BULK_QTY = 500          # one-off clearance lines are excluded from demand
HORIZON = 13
SEED = 42

XGB_CONFIGS = {
    "A": dict(n_estimators=400, learning_rate=0.03, max_depth=4, min_child_weight=3),
    "B": dict(n_estimators=300, learning_rate=0.03, max_depth=3, min_child_weight=5, reg_lambda=5),
    "C": dict(n_estimators=200, learning_rate=0.05, max_depth=2, min_child_weight=10, reg_lambda=10),
    "D": dict(n_estimators=600, learning_rate=0.02, max_depth=3, min_child_weight=5, subsample=0.7),
}


def total_error(actual, pred) -> float:
    """13-week total error weighted by sales: what restocking depends on."""
    a, p = np.asarray(actual, float), np.asarray(pred, float)
    return float(np.abs(p.sum(axis=0) - a.sum(axis=0)).sum() / max(a.sum(), 1e-9) * 100)


def wape(actual, pred) -> float:
    a, p = np.asarray(actual, float), np.asarray(pred, float)
    return float(np.abs(p - a).sum() / max(a.sum(), 1e-9) * 100)


@dataclass
class ForecastResult:
    as_of: pd.Timestamp
    weeks: pd.DatetimeIndex
    categories: pd.DataFrame
    store_total: pd.Series
    top_products: pd.DataFrame
    history_total: pd.Series
    history_categories: pd.DataFrame
    models: dict = field(default_factory=dict)
    backtest: list = field(default_factory=list)

    def long_table(self) -> pd.DataFrame:
        rows = []
        for level, frame in (("Categories", self.categories), ("Top products", self.top_products),
                             ("Store total", self.store_total.to_frame("Store total"))):
            for s in frame.columns:
                for w, v in frame[s].items():
                    rows.append({"level": level, "series": s, "week_end": w.date(), "forecast_units": round(float(v), 1),
                                 "model": self.models[level]})
        return pd.DataFrame(rows)


# ------------------------------------------------------------------------------------------------ data
def last_full_week(sales: pd.DataFrame) -> pd.Timestamp:
    last = pd.Timestamp(sales.invoice_datetime.max()).normalize()
    return last - pd.Timedelta(days=(last.weekday() - 4) % 7)           # most recent Friday on/before


def weekly_series(sales: pd.DataFrame, as_of: pd.Timestamp, top_n: int = 10):
    s = sales[(sales.quantity < BULK_QTY) & (sales.quantity > 0)].copy()
    s["week"] = cal.week_end(s.invoice_datetime)
    first = s.week.min() if s.invoice_datetime.min().weekday() == 5 else s.week.min() + pd.Timedelta(days=7)
    weeks = pd.date_range(first, as_of, freq="7D")
    s = s[s.week.isin(weeks)]
    y_cat = s.pivot_table(index="week", columns="category", values="quantity", aggfunc="sum").reindex(weeks).fillna(0)
    sold_weeks = (s.groupby(["product_id", "week"]).quantity.sum() > 0).groupby(level=0).sum()
    regular = sold_weeks[sold_weeks >= 0.75 * len(weeks)].index
    top = s[s.product_id.isin(regular)].groupby("product_id").line_total_egp.sum().nlargest(top_n).index
    y_prod = (s[s.product_id.isin(top)].pivot_table(index="week", columns="product_id", values="quantity", aggfunc="sum")
              .reindex(weeks).fillna(0))
    y_prod = y_prod[[p for p in top if p in y_prod.columns]]
    prod_cat = s.drop_duplicates("product_id").set_index("product_id").category.to_dict()
    return y_cat, y_prod, prod_cat


# ------------------------------------------------------------------------------------------------ models
def moving_average(y_train: pd.DataFrame, horizon, window=8) -> pd.DataFrame:
    return pd.DataFrame({c: y_train[c].iloc[-window:].mean() for c in y_train}, index=horizon)


def _prophet_or_ridge(y_train: pd.DataFrame, horizon, feats: pd.DataFrame, cat_of) -> tuple[pd.DataFrame, str]:
    try:
        from prophet import Prophet
        logging.getLogger("cmdstanpy").setLevel(logging.WARNING)
        name = "Prophet"
    except ImportError:          # pragma: no cover - depends on the environment
        Prophet, name = None, "Ridge (Prophet not installed)"
    out = {}
    for s in y_train:
        xtr = cal.series_features(feats, y_train.index, cat_of(s))
        regs = [c for c in xtr.columns if xtr[c].std() > 0]
        xfu = cal.series_features(feats, horizon, cat_of(s))
        if Prophet is not None:
            df = xtr[regs].reset_index(names="ds")
            df["y"] = y_train[s].values
            m = Prophet(growth="linear", yearly_seasonality=False, weekly_seasonality=False, daily_seasonality=False,
                        changepoint_prior_scale=0.05, uncertainty_samples=0)
            for r in regs:
                m.add_regressor(r)
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                m.fit(df)
            pred = m.predict(xfu[regs].reset_index(names="ds"))["yhat"].values
        else:
            from sklearn.linear_model import Ridge
            t = np.arange(len(y_train) + len(horizon)) / 52
            a = np.column_stack([xtr[regs].values, t[: len(y_train)]])
            b = np.column_stack([xfu[regs].values, t[len(y_train):]])
            pred = Ridge(alpha=1.0).fit(a, y_train[s].values).predict(b)
        out[s] = np.clip(pred, 0, None)
    return pd.DataFrame(out, index=horizon), name


def _regressor(params):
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
        d["target"] = v
        parts.append(d)
    f = pd.concat(parts)
    return pd.concat([f, pd.get_dummies(f.series_id, prefix="s", dtype=int)], axis=1)


def _xgb(y_train: pd.DataFrame, horizon, feats, cat_of, params) -> tuple[pd.DataFrame, str]:
    scale = y_train.mean().replace(0, 1)
    y_all = y_train.reindex(y_train.index.append(pd.DatetimeIndex(horizon)))
    f = _xgb_frame(y_all, scale, feats, cat_of)
    cols = [c for c in f.columns if c not in ("target", "series_id")]
    train = f[f.index.isin(y_train.index) & f.target.notna() & f.lag13_mean8.notna()]
    model, name = _regressor(params)
    model.fit(train[cols], train.target)
    test = f[f.index.isin(horizon)]
    pred = np.clip(model.predict(test[cols]), 0, None)
    sid = test.series_id.values
    return pd.DataFrame({s: pred[sid == i] * scale[s] for i, s in enumerate(y_train.columns)}, index=horizon), name


def _xgb_tuned(y_train, horizon, feats, cat_of):
    if len(y_train) < 13 + 21:          # not enough history to validate: use the default settings
        return _xgb(y_train, horizon, feats, cat_of, XGB_CONFIGS["A"])
    inner, val = y_train.iloc[:-13], y_train.index[-13:]
    scores = {k: wape(y_train.loc[val].values, _xgb(inner, val, feats, cat_of, p)[0].values) for k, p in XGB_CONFIGS.items()}
    return _xgb(y_train, horizon, feats, cat_of, XGB_CONFIGS[min(scores, key=scores.get)])


# ------------------------------------------------------------------------------------------------ run
def forecast(sales: pd.DataFrame, as_of=None, horizon_weeks: int = HORIZON, run_backtest: bool = True) -> ForecastResult:
    """sales needs: invoice_datetime, product_id, category, quantity, line_total_egp."""
    as_of = pd.Timestamp(as_of) if as_of is not None else last_full_week(sales)
    y_cat, y_prod, prod_cat = weekly_series(sales, as_of)
    if len(y_cat) < 26:
        raise ValueError("At least 26 weeks of sales history are needed to forecast.")
    horizon = pd.date_range(as_of + pd.Timedelta(days=7), periods=horizon_weeks, freq="7D")
    feats = cal.weekly_features(y_cat.index[0] - pd.Timedelta(days=6), horizon[-1])
    cat_of = lambda s: prod_cat.get(s, s)
    y_tot = y_cat.sum(axis=1).to_frame("Store total")

    models, backtest = {}, []
    if run_backtest and len(y_cat) >= 26 + 13:
        tr, te = y_cat.index[:-13], y_cat.index[-13:]
        for level, y, fn in (("Categories", y_cat, lambda a, h: _prophet_or_ridge(a, h, feats, cat_of)),
                             ("Store total", y_tot, lambda a, h: _xgb_tuned(a, h, feats, cat_of)),
                             ("Top products", y_prod, lambda a, h: _xgb_tuned(a, h, feats, cat_of))):
            if y.shape[1] == 0:
                continue
            pred, name = fn(y.loc[tr], te)
            base = moving_average(y.loc[tr], te)
            backtest.append({"level": level, "model": name, "wape": round(wape(y.loc[te].values, pred.values), 1),
                             "total_error": round(total_error(y.loc[te].values, pred.values), 1),
                             "baseline": "Moving average (8 weeks)", "baseline_wape": round(wape(y.loc[te].values, base.values), 1),
                             "baseline_total_error": round(total_error(y.loc[te].values, base.values), 1),
                             "test_weeks": f"{te[0].date()} to {te[-1].date()}"})

    fc_cat, models["Categories"] = _prophet_or_ridge(y_cat, horizon, feats, cat_of)
    tot, models["Store total"] = _xgb_tuned(y_tot, horizon, feats, cat_of)
    if y_prod.shape[1]:
        fc_prod, models["Top products"] = _xgb_tuned(y_prod, horizon, feats, cat_of)
    else:
        fc_prod, models["Top products"] = pd.DataFrame(index=horizon), "none"
    return ForecastResult(as_of=as_of, weeks=horizon, categories=fc_cat, store_total=tot["Store total"], top_products=fc_prod,
                          history_total=y_tot["Store total"].iloc[-26:], history_categories=y_cat.iloc[-26:],
                          models=models, backtest=backtest)
