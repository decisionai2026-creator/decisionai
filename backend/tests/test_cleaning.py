"""The cleaner must reproduce the reference answer for the two messy test exports exactly."""
from pathlib import Path

import pandas as pd
import pytest

from app.ml.cleaning import STANDARD_COLUMNS, CleaningError, clean_upload, detect_format

DATA = Path(__file__).resolve().parents[2] / "data"
MESSY = DATA / "messy_test_files"


@pytest.fixture(scope="module")
def cleaned(products):
    out, reports = [], {}
    for name in ("pos_sales_report_sep-nov-2025.xlsx", "online_store_orders_sep-nov-2025.csv"):
        df, rep = clean_upload((MESSY / name).read_bytes(), name, products)
        out.append(df)
        reports[rep.detected_format] = rep
    return pd.concat(out, ignore_index=True), reports


def _canonical(df):
    c = df[STANDARD_COLUMNS].copy()
    c["invoice_datetime"] = pd.to_datetime(c.invoice_datetime).dt.strftime("%Y-%m-%d %H:%M:%S")
    for col in ("unit_price_egp", "line_total_egp"):
        c[col] = c[col].astype(float).map(lambda v: f"{v:.2f}")
    return c.astype(str).sort_values(STANDARD_COLUMNS).reset_index(drop=True)


def test_matches_reference_exactly(cleaned):
    df, _ = cleaned
    ref = pd.read_csv(MESSY / "clean_reference.csv", encoding="utf-8-sig", dtype=str, keep_default_na=False)
    assert len(df) == 22270
    pd.testing.assert_frame_equal(_canonical(df), _canonical(ref))


def test_totals_and_report(cleaned):
    df, reports = cleaned
    assert round(df.line_total_egp.sum(), 2) == 36968777.91
    pos = reports["pos_ar"]
    assert pos.checks["matches_report_total"] is True
    assert pos.issues["Duplicate rows removed"] == 149
    assert pos.issues["Cancelled invoices excluded"] == 121
    assert pos.issues["Wrong year corrected"] == 217
    online = reports["online"]
    assert online.issues["Unpaid, refunded or voided orders excluded"] == 253
    assert online.issues["Duplicate rows removed"] == 22
    assert pos.as_dict()["issues_fixed"] > 1000


def test_unknown_layout_is_rejected():
    with pytest.raises(CleaningError):
        detect_format(["foo", "bar"])
