"""Customer segmentation: RFM + K-Means (from Notebook 3)."""
from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

SEED = 42
ORDER = ["Champions", "Loyal customers", "New & occasional", "At risk", "Lost"]
PLAYBOOK = {
    "Champions": ("Reward", "Priority offer before the next peak season"),
    "Loyal customers": ("Grow", "Cross-sell from their favourite category"),
    "New & occasional": ("Second order", "Welcome offer on their next order"),
    "At risk": ("Win back", "Personal WhatsApp message with a time-limited discount"),
    "Lost": ("Reactivate (low cost)", "Include in one seasonal campaign only"),
}
LAPSED = ("Call personally", "High-value customer who stopped ordering: owner or manager calls this week")


def rfm_table(sales: pd.DataFrame, ref_date) -> pd.DataFrame:
    ref = pd.Timestamp(ref_date).normalize()
    reg = sales[sales.customer_id.fillna("").astype(str).str.len() > 0]
    reg = reg[reg.invoice_datetime <= ref + pd.Timedelta(days=1)]
    return reg.groupby("customer_id").agg(
        recency_days=("invoice_datetime", lambda s: (ref - s.max().normalize()).days),
        frequency=("invoice_id", "nunique"),
        monetary_egp=("line_total_egp", "sum"))


def name_clusters(rfm: pd.DataFrame, labels: np.ndarray) -> dict:
    prof = rfm.assign(c=labels).groupby("c").agg(R=("recency_days", "median"), F=("frequency", "median"), M=("monetary_egp", "median"))
    names = {}
    names[prof.F.idxmax()] = "Champions"
    names[prof.drop(index=list(names)).R.idxmax()] = "Lost"
    rest = prof.drop(index=list(names))
    names[rest.M.idxmax()] = "Loyal customers"
    rest = prof.drop(index=list(names))
    if len(rest):
        names[rest.R.idxmin()] = "New & occasional"
    rest = prof.drop(index=list(names))
    for c in rest.index:
        names[c] = "At risk"
    return names


def segment(sales: pd.DataFrame, ref_date, n_segments: int = 5) -> pd.DataFrame:
    """sales needs: customer_id, invoice_id, invoice_datetime, line_total_egp, category."""
    rfm = rfm_table(sales, ref_date)
    rfm = rfm[rfm.monetary_egp > 0]
    if len(rfm) < n_segments * 3:
        raise ValueError("Not enough registered customers to build segments.")
    x = StandardScaler().fit_transform(np.log1p(rfm[["recency_days", "frequency", "monetary_egp"]]))
    km = KMeans(n_clusters=n_segments, n_init=20, random_state=SEED).fit(x)
    rfm["segment"] = pd.Series(km.labels_, index=rfm.index).map(name_clusters(rfm, km.labels_))
    top10 = rfm.monetary_egp.quantile(0.90)
    rfm["alert_high_value_lapsed"] = (rfm.monetary_egp >= top10) & (rfm.recency_days > 180)
    fav = (sales[sales.customer_id.isin(rfm.index)].groupby(["customer_id", "category"]).line_total_egp.sum()
           .reset_index().sort_values("line_total_egp", ascending=False).drop_duplicates("customer_id")
           .set_index("customer_id").category)
    rfm["favourite_category"] = rfm.index.map(fav)
    rfm["action"] = rfm.segment.map(lambda s: PLAYBOOK[s][0])
    rfm["message"] = rfm.segment.map(lambda s: PLAYBOOK[s][1])
    rfm.loc[rfm.alert_high_value_lapsed, "action"] = LAPSED[0]
    rfm.loc[rfm.alert_high_value_lapsed, "message"] = LAPSED[1]
    rfm["priority_egp"] = rfm.monetary_egp * np.where(rfm.alert_high_value_lapsed, 3, 1)
    return rfm.reset_index().sort_values("priority_egp", ascending=False)
