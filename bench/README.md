# Forecast accuracy: before and after

`backend/scripts/benchmark_models.py` on the sample dataset (104 weeks, 12 categories, 10 top products).
Three rolling 13-week test windows (Mar–May, Jun–Aug, Sep–Nov 2025); every model is fitted only on the weeks before
each window. WAPE = total absolute error ÷ total actual sales (lower is better); the mean over the three windows is shown.

| Level | Previous model | WAPE before | New model | WAPE after | Error reduced |
| --- | --- | --- | --- | --- | --- |
| Categories | Prophet | 39.4% | Average of Prophet and XGBoost-C | 36.9% | 6% |
| Store total | XGBoost tuned on one 13-week window | 21.4% | Sum of category forecasts | 16.1% | 25% |
| Top products | XGBoost tuned on one 13-week window | 82.3% | Category share + XGBoost-C (average) | 76.6% | 7% |

8-week moving average baseline: 41.1% (categories), 17.3% (store total), 84.4% (top products).
The new recipe runs in about 1.5 s per forecast instead of re-tuning XGBoost on every run.

Tried and rejected (see `exploration_log.txt`): choosing a model per shop on back-tests inside the training data
(2, 3 or 4 inner windows). It scored 40.5–42.9% on categories, worse than plain Prophet, because two years of weekly
data give too few windows for a reliable choice. A fixed average of two different kinds of model was steadier.

Caveats: one (synthetic) dataset and three windows; the recipe was picked among 300+ averages on these windows, so the
real-world gain may be smaller. The Admin screen keeps checking each shop's own model against the moving average.
