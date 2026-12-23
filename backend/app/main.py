"""Decisionai API. Run locally with:  uvicorn app.main:app --reload"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import settings
from .db import init_db
from .routers import (admin, assistant, auth, billing, connect, credit, customers, dashboard, deliveries, forecasts, health as health_score, inventory, leakage, market, notifications, profile,
                      profit, purchase_orders, reports, sizes, whatif,
                      settings as settings_router, uploads)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    from .services.calendar_sync import start_background_sync
    start_background_sync()          # saved season dates now; the online calendar is read in the background
    from .services import market_data
    market_data.start_background_sync()   # announced fuel, inflation and interest rates now; dollar, gold and EGX 30 in the background
    from .services.connect.sync import start_background_sync as start_connections
    start_connections()              # new orders and stock from connected Shopify and Odoo stores
    yield


app = FastAPI(title="Decisionai API", version="1.0.0", lifespan=lifespan,
              description="AI decision support for retail and e-commerce SMEs in Egypt: forecasts, restock, discount and "
                          "promotion recommendations, customer segments and an AI assistant.")
app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
for r in (auth, profile, dashboard, health_score, reports, whatif, leakage, profit, sizes, deliveries, purchase_orders, connect, forecasts, inventory, customers, credit, uploads, assistant, notifications, settings_router, billing, admin, market):
    app.include_router(r.router)


@app.get("/api/health", tags=["health"])
def health():
    return {"status": "ok"}
