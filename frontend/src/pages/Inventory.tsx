// Figma: Inventory actions (6:341)
import { useEffect, useState } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { Button, Card, PageHeader, Pill, Tabs, Toast } from '../components/ui';
import { api } from '../lib/api';
import { day, egp, num, pct, title } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { Link } from '../lib/router';
import { navigate, useRoute } from '../lib/router';
import type { ActionSlug, InventoryActions, PlanRow, Recommendation } from '../lib/types';
import { useApi } from '../lib/useApi';

const TABS: { slug: ActionSlug; label: string }[] = [
  { slug: 'urgent', label: 'Restock – urgent' }, { slug: 'restock', label: 'Restock' }, { slug: 'promote', label: 'Promote' },
  { slug: 'discount', label: 'Discount – overstock' }, { slug: 'clear', label: 'Clear – dead stock' }, { slug: 'none', label: 'No action' },
];

export function InventoryPage() {
  const { t, lang } = useI18n();
  const { query } = useRoute();
  const action = (TABS.find((x) => x.slug === query.get('action'))?.slug ?? 'urgent') as ActionSlug;
  const [q, setQ] = useState('');
  const [debounced, setDebounced] = useState('');
  const [page, setPage] = useState(1);
  const [toast, setToast] = useState<string | null>(null);
  useEffect(() => { const id = setTimeout(() => setDebounced(q.trim()), 300); return () => clearTimeout(id); }, [q]);
  useEffect(() => setPage(1), [action, debounced]);
  const { data, error, loading, reload } = useApi<InventoryActions>(
    `/api/inventory/actions?action=${action}&q=${encodeURIComponent(debounced)}&page=${page}`);
  const plan = useApi<{ total_egp: number; suppliers: PlanRow[] }>('/api/inventory/purchase-plan');
  const download = (path: string, name: string) => api.download(path, name).catch((e: Error) => setToast(e.message));
  if (loading && !data) return <LoadingState />;
  if (error) return <ErrorState status={error.status} message={error.message} onRetry={reload} />;
  if (!data) return null;
  const pages = Math.max(1, Math.ceil(data.total / data.page_size));
  const buying = action === 'urgent' || action === 'restock';
  const selling = action === 'discount' || action === 'clear';
  return (
    <>
      <PageHeader
        title={t('Inventory actions')}
        subtitle={t('Every product checked against forecast, stock, lead time and margin')}
        actions={<>
          <Button onClick={() => download('/api/inventory/export', 'decisionai_recommendations.xlsx')}>{t('Export all')}</Button>
          <Button variant="primary" onClick={() => download('/api/inventory/purchase-plan/export', 'decisionai_purchase_plan.xlsx')}>{t('Export purchase plan')}</Button>
        </>}
      />
      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between' }}>
        <Tabs label={t('Inventory actions')} value={action} onChange={(v) => navigate(`/inventory?action=${v}`)}
          options={TABS.map((x) => ({ value: x.slug, label: <>{t(x.label)} <span className="muted num">{num(data.counts[x.slug] ?? 0)}</span></> }))} />
        <input className="input" style={{ maxWidth: 260 }} type="search" placeholder={t('Search products')} aria-label={t('Search products')}
          value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <Card>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>{t('Product')}</th><th className="num">{t('In stock')}</th><th className="num">{t('Weeks left')}</th>
                {buying && <><th className="num">{t('Delivery')}</th><th className="num">{t('Order')}</th><th>{t('Supplier · day')}</th></>}
                {selling && <><th className="num">{t('Discount')}</th><th className="num">{t('Cash tied')}</th></>}
                <th>{t('Why')}</th>
              </tr>
            </thead>
            <tbody>
              {data.items.length === 0 && <tr><td colSpan={8} className="muted">{t('Nothing here right now.')}</td></tr>}
              {data.items.map((r: Recommendation) => (
                <tr key={r.product_id}>
                  <td><div className="strong">{title(r.description)}</div><div className="muted small">{r.product_id} · {r.category} · <Pill tone="neutral">{r.abc}</Pill></div></td>
                  <td className="num">{num(r.stock_on_hand)}</td>
                  <td className={`num ${action === 'urgent' ? 'crit' : ''}`}>{r.weeks_of_cover === null ? '–' : num(r.weeks_of_cover, 1)}</td>
                  {buying && <>
                    <td className="num">{num(r.lead_time_days)}d</td>
                    <td className="num strong">{num(r.order_qty)}<div className="muted small">{egp(r.order_value_egp, lang)}</div></td>
                    <td>{r.supplier_name}<div className="muted small">{r.order_day}</div></td>
                  </>}
                  {selling && <>
                    <td className="num">{r.suggested_discount_pct ? pct(r.suggested_discount_pct, false, 0) : '–'}</td>
                    <td className="num">{egp(r.cash_tied_egp, lang)}</td>
                  </>}
                  <td className="muted small" style={{ maxWidth: 320 }}>{r.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="pager">
          <span className="muted small">{t('Page {p} of {n}', { p: page, n: pages })}</span>
          <Button size="small" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t('Previous')}</Button>
          <Button size="small" disabled={page >= pages} onClick={() => setPage(page + 1)}>{t('Next')}</Button>
        </div>
      </Card>
      {plan.data && plan.data.suppliers.length > 0 && (
        <Card title={t('Purchase plan by supplier')} right={<span className="credit-tools"><span className="strong num">{egp(plan.data.total_egp, lang)}</span><Link to="/orders" className="btn btn-small">{t('Order from suppliers')}</Link></span>}>
          <div className="table-wrap">
            <table>
              <thead><tr><th>{t('Supplier')}</th><th>{t('Order date')}</th><th>{t('Arrives')}</th><th className="num">{t('Products')}</th><th className="num">{t('Urgent')}</th><th className="num">{t('Value at cost')}</th></tr></thead>
              <tbody>
                {plan.data.suppliers.map((s) => (
                  <tr key={s.supplier_id}>
                    <td className="strong">{s.supplier_name}
                      {(s.owed_egp ?? 0) > 0.005 && (
                        <div className="small"><Link to="/credit" className={(s.owed_overdue_egp ?? 0) > 0.005 ? 'owed late' : 'owed'}>
                          {(s.owed_overdue_egp ?? 0) > 0.005
                            ? t('You still owe {egp} ({late} late)', { egp: egp(s.owed_egp ?? 0, lang), late: egp(s.owed_overdue_egp ?? 0, lang) })
                            : t('You still owe {egp}', { egp: egp(s.owed_egp ?? 0, lang) })}</Link></div>
                      )}</td>
                    <td>{day(s.order_date, lang, { weekday: true })}</td>
                    <td>{day(s.expected_delivery, lang)}</td>
                    <td className="num">{num(s.products)}</td>
                    <td className={`num ${s.urgent ? 'crit' : ''}`}>{num(s.urgent)}</td>
                    <td className="num strong">{egp(s.order_value_egp, lang, false)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
