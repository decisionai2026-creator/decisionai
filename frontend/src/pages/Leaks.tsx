// Money leaks (profit leakage detector): where the shop is losing money, in EGP, and what to do about each leak.
// Lost money (below cost, big discounts, returns) is counted for the chosen period; money at risk (running out,
// stuck stock, late payments) is as of today.
import { useState } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { Count, Reveal } from '../components/motion';
import { Card, KpiCard, PageHeader, Pill, Tabs } from '../components/ui';
import { day, egp, num, pct } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { Link } from '../lib/router';
import { useApi } from '../lib/useApi';

type Item = Record<string, string | number>;
interface Leak { key: string; kind: 'lost' | 'risk'; amount_egp: number; count: number; products: number; link: string; items: Item[] }
interface Leakage { days: number; start: string; end: string; sales_egp: number; lost_egp: number; at_risk_egp: number; lost_pct_of_sales: number; leaks: Leak[] }

const ICON: Record<string, string> = {
  below_cost: 'M12 3v18M7 8l5-5 5 5M5 21h14', deep_discounts: 'M19 5L5 19M7 7h.01M17 17h.01',
  returns: 'M9 14L4 9l5-5M4 9h11a5 5 0 0 1 0 10h-3', stockouts: 'M21 8l-9-5-9 5 9 5 9-5zM3 8v8l9 5 9-5V8',
  stuck_stock: 'M12 8v4l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z', late_payments: 'M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3V4zM9 8h6M9 11h4',
};
const TITLE: Record<string, string> = {
  below_cost: 'Sold below cost', deep_discounts: 'Big discounts', returns: 'Returns',
  stockouts: 'Best sellers running out', stuck_stock: 'Cash stuck in slow stock', late_payments: 'Late customer payments',
};
const FIX: Record<string, string> = {
  below_cost: 'Check these prices and the cost in your product file. Sell below cost only to clear dead stock.',
  deep_discounts: 'Try a discount in What if before giving it, so you know what it costs you.',
  returns: 'Check the quality and the description of the products that come back most.',
  stockouts: 'Order them now from the urgent restock list, before customers go elsewhere.',
  stuck_stock: 'Discount or clear these products to free the cash for products that sell.',
  late_payments: 'Send a friendly WhatsApp reminder from the credit book.',
};
const GO: Record<string, string> = {
  below_cost: 'Open inventory actions', deep_discounts: 'Open What if', returns: 'Open sales', stockouts: 'Open urgent restock',
  stuck_stock: 'Open inventory actions', late_payments: 'Open the credit book',
};

function explain(l: Leak, t: (k: string, v?: Record<string, string | number>) => string) {
  switch (l.key) {
    case 'below_cost': return t('{n} sales of {p} products were sold for less than they cost you.', { n: num(l.count), p: num(l.products) });
    case 'deep_discounts': return t('{n} sales of {p} products were at least 20% below their usual price.', { n: num(l.count), p: num(l.products) });
    case 'returns': return t('{n} items came back; {p} products are returned more than 5% of the time.', { n: num(l.count), p: num(l.products) });
    case 'stockouts': return t('{n} products that sell well will run out before the next delivery. This is the profit you would lose.', { n: num(l.count) });
    case 'stuck_stock': return t('{n} products are not selling or have far more stock than needed.', { n: num(l.count) });
    case 'late_payments': return t('{n} customers are past the date they promised to pay.', { n: num(l.count) });
    default: return '';
  }
}

