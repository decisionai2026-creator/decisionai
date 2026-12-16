"""Before/after accuracy of the forecasting models on the sample dataset.

Three rolling 13-week test windows at the end of the data. For each window everything is fitted on the weeks before
it only: the previous fixed choices (Prophet for categories, XGBoost settings A-D picked on the last 13 training
weeks for the store total and top products), every single candidate, and the automatic selection.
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

import numpy as np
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

    rows, chosen, timing = [], [], []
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
        # automatic selection
        t0 = time.time()
        a = F.auto_forecast(y_cat.loc[tr], y_prod.loc[tr], prod_cat, te, feats, cat_of)
        timing.append(round(time.time() - t0, 1))
        res["Categories"]["auto"], res["Store total"]["auto"], res["Top products"]["auto"] = a["cat"], a["tot"], a["prod"]
        chosen.append({"window": w, **{lv: a["selection"][lv]["chosen"] for lv in levels if lv in a["selection"]}})
        for lv, y in levels.items():
            for name, p in res[lv].items():
                rows.append({"window": w, "level": lv, "model": name, "wape": ms.wape(y.loc[te].values, p[y.columns].values),
                             "total_error": F.total_error(y.loc[te].values, p[y.columns].values)})

    df = pd.DataFrame(rows)
    summary = df.groupby(["level", "model"])[["wape", "total_error"]].mean().round(2).reset_index()
    out = {"weeks": n, "windows": args.windows, "summary": summary.to_dict("records"), "per_window": df.round(2).to_dict("records"),
           "chosen": chosen, "auto_seconds_per_run": timing}
    Path(args.out).write_text(json.dumps(out, indent=1))
    for lv in levels:
        s = summary[summary.level == lv].sort_values("wape")
        print(f"\n== {lv} (mean WAPE over {args.windows} windows)")
        for r in s.itertuples():
            mark = " <-- previous" if r.model == "previous" else " <-- automatic" if r.model == "auto" else ""
            print(f"  {r.model:<14} WAPE {r.wape:6.2f}%   total error {r.total_error:6.2f}%{mark}")
    print("\nchosen:", json.dumps(chosen, indent=1))
    print("seconds per automatic run:", timing)


if __name__ == "__main__":
    main()
