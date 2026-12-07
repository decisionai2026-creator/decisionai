// Sales summary: monthly sales, categories and channels.
import { ErrorState, LoadingState } from '../components/Layout';
import { useWidth } from '../components/LineChart';
import { BarList, Card, KpiCard, PageHeader } from '../components/ui';
import { day, egp, monthLabel, num, pct } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { Count } from '../components/motion';
import type { SalesSummary } from '../lib/types';
import { useApi } from '../lib/useApi';

function MonthlyBars({ rows }: { rows: { month: string; sales_egp: number }[] }) {
  const { lang } = useI18n();
  const [box, W] = useWidth();
  const H = 220, L = 8, B = 24, T = 18;
  const max = Math.max(1, ...rows.map((r) => r.sales_egp));
  const bw = (W - L * 2) / Math.max(1, rows.length);
  return (
    <div className="chart" ref={box}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Monthly sales" style={{ direction: 'ltr' }}>
        {rows.map((r, i) => {
          const h = ((H - T - B) * r.sales_egp) / max;
          const x = L + i * bw + 4;
          return (
            <g key={r.month}>
              <rect className="grow-bar" style={{ animationDelay: `${i * 45}ms` }} x={x} y={H - B - h} width={bw - 8} height={h} rx="4" fill="var(--accent-default)">
                <title>{`${monthLabel(r.month, lang)}: ${egp(r.sales_egp, lang, false)}`}</title>
              </rect>
              <text x={x + (bw - 8) / 2} y={H - 8} textAnchor="middle" fontSize="11" fill="var(--text-muted)">{monthLabel(r.month, lang)}</text>
              {i === rows.length - 1 && (
                <text x={x + (bw - 8) / 2} y={H - B - h - 5} textAnchor="middle" fontSize="11" fill="var(--text-secondary)">{egp(r.sales_egp, lang)}</text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function SalesPage() {
  const { t, lang } = useI18n();
  const { data, error, loading, reload } = useApi<SalesSummary>('/api/sales');
  if (loading && !data) return <LoadingState />;
  if (error) return <ErrorState status={error.status} message={error.message} onRetry={reload} />;
  if (!data) return null;
  return (
    <>
      <PageHeader title={t('Sales')} subtitle={t('Data up to {date} · plan for the next 13 weeks', { date: day(data.data_up_to, lang, { year: true }) })} />
      <div className="grid grid-4">
        <KpiCard label={t('Sales growth, {period}', { period: data.period_label })} value={<Count value={data.sales_growth_pct} format={(v) => pct(v, true)} />}
          note={t('Units {v} on last year', { v: pct(data.units_growth_pct, true) })} />
        <KpiCard label={t('Last 12 months')} value={<Count value={data.revenue_12m_egp} format={(v) => egp(v, lang)} />} note={`${num(data.invoices_12m)} ${t('Orders')}`} />
        <KpiCard label={t('Gross margin')} value={<Count value={data.gross_margin_pct} format={(v) => pct(v)} />} note={t('Last 12 months')} />
        <KpiCard label={t('Customers')} value={<Count value={data.customers_12m} format={(v) => num(v)} />} note={`${pct(data.registered_sales_share_pct)} · ${t('Sales')}`} />
      </div>
      <Card title={t('Last 12 months')}><MonthlyBars rows={data.monthly_sales.slice(-12)} /></Card>
      <div className="split-even">
        <Card title={t('By category')}>
          <BarList rows={data.sales_by_category.map((c) => ({ label: c.category, value: c.sales_egp }))} format={(v) => egp(v, lang)} />
        </Card>
        <Card title={t('Channel')}>
          <BarList rows={data.sales_by_channel.map((c) => ({ label: c.channel, value: c.sales_egp }))} format={(v) => egp(v, lang)} />
        </Card>
      </div>
    </>
  );
}
