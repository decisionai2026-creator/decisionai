"""Database tables. Every business table carries store_id, so one installation can serve many shops."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base

ROLES = ("owner", "manager", "staff", "admin")


class Store(Base):
    __tablename__ = "stores"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    business_type: Mapped[str] = mapped_column(String(80), default="Home and kitchen")
    city: Mapped[str] = mapped_column(String(80), default="Cairo")
    phone: Mapped[str] = mapped_column(String(40), default="")
    currency: Mapped[str] = mapped_column(String(8), default="EGP")
    week_ends_on: Mapped[str] = mapped_column(String(12), default="Friday")
    plan: Mapped[str] = mapped_column(String(20), default="Free")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(20), default="owner")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    preferences: Mapped[dict] = mapped_column(JSON, default=dict)
    last_active: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Supplier(Base):
    __tablename__ = "suppliers"
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), primary_key=True)
    supplier_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    supplier_name: Mapped[str] = mapped_column(String(160))
    city: Mapped[str] = mapped_column(String(80), default="")
    supplier_type: Mapped[str] = mapped_column(String(80), default="")
    lead_time_days: Mapped[int] = mapped_column(Integer, default=7)
    order_day: Mapped[str] = mapped_column(String(12), default="Sunday")


class Product(Base):
    __tablename__ = "products"
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), primary_key=True)
    product_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    description: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(80), index=True)
    category_ar: Mapped[str] = mapped_column(String(80), default="")
    supplier_id: Mapped[str] = mapped_column(String(40), default="")
    case_size: Mapped[int] = mapped_column(Integer, default=1)
    lead_time_days: Mapped[int] = mapped_column(Integer, default=7)
    unit_cost_egp: Mapped[float] = mapped_column(Float, default=0)
    wholesale_price_egp: Mapped[float] = mapped_column(Float, default=0)
    retail_price_egp: Mapped[float] = mapped_column(Float, default=0)
    status: Mapped[str] = mapped_column(String(20), default="Active")


class Customer(Base):
    __tablename__ = "customers"
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), primary_key=True)
    customer_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    customer_type: Mapped[str] = mapped_column(String(40), default="")
    governorate: Mapped[str] = mapped_column(String(60), default="")
    preferred_channel: Mapped[str] = mapped_column(String(40), default="")


class Stock(Base):
    __tablename__ = "stock"
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), primary_key=True)
    product_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    stock_on_hand: Mapped[float] = mapped_column(Float, default=0)
    on_order_qty: Mapped[float] = mapped_column(Float, default=0)
    snapshot_date: Mapped[date | None] = mapped_column(Date, nullable=True)


class CalendarDate(Base):
    """A season date confirmed for Egypt: synced from the online holiday calendar or set by an admin.
    Dates not stored here are computed (see ml/calendar_eg.py)."""
    __tablename__ = "calendar_dates"
    __table_args__ = (Index("ix_calendar_key_year_source", "event_key", "year", "source", unique=True),)
    id: Mapped[int] = mapped_column(primary_key=True)
    event_key: Mapped[str] = mapped_column(String(30))       # ramadan_start | eid_fitr | eid_adha | school_start | ...
    year: Mapped[int] = mapped_column(Integer)
    on_date: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(10))          # synced | admin
    note: Mapped[str] = mapped_column(String(200), default="")
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class CalendarSync(Base):
    """One row per attempt to read the online holiday calendar."""
    __tablename__ = "calendar_syncs"
    id: Mapped[int] = mapped_column(primary_key=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    status: Mapped[str] = mapped_column(String(20))           # ok | failed | off
    dates_found: Mapped[int] = mapped_column(Integer, default=0)
    dates_changed: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")


class MarketValue(Base):
    """The latest value of one economic indicator: dollar, gold, EGX 30 (fetched live), fuel, inflation and
    interest rates (entered by an admin when they are announced). See services/market_data.py."""
    __tablename__ = "market_values"
    key: Mapped[str] = mapped_column(String(30), primary_key=True)
    value: Mapped[float] = mapped_column(Float)
    as_of: Mapped[date] = mapped_column(Date)
    source: Mapped[str] = mapped_column(String(10))          # live | auto (AI read the announcement) | admin | default
    note: Mapped[str] = mapped_column(String(300), default="")  # where it came from (a link for auto values)
    updated_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class MarketPoint(Base):
    """One value per indicator per day, kept for the change over the last month."""
    __tablename__ = "market_points"
    __table_args__ = (Index("ix_market_point_key_day", "key", "day", unique=True),)
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(30))
    day: Mapped[date] = mapped_column(Date)
    value: Mapped[float] = mapped_column(Float)


class ColumnMapping(Base):
    """A file layout the user matched once ("match your columns"); reused for the next file with the same headers."""
    __tablename__ = "column_mappings"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    signature: Mapped[str] = mapped_column(String(32), index=True)
    file_name: Mapped[str] = mapped_column(String(255), default="")
    mapping: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Upload(Base):
    __tablename__ = "uploads"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    file_name: Mapped[str] = mapped_column(String(255))
    kind: Mapped[str] = mapped_column(String(20), default="sales")           # sales | products | suppliers | stock | customers
    detected_format: Mapped[str] = mapped_column(String(40), default="")
    status: Mapped[str] = mapped_column(String(20), default="processing")    # processing | analysed | saved | needs_mapping | failed
    lines: Mapped[int] = mapped_column(Integer, default=0)
    net_sales_egp: Mapped[float] = mapped_column(Float, default=0)
    report: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class UploadBackup(Base):
    """What an upload replaced, so the upload can be undone: earlier sales lines with the same invoice numbers and the
    products the file added, or the product / supplier / stock / customer rows as they were before the file."""
    __tablename__ = "upload_backups"
    id: Mapped[int] = mapped_column(primary_key=True)
    upload_id: Mapped[int] = mapped_column(ForeignKey("uploads.id", ondelete="CASCADE"), index=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class CreditAccount(Base):
    """Someone in the credit book (ليك وعليك): a customer who owes the shop (receivable) or a supplier or person the
    shop owes (payable)."""
    __tablename__ = "credit_accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    side: Mapped[str] = mapped_column(String(10), default="receivable", server_default="receivable")   # receivable | payable
    supplier_id: Mapped[str] = mapped_column(String(40), default="", server_default="")                 # when it is a supplier
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(30), default="")
    note: Mapped[str] = mapped_column(String(300), default="")
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class CreditEntry(Base):
    """One line in the credit book. kind=credit: goods taken (or bought) on credit; kind=payment: money paid back."""
    __tablename__ = "credit_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("credit_accounts.id", ondelete="CASCADE"), index=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10))                 # credit | payment
    amount_egp: Mapped[float] = mapped_column(Float)
    entry_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    note: Mapped[str] = mapped_column(String(300), default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SalesLine(Base):
    __tablename__ = "sales_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    upload_id: Mapped[int | None] = mapped_column(ForeignKey("uploads.id"), nullable=True)
    source: Mapped[str] = mapped_column(String(30), default="")
    record_id: Mapped[str] = mapped_column(String(60))
    original_invoice_id: Mapped[str] = mapped_column(String(60), default="")
    line_type: Mapped[str] = mapped_column(String(12), default="sale")       # sale | return | shipping | discount
    invoice_datetime: Mapped[datetime] = mapped_column(DateTime)
    product_id: Mapped[str] = mapped_column(String(40), default="")
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price_egp: Mapped[float] = mapped_column(Float)
    line_total_egp: Mapped[float] = mapped_column(Float)
    unit_cost_egp: Mapped[float] = mapped_column(Float, default=0)
    customer_id: Mapped[str] = mapped_column(String(40), default="")
    payment_method: Mapped[str] = mapped_column(String(40), default="")
    channel: Mapped[str] = mapped_column(String(40), default="")
    governorate: Mapped[str] = mapped_column(String(60), default="")
    __table_args__ = (Index("ix_sales_store_time", "store_id", "invoice_datetime"),
                      Index("ix_sales_store_record", "store_id", "source", "record_id"))


class ModelRun(Base):
    __tablename__ = "model_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    trigger: Mapped[str] = mapped_column(String(40), default="upload")
    status: Mapped[str] = mapped_column(String(20), default="running")       # running | done | failed
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    today: Mapped[date | None] = mapped_column(Date, nullable=True)
    models: Mapped[dict] = mapped_column(JSON, default=dict)
    backtest: Mapped[list] = mapped_column(JSON, default=list)
    checks: Mapped[dict] = mapped_column(JSON, default=dict)
    seconds: Mapped[dict] = mapped_column(JSON, default=dict)
    info: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str] = mapped_column(Text, default="")


class ForecastRow(Base):
    __tablename__ = "forecasts"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("model_runs.id"), index=True)
    kind: Mapped[str] = mapped_column(String(10), default="forecast")         # forecast | history
    level: Mapped[str] = mapped_column(String(20))
    series: Mapped[str] = mapped_column(String(120))
    week_end: Mapped[date] = mapped_column(Date)
    units: Mapped[float] = mapped_column(Float)
    model: Mapped[str] = mapped_column(String(60), default="")


class ProductRecommendation(Base):
    __tablename__ = "product_recommendations"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("model_runs.id"), index=True)
    product_id: Mapped[str] = mapped_column(String(40))
    description: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(80))
    abc: Mapped[str] = mapped_column(String(2))
    action: Mapped[str] = mapped_column(String(30), index=True)
    reason: Mapped[str] = mapped_column(Text, default="")
    stock_on_hand: Mapped[float] = mapped_column(Float)
    on_order_qty: Mapped[float] = mapped_column(Float)
    fc_4w: Mapped[float] = mapped_column(Float)
    fc_13w: Mapped[float] = mapped_column(Float)
    weeks_of_cover: Mapped[float | None] = mapped_column(Float, nullable=True)
    lead_time_days: Mapped[int] = mapped_column(Integer)
    safety_stock: Mapped[float] = mapped_column(Float)
    reorder_point: Mapped[float] = mapped_column(Float)
    order_qty: Mapped[int] = mapped_column(Integer)
    case_size: Mapped[int] = mapped_column(Integer)
    order_value_egp: Mapped[float] = mapped_column(Float)
    supplier_id: Mapped[str] = mapped_column(String(40), default="")
    supplier_name: Mapped[str] = mapped_column(String(160), default="")
    order_day: Mapped[str] = mapped_column(String(12), default="")
    lost_units_if_ignored: Mapped[int] = mapped_column(Integer, default=0)
    margin_at_risk_egp: Mapped[float] = mapped_column(Float, default=0)
    excess_units: Mapped[int] = mapped_column(Integer, default=0)
    cash_tied_egp: Mapped[float] = mapped_column(Float, default=0)
    suggested_discount_pct: Mapped[float] = mapped_column(Float, default=0)
    discounted_price_egp: Mapped[float] = mapped_column(Float, default=0)
    unit_cost_egp: Mapped[float] = mapped_column(Float, default=0)
    wholesale_price_egp: Mapped[float] = mapped_column(Float, default=0)
    priority_egp: Mapped[float] = mapped_column(Float, default=0)


class PurchasePlanRow(Base):
    __tablename__ = "purchase_plan"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("model_runs.id"), index=True)
    supplier_id: Mapped[str] = mapped_column(String(40))
    supplier_name: Mapped[str] = mapped_column(String(160))
    order_day: Mapped[str] = mapped_column(String(12))
    order_date: Mapped[date] = mapped_column(Date)
    expected_delivery: Mapped[date] = mapped_column(Date)
    products: Mapped[int] = mapped_column(Integer)
    urgent: Mapped[int] = mapped_column(Integer)
    units: Mapped[int] = mapped_column(Integer)
    order_value_egp: Mapped[float] = mapped_column(Float)
    lead_time_days: Mapped[int] = mapped_column(Integer)


class CustomerSegment(Base):
    __tablename__ = "customer_segments"
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("model_runs.id"), index=True)
    customer_id: Mapped[str] = mapped_column(String(40))
    recency_days: Mapped[int] = mapped_column(Integer)
    frequency: Mapped[int] = mapped_column(Integer)
    monetary_egp: Mapped[float] = mapped_column(Float)
    segment: Mapped[str] = mapped_column(String(40), index=True)
    alert_high_value_lapsed: Mapped[bool] = mapped_column(Boolean, default=False)
    favourite_category: Mapped[str] = mapped_column(String(80), default="")
    action: Mapped[str] = mapped_column(String(60), default="")
    message: Mapped[str] = mapped_column(Text, default="")
    suggested_products: Mapped[str] = mapped_column(Text, default="")
    priority_egp: Mapped[float] = mapped_column(Float, default=0)


class ChatMessage(Base):
    __tablename__ = "chat_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    role: Mapped[str] = mapped_column(String(12))            # user | assistant
    content: Mapped[str] = mapped_column(Text)
    sources: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PasswordReset(Base):
    __tablename__ = "password_resets"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)   # only the SHA-256 of the link token is kept
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("model_runs.id"), nullable=True)
    kind: Mapped[str] = mapped_column(String(30))          # urgent_restock | weekly_plan | high_value | seasons | analysis_failed | billing
    level: Mapped[str] = mapped_column(String(12), default="info")   # critical | warning | info | good
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str] = mapped_column(String(200), default="")
    read_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AlertDelivery(Base):
    """Every email or WhatsApp message the system tried to send, and what happened."""
    __tablename__ = "alert_deliveries"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int | None] = mapped_column(ForeignKey("stores.id"), nullable=True, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("model_runs.id"), nullable=True)
    channel: Mapped[str] = mapped_column(String(12))       # email | whatsapp
    kind: Mapped[str] = mapped_column(String(30), default="alerts")   # alerts | password_reset | billing
    recipient: Mapped[str] = mapped_column(String(200))
    subject: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(20))        # sent | failed | not_configured
    error: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Invoice(Base):
    __tablename__ = "invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    number: Mapped[str] = mapped_column(String(30), unique=True)
    plan: Mapped[str] = mapped_column(String(20))
    billing_cycle: Mapped[str] = mapped_column(String(10), default="monthly")   # monthly | annual
    months: Mapped[int] = mapped_column(Integer, default=1)
    amount_egp: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(24), default="awaiting_payment")   # awaiting_payment | awaiting_confirmation | paid | cancelled
    payment_method: Mapped[str] = mapped_column(String(30), default="")
    payment_reference: Mapped[str] = mapped_column(String(80), default="")
    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    confirmed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Integration(Base):
    """A connection to the shop's own Shopify store or Odoo database. The secret is kept encrypted (services/connect/vault.py)."""
    __tablename__ = "integrations"
    __table_args__ = (Index("ix_integration_store_kind", "store_id", "kind", unique=True),)
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"))
    kind: Mapped[str] = mapped_column(String(12))                  # shopify | odoo
    address: Mapped[str] = mapped_column(String(200))              # my-shop.myshopify.com | https://company.odoo.com
    account: Mapped[dict] = mapped_column(JSON, default=dict)      # not secret: client_id, or database, login and api
    secret_enc: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(12), default="new")  # new | syncing | ok | failed
    error: Mapped[str] = mapped_column(Text, default="")
    synced_to: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)      # orders changed up to here are in (UTC)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    report: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ProductVariant(Base):
    """Size and colour of a product code. style groups the codes that are the same garment."""
    __tablename__ = "product_variants"
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), primary_key=True)
    product_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    style: Mapped[str] = mapped_column(String(200), index=True)
    size: Mapped[str] = mapped_column(String(30), default="")
    colour: Mapped[str] = mapped_column(String(40), default="")


