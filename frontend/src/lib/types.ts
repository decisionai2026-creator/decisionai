// Shapes returned by the Decisionai API (backend/app/routers).

export type Role = 'owner' | 'manager' | 'staff' | 'admin';

export interface User {
  id: number;
  name: string;
  email: string;
  role: Role;
  store_id: number;
  store_name: string | null;
  plan?: string | null;
  avatar?: string;
  preferences: { language?: 'en' | 'ar'; theme?: 'light' | 'dark'; phone?: string; guide_done?: boolean };
}

export interface Profile extends User { phone: string; last_active: string | null; member_since: string | null }

export type Channels = { email: boolean; whatsapp: boolean };

export interface NotificationItem {
  id: number; kind: string; level: 'critical' | 'warning' | 'info' | 'good'; title: string; body: string; link: string;
  read: boolean; created_at: string | null;
}

export interface Delivery { channel: 'email' | 'whatsapp'; kind: string; recipient: string; subject?: string; status: 'sent' | 'failed' | 'not_configured'; error?: string; created_at: string | null }

export interface NotificationsData {
  unread: number; items: NotificationItem[]; channels: Channels; channels_available: Channels; deliveries: Delivery[];
}

export interface PlanInfo { name: string; price_egp: number; annual_price_egp: number; for: string; features: string[] }

export interface Invoice {
  id: number; number: string; plan: string; billing_cycle: 'monthly' | 'annual'; months: number; amount_egp: number;
  status: 'awaiting_payment' | 'awaiting_confirmation' | 'paid' | 'cancelled'; payment_method: string; payment_reference: string;
  period_start: string | null; period_end: string | null; created_at: string | null; paid_at: string | null;
}

export interface Billing {
  plan: string; paid_until: string | null; plans: PlanInfo[]; invoices: Invoice[];
  payment_methods: { instapay: string; bank_transfer: string; wallet: string }; can_manage: boolean; can_confirm: boolean;
  online_payment?: { enabled: boolean; test_mode: boolean };
}

export interface Session { token: string; user: User }

export interface Point { week_end: string; units: number }

export type ActionName = 'Restock – urgent' | 'Restock' | 'Promote' | 'Discount – overstock' | 'Clear – dead stock' | 'No action';
export type ActionSlug = 'urgent' | 'restock' | 'promote' | 'discount' | 'clear' | 'none';

export interface ActionSummary {
  action: ActionName;
  products: number;
  order_value_egp: number;
  margin_at_risk_egp: number;
  cash_tied_egp: number;
}

export interface SeasonEvent { event: string; start: string; end: string; expected_date: boolean; source?: string }

/** Admin screen: season dates and where each one comes from (admin > synced > official > computed). */
export interface CalendarDateRow { key: string; label: string; year: number; date: string; source: 'admin' | 'synced' | 'official' | 'computed'; computed: string | null }
export interface CalendarData {
  dates: CalendarDateRow[]; can_edit: boolean;
  sync: { feed: boolean; every_hours: number; last_sync: { at: string; status: string; found: number; changed: number; error: string } | null };
}

export interface Overview {
  data_up_to: string;
  forecast_weeks: string[];
  kpis: {
    period_label: string;
    sales_ytd_egp: number;
    sales_growth_pct: number | null;
    units_growth_pct: number | null;
    gross_margin_pct: number | null;
    revenue_12m_egp: number;
    stock_value_egp: number;
    dead_stock_share_pct: number | null;
    purchase_plan_egp: number;
    products_to_order: number;
    suppliers_to_order: number;
  };
  actions: ActionSummary[];
  season_alert: SeasonEvent | null;
  rising_categories: Record<string, number>;
  chart: { history: Point[]; forecast: Point[]; model: string };
  restock_urgent: {
    product_id: string; description: string; category: string; weeks_of_cover: number | null;
    lead_time_days: number; order_qty: number; supplier_name: string; order_day: string;
  }[];
}

export interface Accuracy {
  level: string; model: string; wape: number; total_error: number; baseline: string;
  baseline_wape: number; baseline_total_error: number; test_weeks: string;
}

export interface Forecasts {
  data_up_to: string;
  series: string;
  series_options: string[];
  history: Point[];
  forecast: Point[];
  model: string;
  accuracy: Accuracy | null;
  by_category: { category: string; last_13_weeks: number; next_13_weeks: number; change_pct: number | null; model: string }[];
  top_products: { series: string; next_13_weeks: number }[];
  upcoming_events: SeasonEvent[];
}

export interface Recommendation {
  product_id: string; description: string; category: string; abc: string; action: ActionName; reason: string;
  stock_on_hand: number; on_order_qty: number; fc_4w: number; fc_13w: number; weeks_of_cover: number | null;
  lead_time_days: number; safety_stock: number; reorder_point: number; order_qty: number; case_size: number;
  order_value_egp: number; supplier_id: string; supplier_name: string; order_day: string; lost_units_if_ignored: number;
  margin_at_risk_egp: number; excess_units: number; cash_tied_egp: number; suggested_discount_pct: number;
  wholesale_price_egp: number; discounted_price_egp: number; unit_cost_egp: number;
}

export interface InventoryActions {
  data_up_to: string;
  action: ActionSlug;
  counts: Record<ActionSlug, number>;
  total: number;
  page: number;
  page_size: number;
  items: Recommendation[];
  highlights: Record<'discount' | 'clear' | 'promote', Recommendation | null>;
}

export interface PlanRow {
  supplier_id: string; supplier_name: string; order_day: string; order_date: string; expected_delivery: string;
  products: number; urgent: number; units: number; order_value_egp: number; lead_time_days: number;
  owed_egp?: number; owed_overdue_egp?: number;
}

