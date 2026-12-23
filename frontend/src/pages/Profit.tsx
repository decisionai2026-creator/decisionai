// Real profit: from sales down to what is left, and the products that look fine but lose money.
import { useState } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { Alert, Button, Card, Input, KpiCard, PageHeader, Tabs, Toast } from '../components/ui';
import { api } from '../lib/api';
import { useAuth } from '../lib/auth';
import { day, egp, num, pct, productName } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { useApi } from '../lib/useApi';

type Costs = Record<string, number>;
interface Row { product_id: string; product: string; units: number; net: number; goods: number; other: number; profit_egp: number; margin_pct: number | null; looks_fine: boolean }
interface Data {
  days_covered: number; start: string; end: string; costs: Costs; costs_set: boolean; steps: { key: string; egp: number }[]; profit_egp: number; margin_pct: number;
  before_costs_egp: number; losing: number; hidden_losers: number; best: Row[]; worst: Row[]; sample?: boolean; no_cost: { products: number; sales_egp: number; items: { product_id: string; product: string; sales_egp: number }[] };
}
const STEP: Record<string, string> = {
  sales: 'Sales', shipping_charged: 'Shipping customers paid', discounts: 'Order discounts', returns: 'Returns', goods: 'Cost of the goods', shipping: 'Courier',
  packaging: 'Packaging', fees: 'Payment and collection fees', refused: 'Refused deliveries', ads: 'Ads', fixed: 'Rent, salaries and bills',
};
const COST: [string, string][] = [
  ['shipping_per_order', 'Courier price for one online order (EGP)'], ['return_shipping', 'Price when an order comes back (EGP)'], ['packaging_per_order', 'Packaging for one online order (EGP)'],
  ['cod_fee_pct', 'Cash collection fee (%)'], ['payment_fee_pct', 'Online payment fee (%)'], ['ads_per_month', 'Ads in a month (EGP)'], ['fixed_per_month', 'Rent, salaries and bills in a month (EGP)'],
];

function CostForm({ costs, onSaved, onClose, fail }: { costs: Costs; onSaved: () => void; onClose: () => void; fail: (m: string) => void }) {
  const { t } = useI18n();
  const [v, setV] = useState<Record<string, string>>(Object.fromEntries(COST.map(([k]) => [k, costs[k] ? String(costs[k]) : ''])));
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try { await api.put('/api/profit/costs', Object.fromEntries(COST.map(([k]) => [k, Number(v[k] || 0)]))); onSaved(); } catch (e) { fail(t((e as Error).message)); } finally { setBusy(false); }
  };
  return (
    <Card title={t('What selling costs you')}>
      <p className="muted">{t('Leave a box empty if you do not pay it. Averages are fine.')}</p>
      <form onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <div className="grid grid-3">{COST.map(([k, label]) => (
          <Input key={k} id={k} label={t(label)} type="number" min={0} step="any" inputMode="decimal" value={v[k]} onChange={(e) => setV({ ...v, [k]: e.target.value })} />))}</div>
        <div className="form-actions"><Button type="submit" variant="primary" disabled={busy}>{t('Save costs')}</Button><Button onClick={onClose}>{t('Cancel')}</Button></div>
      </form>
    </Card>
  );
}

function Rows({ rows }: { rows: Row[] }) {
  const { t, lang } = useI18n();
  const m = (v: number) => egp(v, lang, false);
  return (
    <div className="table-wrap"><table>
      <thead><tr><th>{t('Product')}</th><th className="num">{t('Units')}</th><th className="num">{t('Sales')}</th><th className="num">{t('Goods')}</th><th className="num">{t('Other costs')}</th><th className="num">{t('Profit')}</th><th className="num">{t('Margin')}</th></tr></thead>
      <tbody>{rows.map((r) => (
        <tr key={r.product_id}><td className="strong">{productName(r.product)}{r.looks_fine && <div className="small crit">{t('Looks profitable, but its costs eat the margin')}</div>}</td>
          <td className="num">{num(r.units)}</td><td className="num">{m(r.net)}</td><td className="num">{m(r.goods)}</td><td className="num">{m(r.other)}</td>
          <td className={`num strong ${r.profit_egp < 0 ? 'crit' : ''}`} dir="ltr">{m(r.profit_egp)}</td><td className="num" dir="ltr">{pct(r.margin_pct)}</td></tr>))}</tbody>
    </table></div>
  );
}

