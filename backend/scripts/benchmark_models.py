"""Before/after accuracy of the forecasting models on the sample dataset.

Three rolling 13-week test windows at the end of the data. For each window everything is fitted on the weeks before
it only: the previous fixed choices (Prophet for categories, XGBoost settings A-D picked on the last 13 training
weeks for the store total and top products), every single candidate, and the production recipe (forecasting.ensemble_forecast).
Prints a table and writes benchmark_results.json. Usage: python scripts/benchmark_models.py [--windows 3]
"""
from __future__ import annotations

import argparse
import io
import json
import sys
import time
import zipfile
from pathlib import Path

import itertools

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from app.ml import calendar_eg as cal  # noqa: E402
from app.ml import forecasting as F  # noqa: E402
from app.ml import model_select as ms  # noqa: E402

DATASET = ROOT.parent / "data" / "Decisionai_Dataset_v2.zip"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--windows", type=int, default=3)
    ap.add_argument("--out", default=str(ROOT / "benchmark_results.json"))
    args = ap.parse_args()
    with zipfile.ZipFile(DATASET) as z:
        sales = pd.read_csv(io.BytesIO(z.read("sales_transactions.csv")), dtype={"product_id": str}, parse_dates=["invoice_datetime"])
    as_of = F.last_full_week(sales)
    y_cat, y_prod, prod_cat = F.weekly_series(sales, as_of)
    feats = cal.weekly_features(y_cat.index[0] - pd.Timedelta(days=6), y_cat.index[-1])
    cat_of = lambda s: prod_cat.get(s, s)
    y_tot = y_cat.sum(axis=1).to_frame("Store total")
    levels = {"Categories": y_cat, "Store total": y_tot, "Top products": y_prod}
    print(f"{len(y_cat)} weeks, {y_cat.shape[1]} categories, {y_prod.shape[1]} top products", flush=True)

    rows, timing, guards = [], [], []
    cands = ms.candidates(feats, cat_of)
    n = len(y_cat)
    for k in range(args.windows, 0, -1):
        end = n - 13 * (k - 1)
        tr, te = y_cat.index[: end - 13], y_cat.index[end - 13: end]
        w = f"{te[0].date()} to {te[-1].date()}"
        print("window", w, flush=True)
        res: dict[str, dict[str, pd.DataFrame]] = {lv: {} for lv in levels}
        # the previous production choices
        res["Categories"]["previous"] = F._prophet_or_ridge(y_cat.loc[tr], te, feats, cat_of)[0]
        res["Store total"]["previous"] = F._xgb_tuned(y_tot.loc[tr], te, feats, cat_of)[0]
        res["Top products"]["previous"] = F._xgb_tuned(y_prod.loc[tr], te, feats, cat_of)[0]
        # every single candidate
        for lv, y in levels.items():
            for name, fn in cands.items():
                res[lv][name] = fn(y.loc[tr], te)
        # bottom-up totals and category shares for products
        sh = pd.Series({p: y_prod[p].loc[tr][-26:].sum() / max(y_cat[cat_of(p)].loc[tr][-26:].sum(), 1e-9) for p in y_prod})
        for name in ("prophet", "prophet_mult", "xgb_C", "xgb_F", "ma8"):
            res["Store total"][f"sum:{name}"] = res["Categories"][name].sum(axis=1).to_frame("Store total")
            res["Top products"][f"share:{name}"] = pd.DataFrame({p: res["Categories"][name][cat_of(p)] * sh[p] for p in y_prod}, index=te)
        # fixed averages of 2 and 3 models
        for lv in levels:
            pool = [m for m in res[lv] if m not in ("previous",) and not m.startswith("xgb_") or m in ("xgb_C", "xgb_F", "xgb_E")]
            for k2 in (2, 3):
                for combo in itertools.combinations(sorted(pool), k2):
                    res[lv]["avg(" + "+".join(combo) + ")"] = sum(res[lv][c] for c in combo) / k2
        # the production recipe
        t0 = time.time()
        a = F.ensemble_forecast(y_cat.loc[tr], y_prod.loc[tr], te, feats, cat_of)
        timing.append(round(time.time() - t0, 1))
        res["Categories"]["new"], res["Store total"]["new"], res["Top products"]["new"] = a["cat"], a["tot"], a["prod"]
        # the guard: decided on the last 13 training weeks only, then applied to this window
        itr, ite = tr[:-13], tr[-13:]
        inner = F.ensemble_forecast(y_cat.loc[itr], y_prod.loc[itr], ite, feats, cat_of)
        lv_off = F.guard(F.score_levels(y_cat.loc[tr], y_prod.loc[tr], inner, itr, ite))
        g = F.apply_guard(dict(a), lv_off, y_cat.loc[tr], y_prod.loc[tr], te)
        res["Categories"]["new+guard"], res["Store total"]["new+guard"], res["Top products"]["new+guard"] = g["cat"], g["tot"], g["prod"]
        guards.append({"window": w, "fallback_levels": sorted(lv_off)})
        # products: the recipe with the intermittent-demand model added
        res["Top products"]["new+tsb"] = (2 * a["prod"] + res["Top products"]["tsb"]) / 3
        for lv, y in levels.items():
            for name, p in res[lv].items():
                rows.append({"window": w, "level": lv, "model": name, "wape": ms.wape(y.loc[te].values, p[y.columns].values),
                             "total_error": F.total_error(y.loc[te].values, p[y.columns].values)})

    df = pd.DataFrame(rows)
    summary = df.groupby(["level", "model"])[["wape", "total_error"]].mean().round(2).reset_index()
    out = {"weeks": n, "windows": args.windows, "summary": summary.to_dict("records"), "per_window": df.round(2).to_dict("records"),
           "seconds_per_run": timing, "guard": guards}
    Path(args.out).write_text(json.dumps(out, indent=1))
    for lv in levels:
        s = summary[summary.level == lv].sort_values("wape")
        print(f"\n== {lv} (mean WAPE over {args.windows} windows), best 25 + reference rows")
        keep = set(s.model.head(15)) | {"previous", "new", "new+guard", "new+tsb", "ma8", "prophet", "tsb"}
        for r in s[s.model.isin(keep)].itertuples():
            mark = " <-- previous" if r.model == "previous" else " <-- new" if r.model == "new" else ""
            print(f"  {r.model:<40} WAPE {r.wape:6.2f}%   total error {r.total_error:6.2f}%{mark}")
    print("seconds per run of the new recipe:", timing)
    print("guard fell back to the moving average on:", guards)


if __name__ == "__main__":
    main()
