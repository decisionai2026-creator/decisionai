import io
import os
import sys
import tempfile
import zipfile
from pathlib import Path

import pandas as pd
import pytest

# tests use a throw-away SQLite database and skip the slow back-test inside the API
os.environ.setdefault("DATABASE_URL", f"sqlite:///{tempfile.mkdtemp()}/decisionai_test.db")
os.environ.setdefault("RUN_BACKTEST", "0")
os.environ.setdefault("ANTHROPIC_API_KEY", "")
os.environ.setdefault("MARKET_SYNC_MINUTES", "0")          # no live market fetch in tests; tests/test_market.py feeds samples
os.environ.setdefault("MARKET_CHECK_HOURS", "0")           # and no AI check of the announcements
os.environ.setdefault("CONNECT_SYNC_HOURS", "0")          # no Shopify or Odoo calls; tests/test_connect.py fakes them
os.environ.setdefault("SECRET_KEY", "test-secret-key-for-the-tests-only-0123456789")
os.environ.setdefault("CALENDAR_ICS_URL", "")          # no network in tests; tests/test_calendar.py feeds a sample calendar

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DATASET = ROOT.parent / "data" / "Decisionai_Dataset_v2.zip"


def read_dataset_csv(name: str, **kw) -> pd.DataFrame:
    with zipfile.ZipFile(DATASET) as z:
        member = next(m for m in z.namelist() if m.endswith(f"{name}.csv"))
        return pd.read_csv(io.BytesIO(z.read(member)), encoding="utf-8-sig", **kw)


@pytest.fixture(scope="session")
def products():
    return read_dataset_csv("products", dtype={"product_id": str}).set_index("product_id")