export function ProfitPage() {
  const { t, lang } = useI18n();
  const { user } = useAuth();
  const [days, setDays] = useState('90');
  const [edit, setEdit] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const { data, error, loading, reload } = useApi<Data>(`/api/profit?days=${days}`);
  const canEdit = user?.role !== 'staff';
  const head = <PageHeader title={t('Real profit')} subtitle={t('What is left after every cost of selling, not only the price of the goods.')} actions={<>
    <Tabs label={t('Period')} value={days} onChange={setDays} options={[{ value: '30', label: t('Last 30 days') }, { value: '90', label: t('Last 90 days') }, { value: '365', label: t('Last 12 months') }]} />
    {canEdit && <Button onClick={() => setEdit(true)}>{t('Edit costs')}</Button>}</>} />;
  if (loading && !data) return <>{head}<LoadingState /></>;
  if (error) return <>{head}<ErrorState status={error.status} message={error.message} onRetry={reload} /></>;
  if (!data) return head;
  const top = Math.max(...data.steps.map((s) => Math.abs(s.egp)), 1);
  return (
    <>{head}
      {data.sample && <Alert tone="info"><b>{t('Sample costs.')}</b> {t('The courier, ads and rent here are examples. In your shop you enter your own.')}</Alert>}
      {!data.costs_set && !edit && <Alert tone="info"><b>{t('Add your costs to see the real profit.')}</b> {t('Right now only the price of the goods and returns are counted.')}{' '}
        {canEdit && <Button size="small" onClick={() => setEdit(true)}>{t('Add costs')}</Button>}</Alert>}
      {edit && <CostForm costs={data.costs} onClose={() => setEdit(false)} onSaved={() => { setEdit(false); reload(); setToast(t('Costs saved.')); }} fail={setToast} />}
      <div className="grid grid-4">
        <KpiCard label={t('Real profit')} value={<span dir="ltr" className={data.profit_egp < 0 ? 'crit' : ''}>{egp(data.profit_egp, lang)}</span>} note={t('{p} of sales · {from} – {to}', { p: pct(data.margin_pct), from: day(data.start, lang), to: day(data.end, lang, { year: true }) })} />
        <KpiCard label={t('Before selling costs')} value={<span dir="ltr">{egp(data.before_costs_egp, lang)}</span>} note={t('Sales less returns and goods')} />
        <KpiCard label={t('Products losing money')} value={num(data.losing)} note={data.costs_set ? t('{n} of them look profitable', { n: num(data.hidden_losers) }) : undefined} />
        <KpiCard label={t('Without a cost price')} value={num(data.no_cost.products)} note={data.no_cost.products ? t('{egp} of sales: profit unknown', { egp: egp(data.no_cost.sales_egp, lang) }) : t('Every product has one')} />
      </div>
      <Card title={t('Where the money goes')}>
        <div className="money-steps">{data.steps.filter((s) => s.key === 'sales' || Math.abs(s.egp) > 0.5).map((s) => (
          <div key={s.key}><span>{t(STEP[s.key])}</span><span className="bar-track"><span className={`bar-fill ${s.egp < 0 ? 'minus' : ''}`} style={{ width: `${Math.abs(s.egp) / top * 100}%` }} /></span><span className="num" dir="ltr">{egp(s.egp, lang, false)}</span></div>))}
          <div className="total"><span>{t('Real profit')}</span><span /><span className={`num ${data.profit_egp < 0 ? 'crit' : ''}`} dir="ltr">{egp(data.profit_egp, lang, false)}</span></div></div>
      </Card>
      {data.worst.length > 0 && <Card title={t('Losing money')}><p className="muted">{t('Raise the price, sell it in a bundle, or stop buying it.')}</p><Rows rows={data.worst} /></Card>}
      <Card title={t('Earning the most')}><Rows rows={data.best} /></Card>
      {data.no_cost.products > 0 && <Card title={t('Add a cost price for these')}><p className="muted">{t('Without it, their full price counts as profit in the total above, so the real total is lower.')}</p>
        <div className="table-wrap"><table><tbody>{data.no_cost.items.map((r) => <tr key={r.product_id}><td className="strong">{productName(r.product)}</td><td className="muted">{r.product_id}</td><td className="num">{egp(r.sales_egp, lang, false)}</td></tr>)}</tbody></table></div></Card>}
      <p className="muted small">{t('Order costs are shared over the products in each order by value, and ads over online sales. Rent, salaries and bills come off the total only.')}</p>
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
