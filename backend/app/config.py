"""Settings come from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _list(v: str) -> list[str]:
    return [x.strip() for x in v.split(",") if x.strip()]


@dataclass(frozen=True)
class Settings:
    database_url: str = os.getenv("DATABASE_URL", "postgresql+psycopg://decisionai:decisionai@localhost:5432/decisionai")
    secret_key: str = os.getenv("SECRET_KEY", "change-me-in-production")
    token_hours: int = int(os.getenv("TOKEN_HOURS", "12"))
    cors_origins: list[str] = field(default_factory=lambda: _list(os.getenv("CORS_ORIGINS", "http://localhost:5173,http://localhost:8080")))
    anthropic_api_key: str = os.getenv("ANTHROPIC_API_KEY", "")
    anthropic_model: str = os.getenv("ANTHROPIC_MODEL", "claude-sonnet-5-5")
    max_upload_mb: int = int(os.getenv("MAX_UPLOAD_MB", "50"))
    # Online Egypt holiday calendar (iCal) used to confirm season dates; empty = do not sync (dates are still computed)
    calendar_ics_url: str = os.getenv("CALENDAR_ICS_URL",
                                      "https://calendar.google.com/calendar/ical/en.eg%23holiday%40group.v.calendar.google.com/public/basic.ics")
    calendar_sync_hours: int = int(os.getenv("CALENDAR_SYNC_HOURS", "24"))
    # Live market data: the dollar, gold and EGX 30 are fetched every MARKET_SYNC_MINUTES (0 = off).
    market_sync_minutes: int = int(os.getenv("MARKET_SYNC_MINUTES", "15"))
    market_fx_url: str = os.getenv("MARKET_FX_URL", "https://query1.finance.yahoo.com/v8/finance/chart/EGP%3DX?range=5d&interval=1d")
    market_fx_backup_url: str = os.getenv("MARKET_FX_BACKUP_URL", "https://open.er-api.com/v6/latest/USD")
    market_gold_url: str = os.getenv("MARKET_GOLD_URL", "https://xaus.com/api/v1/spot")
    market_gold_backup_url: str = os.getenv("MARKET_GOLD_BACKUP_URL", "https://query1.finance.yahoo.com/v8/finance/chart/GC%3DF?range=5d&interval=1d")
    market_egx_url: str = os.getenv("MARKET_EGX_URL", "https://query1.finance.yahoo.com/v8/finance/chart/%5ECASE30?range=5d&interval=1d")
    # Fuel prices, inflation and Central Bank rates have no data feed: every MARKET_CHECK_HOURS the AI (needs
    # ANTHROPIC_API_KEY and web search enabled for the key) reads the latest official announcements. 0 = off.
    market_check_hours: int = int(os.getenv("MARKET_CHECK_HOURS", "24"))
    run_backtest: bool = os.getenv("RUN_BACKTEST", "1") == "1"
    # Address of the website, used in links inside emails (password reset, alerts)
    app_url: str = os.getenv("APP_URL", "http://localhost:8080").rstrip("/")
    # Where Paymob sends payment results (the API's public address; the app's address works when /api is proxied)
    public_api_url: str = (os.getenv("PUBLIC_API_URL") or os.getenv("APP_URL") or "http://localhost:8080").rstrip("/")
    # Paymob online payments (Egypt). Leave empty to offer only InstaPay, bank transfer and wallet transfers.
    paymob_base_url: str = (os.getenv("PAYMOB_BASE_URL") or "https://accept.paymob.com").rstrip("/")
    paymob_secret_key: str = os.getenv("PAYMOB_SECRET_KEY", "")
    paymob_public_key: str = os.getenv("PAYMOB_PUBLIC_KEY", "")
    paymob_hmac_secret: str = os.getenv("PAYMOB_HMAC_SECRET", "")
    paymob_integration_ids: tuple = tuple(i.strip() for i in os.getenv("PAYMOB_INTEGRATION_IDS", "").split(",") if i.strip())
    # Email alerts (any SMTP server, e.g. Gmail with an app password, SendGrid, Mailgun)
    smtp_host: str = os.getenv("SMTP_HOST", "")
    smtp_port: int = int(os.getenv("SMTP_PORT", "587"))
    smtp_user: str = os.getenv("SMTP_USER", "")
    smtp_password: str = os.getenv("SMTP_PASSWORD", "")
    smtp_from: str = os.getenv("SMTP_FROM", "Decisionai <no-reply@decisionai.app>")
    smtp_ssl: bool = os.getenv("SMTP_SSL", "0") == "1"
    # WhatsApp alerts (WhatsApp Business Cloud API by Meta)
    whatsapp_token: str = os.getenv("WHATSAPP_TOKEN", "")
    whatsapp_phone_id: str = os.getenv("WHATSAPP_PHONE_ID", "")
    whatsapp_template: str = os.getenv("WHATSAPP_TEMPLATE", "")          # approved template with one body variable
    whatsapp_template_lang: str = os.getenv("WHATSAPP_TEMPLATE_LANG", "en")
    # How customers pay for a plan (shown on the Billing screen)
    payment_instapay: str = os.getenv("PAYMENT_INSTAPAY", "")
    payment_bank: str = os.getenv("PAYMENT_BANK", "")
    payment_wallet: str = os.getenv("PAYMENT_WALLET", "")

    # Shopify and Odoo connections: read new orders and stock every CONNECT_SYNC_HOURS (0 = only when someone presses Sync)
    connect_sync_hours: int = int(os.getenv("CONNECT_SYNC_HOURS", "6"))
    shopify_api_version: str = os.getenv("SHOPIFY_API_VERSION", "2026-10")
    # An Odoo server inside your own network has a private address; those are refused unless this is 1
    odoo_allow_private: bool = os.getenv("ODOO_ALLOW_PRIVATE", "0") == "1"

    @property
    def email_ready(self) -> bool:
        return bool(self.smtp_host)

    @property
    def whatsapp_ready(self) -> bool:
        return bool(self.whatsapp_token and self.whatsapp_phone_id)


settings = Settings()