function ItemsTable({ l }: { l: Leak }) {
  const { t, lang } = useI18n();
  const money = (v: unknown) => egp(Number(v), lang, false);
  const all: Record<string, [string, string, (r: Item) => string][]> = {
    below_cost: [['Product', '', (r: Item) => String(r.product)], ['Sold at', 'num', (r: Item) => money(r.avg_price)], ['Cost', 'num', (r: Item) => money(r.cost)], ['Lost', 'num', (r: Item) => money(r.loss_egp)]],
    deep_discounts: [['Product', '', (r: Item) => String(r.product)], ['Sold at', 'num', (r: Item) => money(r.avg_price)], ['Usual price', 'num', (r: Item) => money(r.usual_price)], ['Given away', 'num', (r: Item) => money(r.lost_egp)]],
    returns: [['Product', '', (r: Item) => String(r.product)], ['Returned', 'num', (r: Item) => num(Number(r.returned_units))], ['Return rate', 'num', (r: Item) => pct(Number(r.rate_pct))], ['Value', 'num', (r: Item) => money(r.value_egp)]],
    stockouts: [['Product', '', (r: Item) => String(r.product)], ['In stock', 'num', (r: Item) => num(Number(r.stock_on_hand))], ['Order', 'num', (r: Item) => num(Number(r.order_qty))], ['Profit at risk', 'num', (r: Item) => money(r.margin_at_risk_egp)]],
    stuck_stock: [['Product', '', (r: Item) => String(r.product)], ['Action', '', (r: Item) => t(String(r.action))], ['Extra units', 'num', (r: Item) => num(Number(r.excess_units))], ['Cash stuck', 'num', (r: Item) => money(r.cash_tied_egp)]],
    late_payments: [['Customer', '', (r: Item) => String(r.name)], ['Days late', 'num', (r: Item) => num(Number(r.days_overdue))], ['Late', 'num', (r: Item) => money(r.overdue_egp)]],
  };
  const cols = all[l.key] ?? [];
  return (
    <div className="table-wrap">
      <table>
        <thead><tr>{cols.map(([h, c]) => <th key={h} className={c}>{t(h)}</th>)}</tr></thead>
        <tbody>{l.items.map((r, i) => <tr key={i}>{cols.map(([h, c, f]) => <td key={h} className={c + (h === 'Product' || h === 'Customer' ? ' strong' : '')}>{f(r)}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

export function LeaksPage() {
  const { t, lang } = useI18n();
  const [days, setDays] = useState('90');
  const { data, error, loading, reload } = useApi<Leakage>(`/api/leakage?days=${days}`);
  const tabs = <Tabs label={t('Period')} value={days} onChange={setDays}
    options={[{ value: '30', label: t('Last 30 days') }, { value: '90', label: t('Last 90 days') }, { value: '365', label: t('Last 12 months') }]} />;
  if (loading && !data) return <><PageHeader title={t('Money leaks')} actions={tabs} /><LoadingState /></>;
  if (error) return <><PageHeader title={t('Money leaks')} actions={tabs} /><ErrorState status={error.status} message={error.message} onRetry={reload} /></>;
  if (!data) return null;
  const top = data.leaks[0];
  return (
    <>
      <PageHeader title={t('Money leaks')} subtitle={t('Where your shop is losing money, and what to do about it.')} actions={tabs} />
      <div className="grid grid-4">
        <KpiCard label={t('Lost in this period')} value={<Count value={data.lost_egp} format={(v) => egp(v, lang)} />}
          note={t('{p} of your sales · {from} – {to}', { p: pct(data.lost_pct_of_sales), from: day(data.start, lang), to: day(data.end, lang, { year: true }) })} />
        <KpiCard label={t('At risk now')} value={<Count value={data.at_risk_egp} format={(v) => egp(v, lang)} />}
          note={t('Running out, stuck stock and late payments')} />
        <KpiCard label={t('Leaks found')} value={<Count value={data.leaks.length} format={(v) => num(v)} />}
          note={t('Checked: prices, discounts, returns, stock and payments')} />
        <KpiCard label={t('Biggest leak')} value={<span className="kpi-text">{top ? t(TITLE[top.key]) : t('None')}</span>} note={top ? egp(top.amount_egp, lang) : t('Nothing to fix right now')} />
      </div>
      {data.leaks.length === 0 && <Card title={t('No leaks found')}><p className="muted">{t('Nothing to fix right now. We check again after every upload.')}</p></Card>}
      {data.leaks.map((l, i) => (
        <Reveal key={l.key} delay={i * 80}>
          <Card title={
            <span className="leak-title">
              <span className={`leak-icon ${l.kind}`}><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICON[l.key]} /></svg></span>
              {t(TITLE[l.key])}
              <Pill tone={l.kind === 'lost' ? 'critical' : 'warning'}>{l.kind === 'lost' ? t('Lost') : t('At risk')}</Pill>
            </span>} right={<span className="leak-amount">{egp(l.amount_egp, lang, false)}</span>}>
            <p>{explain(l, t)}</p>
            <p className="leak-fix"><b>{t('What to do:')}</b> {t(FIX[l.key])}</p>
            <ItemsTable l={l} />
            <Link to={l.link} className="btn btn-small">{t(GO[l.key])} →</Link>
          </Card>
        </Reveal>
      ))}
      <p className="muted small">{t('Lost money is counted for the chosen period. Money at risk is as of today, from the latest analysis and the credit book.')}</p>
    </>
  );
}
