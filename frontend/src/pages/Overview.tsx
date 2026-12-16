// Figma: Overview (5:51)
import { ErrorState, LoadingState } from '../components/Layout';
import { LineChart } from '../components/LineChart';
import { ActionCard, Alert, Card, KpiCard, PageHeader, type ActionTone } from '../components/ui';
import { useAuth } from '../lib/auth';
import { day, egp, num, pct, title } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { Count } from '../components/motion';
import { HealthScoreCard } from '../components/HealthScore';
import { MarketCard } from '../components/MarketCard';
import { BusinessImpact } from '../components/BusinessImpact';
import { Link } from '../lib/router';
import type { ActionName, ActionSlug, Overview } from '../lib/types';
import { useApi } from '../lib/useApi';

export const ACTION_META: Record<ActionName, { slug: ActionSlug; tone: ActionTone }> = {
  'Restock – urgent': { slug: 'urgent', tone: 'critical' },
  'Restock': { slug: 'restock', tone: 'info' },
  'Promote': { slug: 'promote', tone: 'serious' },
  'Discount – overstock': { slug: 'discount', tone: 'warning' },
  'Clear – dead stock': { slug: 'clear', tone: 'neutral' },
  'No action': { slug: 'none', tone: 'neutral' },
};

function greeting(): string {
  const h = new Date().getHours();
  return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening';
}

export function OverviewPage() {
  const { t, lang } = useI18n();
  const { user } = useAuth();
  const { data, error, loading, reload } = useApi<Overview>('/api/overview');
  if (loading && !data) return <LoadingState />;
  if (error) return <ErrorState status={error.status} message={error.message} onRetry={reload} />;
  if (!data) return null;
  const k = data.kpis;
  const by = Object.fromEntries(data.actions.map((a) => [a.action, a])) as Record<ActionName, Overview['actions'][number] | undefined>;
  const card = (name: ActionName, title: string, note: string) => {
    const a = by[name];
    return <ActionCard key={name} tone={ACTION_META[name].tone} title={t(title)} count={<Count value={a?.products ?? 0} format={(v) => num(v)} />} note={note}
      href={`#/inventory?action=${ACTION_META[name].slug}`} />;
  };
  const rising = Object.entries(data.rising_categories).slice(0, 3).map(([c, v]) => `${c} (${pct(v, true, 0)})`).join(', ');
  return (
    <>
      <PageHeader
        title={`${t(greeting())}, ${user?.name.split(' ')[0] ?? ''}`}
        subtitle={t('Data up to {date} · plan for the next 13 weeks', { date: day(data.data_up_to, lang, { weekday: true, year: true }) })}
        actions={<a className="btn btn-primary" href="#/upload">{t("Upload this week's sales")}</a>}
      />
      {data.season_alert && (
        <Alert tone="warning">
          <b>{t('{event} starts {date}.', { event: data.season_alert.event, date: day(data.season_alert.start, lang, { weekday: true }) })}</b>{' '}
          {rising && t('{cats} are forecast to rise.', { cats: rising })} {t('Orders with long lead times must go out this week.')}
        </Alert>
      )}
      <HealthScoreCard />
      <MarketCard />
      <BusinessImpact />
      <div className="grid grid-4">
        <KpiCard label={t('Sales growth, {period}', { period: k.period_label })} value={<Count value={k.sales_growth_pct} format={(v) => pct(v, true)} />}
          note={t('Units {v} on last year', { v: pct(k.units_growth_pct, true) })} />
        <KpiCard label={t('Gross margin')} value={<Count value={k.gross_margin_pct} format={(v) => pct(v)} />} note={t('Last 12 months')} />
        <KpiCard label={t('Stock value at cost')} value={<Count value={k.stock_value_egp} format={(v) => egp(v, lang)} />}
          note={t('{v}% unsold for 90 days', { v: num(k.dead_stock_share_pct, 1) })} />
        <KpiCard label={t('Purchase plan this week')} value={<Count value={k.purchase_plan_egp} format={(v) => egp(v, lang)} />}
          note={t('{p} products · {s} suppliers', { p: num(k.products_to_order), s: num(k.suppliers_to_order) })} />
      </div>
      <div className="grid grid-4">
        {card('Restock – urgent', 'Restock – urgent', t('{v} profit at risk', { v: egp(by['Restock – urgent']?.margin_at_risk_egp ?? 0, lang) }))}
        {card('Promote', 'Promote', t('Rising before the season'))}
        {card('Discount – overstock', 'Discount overstock', t('{v} cash tied up', { v: egp(by['Discount – overstock']?.cash_tied_egp ?? 0, lang) }))}
        {card('Clear – dead stock', 'Clear dead stock', t('{v} at cost', { v: egp(by['Clear – dead stock']?.cash_tied_egp ?? 0, lang) }))}
      </div>
      <div className="split">
        <Card title={t('Units sold per week and forecast')} right={<span className="muted small">{t('Store total · {model}', { model: data.chart.model })}</span>}>
          <LineChart history={data.chart.history.slice(-26)} forecast={data.chart.forecast} />
        </Card>
        <Card title={t('Restock urgently')} right={<Link to="/inventory?action=urgent">{t('View all {n} →', { n: num(by['Restock – urgent']?.products ?? 0) })}</Link>}>
          <div className="table-wrap">
            <table>
              <thead><tr><th>{t('Product')}</th><th className="num">{t('Left')}</th><th className="num">{t('Order')}</th></tr></thead>
              <tbody>
                {data.restock_urgent.slice(0, 6).map((r) => (
                  <tr key={r.product_id}>
                    <td><div className="strong">{title(r.description)}</div><div className="muted small">{r.supplier_name} · {r.order_day}</div></td>
                    <td className="num crit" style={{ whiteSpace: 'nowrap' }}>{r.weeks_of_cover === null ? '–' : `${num(r.weeks_of_cover, 1)} ${t('wk')}`}</td>
                    <td className="num strong">{num(r.order_qty)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      </div>
    </>
  );
}
