"""Runs the AI pipeline for a store and saves every output, so the dashboard reads results instantly."""
from __future__ import annotations

import logging
import math
from datetime import datetime

import numpy as np
import pandas as pd
from sqlalchemy import insert
from sqlalchemy.orm import Session

from ..config import settings
from ..ml.pipeline import run_pipeline
from ..models import (CustomerSegment, ForecastRow, ModelRun, ProductRecommendation, PurchasePlanRow, Stock, Supplier)
from .data import products_frame, sales_frame, table_frame
from .kpis import compute_kpis
from .notify import notify_run

log = logging.getLogger(__name__)


def _clean(v):
    if isinstance(v, (np.floating, float)):
        return None if (math.isnan(v) or math.isinf(v)) else float(v)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    if isinstance(v, pd.Timestamp):
        return v.date()
    return v


def _rows(df: pd.DataFrame, model, run_id: int) -> list[dict]:
    cols = [c.key for c in model.__table__.columns if c.key not in ("id", "run_id")]
    out = []
    for r in df[[c for c in cols if c in df.columns]].to_dict("records"):
        r = {k: _clean(v) for k, v in r.items()}
        r["run_id"] = run_id
        out.append(r)
    return out


def _bulk(db: Session, model, rows: list[dict]) -> None:
    for i in range(0, len(rows), 5000):
        if rows[i:i + 5000]:
            db.execute(insert(model), rows[i:i + 5000])


def run_for_store(db: Session, store_id: int, trigger: str = "upload", run_backtest: bool | None = None,
                  notify: bool = True) -> ModelRun:
    from .calendar_sync import load_overrides
    load_overrides(db)                       # newest confirmed season dates for the forecast features
    run = ModelRun(store_id=store_id, trigger=trigger, status="running")
    db.add(run)
    db.commit()
    try:
        sales = sales_frame(db, store_id)
        products = products_frame(db, store_id)
        if sales.empty or products.empty:
            raise ValueError("Upload the product list and at least 26 weeks of sales first.")
        suppliers = table_frame(db, Supplier, store_id)
        stock = table_frame(db, Stock, store_id)
        from ..models import Store
        store = db.get(Store, store_id)
        res = run_pipeline(sales, products, suppliers, stock,
                           run_backtest=settings.run_backtest if run_backtest is None else run_backtest,
                           business_type=store.business_type if store else None)
        fc = res.forecast
        rows = []
        for level, frame in (("Categories", fc.categories), ("Top products", fc.top_products),
                             ("Store total", fc.store_total.to_frame("Store total"))):
            for s in frame.columns:
                for w, v in frame[s].items():
                    rows.append({"run_id": run.id, "kind": "forecast", "level": level, "series": str(s), "week_end": w.date(),
                                 "units": round(float(v), 1), "model": fc.models[level]})
        for level, frame in (("Categories", fc.history_categories), ("Store total", fc.history_total.to_frame("Store total"))):
            for s in frame.columns:
                for w, v in frame[s].items():
                    rows.append({"run_id": run.id, "kind": "history", "level": level, "series": str(s), "week_end": w.date(),
                                 "units": float(v), "model": ""})
        _bulk(db, ForecastRow, rows)
        _bulk(db, ProductRecommendation, _rows(res.products, ProductRecommendation, run.id))
        _bulk(db, PurchasePlanRow, _rows(res.purchase_plan, PurchasePlanRow, run.id))
        _bulk(db, CustomerSegment, _rows(res.customers.fillna({"favourite_category": ""}), CustomerSegment, run.id))
        run.status, run.finished_at, run.today = "done", datetime.utcnow(), res.today.date()
        run.models, run.backtest, run.checks, run.seconds = fc.models, fc.backtest, res.checks, res.seconds
        kpis = compute_kpis(sales, products, stock, res.products, res.purchase_plan, res.today)
        run.info = {**res.info, "kpis": kpis, "proof": fc.proof, "as_of": fc.as_of.date().isoformat(), "forecast_weeks": [w.date().isoformat() for w in fc.weeks],
                    "high_value_lapsed": int(res.customers.alert_high_value_lapsed.sum())}
        db.commit()
    except Exception as e:  # noqa: BLE001 - the error is shown on the Admin screen
        log.exception("pipeline failed for store %s", store_id)
        db.rollback()
        run = db.get(ModelRun, run.id)
        run.status, run.error, run.finished_at = "failed", str(e)[:2000], datetime.utcnow()
        db.commit()
    if notify:
        try:
            notify_run(db, run)
        except Exception:  # noqa: BLE001 - alerts must never undo a finished analysis
            log.exception("alerts failed for run %s", run.id)
            db.rollback()
    return run