class StoreCost(Base):
    """What selling costs besides the goods: shipping, packaging, payment fees, ads and fixed costs."""
    __tablename__ = "store_costs"
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class Delivery(Base):
    """One online order and how its delivery ended. No names, phones or addresses are kept: only the area."""
    __tablename__ = "deliveries"
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), primary_key=True)
    order_id: Mapped[str] = mapped_column(String(60), primary_key=True)
    source: Mapped[str] = mapped_column(String(20), default="")            # shopify | file
    order_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12), default="pending")     # pending | delivered | refused
    cod: Mapped[bool] = mapped_column(Boolean, default=True)
    value_egp: Mapped[float] = mapped_column(Float, default=0)
    governorate: Mapped[str] = mapped_column(String(60), default="")
    customer_id: Mapped[str] = mapped_column(String(40), default="")
    items: Mapped[list] = mapped_column(JSON, default=list)                # [[product_id, units], ...]


class SupplierContact(Base):
    """WhatsApp number of a supplier. Kept apart from the supplier list, so a new supplier file does not erase it."""
    __tablename__ = "supplier_contacts"
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), primary_key=True)
    supplier_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    phone: Mapped[str] = mapped_column(String(30), default="")


class PurchaseOrder(Base):
    """An order to a supplier: drafted from the purchase plan, checked by a person, then sent by that person."""
    __tablename__ = "purchase_orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    store_id: Mapped[int] = mapped_column(ForeignKey("stores.id"), index=True)
    number: Mapped[str] = mapped_column(String(20))
    supplier_id: Mapped[str] = mapped_column(String(40), default="")
    supplier_name: Mapped[str] = mapped_column(String(160), default="")
    status: Mapped[str] = mapped_column(String(12), default="draft")       # draft | sent | received | cancelled
    lines: Mapped[list] = mapped_column(JSON, default=list)                # [{product_id, description, qty, unit_cost_egp}]
    total_egp: Mapped[float] = mapped_column(Float, default=0)
    note: Mapped[str] = mapped_column(String(300), default="")
    odoo_ref: Mapped[str] = mapped_column(String(40), default="", server_default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    received_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
