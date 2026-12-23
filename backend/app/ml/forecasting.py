"""Weekly demand forecasting (from Notebook 2).

Levels and models (chosen by scripts/benchmark_models.py: 3 rolling 13-week test windows, 300+ candidates and
averages compared, results in bench/):
  * categories     -> average of Prophet (Egyptian calendar regressors) and pooled, regularised XGBoost
  * store total    -> sum of the category forecasts (coherent: the total equals its parts)
  * top products   -> average of the category forecast x the product's share, and pooled XGBoost on the products
The previous single models (Prophet; XGBoost tuned on one 13-week window) are kept below for the benchmark.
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
    proof: dict = field(default_factory=dict)       # the hidden 13 weeks, week by week (see proof_of)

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


# ------------------------------------------------------------------------------------------------ the ensemble
ENSEMBLE_XGB = "C"          # the regularised XGBoost setting (shallow trees, strong L2): steadiest in the benchmark
LABELS = {"Categories": "Prophet + XGBoost (average)", "Store total": "Sum of category forecasts",
          "Top products": "Category share + XGBoost (average)"}


def ensemble_forecast(y_cat: pd.DataFrame, y_prod: pd.DataFrame, horizon, feats, cat_of) -> dict:
    """The forecasting recipe chosen by scripts/benchmark_models.py (3 rolling 13-week windows on the sample data):
      categories   = average of Prophet (Egyptian calendar regressors) and pooled XGBoost-C
      store total  = sum of the category forecasts, so the total always equals its parts
      top products = average of (category Prophet forecast x the product's share of its category over 26 weeks)
                     and pooled XGBoost-C on the products themselves
    Averaging a trend-and-events model with a lag-based tree model cancels part of each one's error."""
    from . import model_select as ms
    p_cat, p_name = ms.prophet(y_cat, horizon, feats, cat_of)
    x_cat, x_name = ms.xgb(y_cat, horizon, feats, cat_of, ms.XGB_GRID[ENSEMBLE_XGB])
    cat = (p_cat + x_cat[p_cat.columns]) / 2
    out = {"cat": cat, "tot": cat.sum(axis=1).to_frame("Store total"), **LABELS}
    if p_name != "Prophet" or x_name != "XGBoost":                 # a fallback library is in use: say so on screen
        out["Categories"] = f"{p_name} + {x_name} (average)"[:60]
    if y_prod.shape[1]:
        last = y_cat.index[-26:]
        x_prod, _ = ms.xgb(y_prod, horizon, feats, cat_of, ms.XGB_GRID[ENSEMBLE_XGB])
        cols = {}
        for p in y_prod.columns:
            c = cat_of(p)
            if c in y_cat:
                share = y_prod.loc[last, p].sum() / max(y_cat.loc[last, c].sum(), 1e-9)
                cols[p] = (p_cat[c] * share + x_prod[p]) / 2
            else:
                cols[p] = x_prod[p]
        out["prod"] = pd.DataFrame(cols, index=horizon)
    else:
        out["prod"], out["Top products"] = pd.DataFrame(index=horizon), "none"
    return out


GUARD_MARGIN = 1.10         # the model must not be more than 10% worse than the moving average on the shop's own data


def guard(backtest: list[dict]) -> set[str]:
    """Levels where the shop's own back-test shows the model clearly losing to the 8-week moving average.
    For those levels the moving average is used instead, so a shop never gets a forecast worse than the simple rule."""
    return {b["level"] for b in backtest if b["wape"] > b["baseline_wape"] * GUARD_MARGIN}


def apply_guard(res: dict, levels: set[str], y_cat: pd.DataFrame, y_prod: pd.DataFrame, horizon) -> dict:
    if "Categories" in levels:
        res["cat"] = moving_average(y_cat, horizon)
        res["Categories"] = "Moving average (safer for this shop)"
        res["tot"] = res["cat"].sum(axis=1).to_frame("Store total")
        res["Store total"] = "Sum of category forecasts"
    if "Store total" in levels and "Categories" not in levels:      # keep the total coherent: scale the categories
        ma = moving_average(y_cat, horizon).sum(axis=1)
        k = (ma / res["tot"]["Store total"].replace(0, np.nan)).fillna(1.0)
        res["cat"] = res["cat"].mul(k, axis=0)
        res["tot"] = res["cat"].sum(axis=1).to_frame("Store total")
        res["Store total"] = "Moving average (safer for this shop)"
    if "Top products" in levels and y_prod.shape[1]:
        res["prod"] = moving_average(y_prod, horizon)
        res["Top products"] = "Moving average (safer for this shop)"
    return res


def score_levels(y_cat, y_prod, pred: dict, tr, te) -> list[dict]:
    y_tot = y_cat.sum(axis=1).to_frame("Store total")
    rows = []
    for level, y, key in (("Categories", y_cat, "cat"), ("Store total", y_tot, "tot"), ("Top products", y_prod, "prod")):
        if y.shape[1] == 0:
            continue
        base = moving_average(y.loc[tr], te)
        rows.append({"level": level, "model": pred[level], "wape": round(wape(y.loc[te].values, pred[key][y.columns].values), 1),
                     "total_error": round(total_error(y.loc[te].values, pred[key][y.columns].values), 1),
                     "baseline": "Moving average (8 weeks)", "baseline_wape": round(wape(y.loc[te].values, base.values), 1),
                     "baseline_total_error": round(total_error(y.loc[te].values, base.values), 1),
                     "test_weeks": f"{te[0].date()} to {te[-1].date()}"})
    return rows


def proof_of(y_cat: pd.DataFrame, pred: dict, tr, te) -> dict:
    """What the shop owner can check: units really sold in the hidden weeks, what the models said before seeing them, and
    what the usual rule (average of the last 8 weeks) would have said."""
    y, fc, simple = y_cat.loc[te], pred["cat"][y_cat.columns], moving_average(y_cat.loc[tr], te)
    row = lambda a, f, m: {"actual": round(float(a), 1), "forecast": round(float(f), 1), "simple": round(float(m), 1)}
    return {"start": (te[0] - pd.Timedelta(days=6)).date().isoformat(), "end": te[-1].date().isoformat(), "learned_weeks": len(tr),
            "weeks": [{"week_end": w.date().isoformat(), **row(y.loc[w].sum(), pred["tot"]["Store total"][w], simple.loc[w].sum())} for w in te],
            "categories": [{"category": str(c), **row(y[c].sum(), fc[c].sum(), simple[c].sum())} for c in y_cat.columns]}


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

    backtest, proof = [], {}
    if run_backtest and len(y_cat) >= 26 + 13:
        # The last 13 known weeks are hidden; models are chosen on the weeks before them, then scored on them.
        tr, te = y_cat.index[:-13], y_cat.index[-13:]
        bt = ensemble_forecast(y_cat.loc[tr], y_prod.loc[tr], te, feats, cat_of)
        backtest = score_levels(y_cat, y_prod, bt, tr, te)
        proof = proof_of(y_cat, bt, tr, te)

    res = ensemble_forecast(y_cat, y_prod, horizon, feats, cat_of)
    res = apply_guard(res, guard(backtest), y_cat, y_prod, horizon)
    models = {k: res[k] for k in ("Categories", "Store total", "Top products")}
    return ForecastResult(as_of=as_of, weeks=horizon, categories=res["cat"], store_total=res["tot"]["Store total"],
                          top_products=res["prod"], history_total=y_tot["Store total"].iloc[-26:], history_categories=y_cat.iloc[-26:],
                          models=models, backtest=backtest, proof=proof)