export interface Customers {
  data_up_to: string;
  total: number;
  high_value_lapsed: number;
  segments: { segment: string; customers: number; past_spend_egp: number; action: string; message: string }[];
  contacts: {
    customer_id: string; segment: string; alert_high_value_lapsed: boolean; recency_days: number; frequency: number;
    monetary_egp: number; favourite_category: string; action: string; message: string; suggested_products: string;
    preferred_channel: string;
  }[];
}

export interface SalesSummary {
  data_up_to: string;
  period_label: string;
  sales_ytd_egp: number;
  sales_growth_pct: number | null;
  units_growth_pct: number | null;
  revenue_12m_egp: number;
  gross_margin_pct: number | null;
  monthly_sales: { month: string; sales_egp: number }[];
  sales_by_category: { category: string; sales_egp: number }[];
  sales_by_channel: { channel: string; sales_egp: number }[];
  registered_sales_share_pct: number | null;
  customers_12m: number;
  invoices_12m: number;
}

export interface UploadRecord {
  id: number; file_name: string; kind: string; detected_format: string; status: string; lines: number;
  net_sales_egp: number; error: string; created_at: string;
  report: { issues_fixed?: number; issues?: Record<string, number>; rows_read?: number; lines_out?: number;
            checks?: { matches_report_total?: boolean; report_total_egp?: number; new_products?: number; columns_used?: Record<string, string>;
                       ai_reader_note?: string };
            rows_saved?: number; rows_skipped?: number; ai_reader_note?: string;
            insights?: FileInsights; ai_note?: { en: string; ar: string } } & Partial<MappingRequest>;
}

export interface FileInsights {
  first_day: string; last_day: string; days_with_sales: number; invoices: number; lines: number; units: number;
  net_sales_egp: number; returns_egp: number; best_day: { date: string; sales_egp: number };
  top_products: { name: string; units: number; sales_egp: number }[]; main_payment: string;
}

/** Sent back when Decisionai is not sure which column is which ("match your columns"). */
export interface MappingRequest {
  needs_mapping: true; signature: string; columns: string[]; guesses: Record<string, string>; missing: string[];
  read_as: string; sample: string[][]; rows_read: number; ai_note?: string;
  roles: { role: string; en: string; ar: string; required: boolean }[];
}

export interface SavedMapping { id: number; file_name: string; mapping: Record<string, string>; created_at: string }

export interface ChatMessage { role: 'user' | 'assistant'; content: string; sources?: string }

export interface AdminOverview {
  model_health: Accuracy[];
  models: Record<string, string>;
  last_run: { id: number; status: string; started_at: string; finished_at: string | null; seconds: Record<string, number>; error: string; trigger: string } | null;
  checks: Record<string, boolean>;
  data_up_to: string | null;
  users: { id: number; name: string; email: string; role: Role; is_active: boolean; last_active: string | null }[];
  uploads: { file_name: string; status: string; created_at: string }[];
  runs_total: number;
  alerts?: { channels_available: Channels; deliveries: Delivery[] };
  payments_to_confirm?: number;
}

export interface SettingsData {
  store: { name: string; business_type: string; city: string; phone: string; currency: string; week_ends_on: string; plan: string };
  preferences: { language: 'en' | 'ar'; theme: 'light' | 'dark'; notifications: Record<string, boolean>; channels: Channels };
  channels_available: Channels;
  phone: string;
}

export type ReportPeriod = 'week' | 'month' | 'year';
export interface ReportTotals {
  sales_egp: number; orders: number; units: number; avg_order_egp: number | null; gross_profit_egp: number;
  gross_margin_pct: number | null; customers: number; new_customers: number; returns_egp: number;
}
export interface Report {
  period: ReportPeriod; empty: boolean; data_up_to: string; start: string; end: string; label: string; partial: boolean;
  days_covered: number; previous_start: string | null; next_start: string | null; totals: ReportTotals;
  previous: ReportTotals | null; last_year: ReportTotals | null;
  change_pct: Record<'sales_egp' | 'orders' | 'units' | 'avg_order_egp' | 'gross_profit_egp' | 'customers', number | null> | null;
  last_year_change_pct: Record<'sales_egp' | 'orders' | 'gross_profit_egp', number | null> | null;
  breakdown: { date: string; key: string; sales_egp: number; future: boolean }[];
  top_products: { product_id: string; description: string; sales_egp: number; units: number }[];
  by_category: { category: string; sales_egp: number; change_pct: number | null }[];
  by_channel: { channel: string; sales_egp: number }[];
  by_payment: { method: string; sales_egp: number }[];
  highlights: { key: string; values: Record<string, string | number> }[];
  periods: { start: string; end: string; en: string }[];
}

// Market data (services/market_data.py)
export type MarketIndicator = {
  key: string; label: string; unit: string; live: boolean; decimals: number;
  value: number | null; as_of: string | null; source: 'live' | 'auto' | 'admin' | 'default' | null; note: string;
  change_pct: number | null; change_pts: number | null; change_since: string | null; stale: boolean; history: { day: string; value: number }[];
};
export type MarketImpact = {
  profile: { business_type: string; group: string; usd: number; fuel: number; gold: number; capped: boolean; wait: number; credit: number; lag_weeks: number; tip: string };
  items: { kind: string; tone: 'bad' | 'warning' | 'good' | 'info'; egp: number | null; pct: number | null; en: string; ar: string }[];
  plan_egp: number | null; stock_egp: number | null; note: string;
};

export type MarketData = {
  indicators: MarketIndicator[]; live: boolean; every_minutes: number; last_sync: string | null;
  results: Record<string, string>; attribution: { label: string; url: string };
  auto_check: boolean; check_every_hours: number; last_check: string | null; check_results: Record<string, string>;
};
