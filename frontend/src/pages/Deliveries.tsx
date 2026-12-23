// Deliveries: orders refused at the door, what they cost, and who to call before shipping.
import { useRef, useState } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { Alert, Button, Card, KpiCard, PageHeader, Pill, Toast } from '../components/ui';
import { api } from '../lib/api';
import { day, egp, num, pct, productName } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { Link } from '../lib/router';
import { useApi } from '../lib/useApi';

interface Group { name: string; orders: number; refused: number; rate_pct: number; cost_egp: number }
interface Call { order_id: string; date: string; value_egp: number; governorate: string; risk_pct: number; why: string[] }
interface Data {
  orders: number; finished: number; refused: number; waiting: number; rate_pct: number; cost_set: boolean; cost_per_refusal_egp: number; cost_egp: number; sales_lost_egp: number; start: string; end: string;
  enough: boolean; needed: number; areas: Group[]; products: Group[]; repeat_refusers: number; calls: Call[]; sample?: boolean;
}
const WHY: Record<string, string> = { area: 'Area refuses more', customer: 'Refused before', product: 'Product comes back more' };

function Groups({ rows, label, cost }: { rows: Group[]; label: string; cost: boolean }) {
  const { t, lang } = useI18n();
  return (
    <div className="table-wrap"><table>
      <thead><tr><th>{label}</th><th className="num">{t('Orders')}</th><th className="num">{t('Refused')}</th><th className="num">{t('Rate')}</th>{cost && <th className="num">{t('Cost')}</th>}</tr></thead>
      <tbody>{rows.map((r) => <tr key={r.name}><td className="strong">{productName(t(r.name))}</td><td className="num">{num(r.orders)}</td><td className="num">{num(r.refused)}</td><td className="num">{pct(r.rate_pct)}</td>{cost && <td className="num">{egp(r.cost_egp, lang, false)}</td>}</tr>)}</tbody>
    </table></div>
  );
}

export function DeliveriesPage() {
  const { t, lang } = useI18n();
  const { data, error, loading, reload } = useApi<Data>('/api/deliveries');
  const [toast, setToast] = useState<string | null>(null);
  const [unknown, setUnknown] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const pick = useRef<HTMLInputElement>(null);
  const send = async (f: File | undefined) => {
    if (!f) return;
    setBusy(true);
    try {
      const r = await api.upload<{ orders: number; unknown_statuses: string[] }>('/api/deliveries', f);
      setUnknown(r.unknown_statuses);
      setToast(t('{n} orders read.', { n: num(r.orders) }));
      reload();
    } catch (e) { setToast(t((e as Error).message)); } finally { setBusy(false); if (pick.current) pick.current.value = ''; }
  };
  const head = <PageHeader title={t('Deliveries')} subtitle={t('Orders refused at the door, what they cost you, and who to call first.')} actions={<>
    <Button onClick={() => api.download('/api/deliveries/template', 'decisionai_deliveries_template.csv').catch((e: Error) => setToast(e.message))}>{t('Download template')}</Button>
    <Button variant="primary" disabled={busy} onClick={() => pick.current?.click()}>{busy ? t('Reading…') : t('Upload courier file')}</Button>
    <input ref={pick} type="file" hidden accept=".csv,.xlsx,.xls" onChange={(e) => void send(e.target.files?.[0])} /></>} />;
  const foot = <Toast message={toast} onClose={() => setToast(null)} />;
  if (loading && !data) return <>{head}<LoadingState /></>;
  if (error) return <>{head}<ErrorState status={error.status} message={error.message} onRetry={reload} /></>;
  if (!data) return head;
  if (!data.orders) return (
    <>{head}<Card title={t('No deliveries yet')}>
      <p>{t("Upload the orders file from your courier (Bosta, Aramex or any other), or connect Shopify. The file needs the order number, the date and the delivery status. Customers' names, phones and addresses are not read.")}</p>
      <Link to="/connect" className="btn btn-fit">{t('Connect a store')}</Link></Card>{foot}</>);
  return (
    <>{head}
      {data.sample && <Alert tone="info"><b>{t('Sample data.')}</b> {t('These deliveries are simulated to show the screen. They are not from a real shop.')}</Alert>}
      {unknown.length > 0 && <Alert tone="warning"><b>{t('Some statuses were not recognised and count as waiting:')}</b> {unknown.join('، ')}</Alert>}
      <div className="grid grid-4">
        <KpiCard label={t('Refused')} value={pct(data.rate_pct)} note={t('{r} of {n} finished orders', { r: num(data.refused), n: num(data.finished) })} />
        <KpiCard label={t('What they cost you')} value={data.cost_set ? egp(data.cost_egp, lang) : '–'} note={data.cost_set ? t('{egp} for each one: courier both ways and packaging', { egp: egp(data.cost_per_refusal_egp, lang) }) : <Link to="/profit">{t('Add your courier costs')}</Link>} />
        <KpiCard label={t('Sales that did not happen')} value={egp(data.sales_lost_egp, lang)} note={`${day(data.start, lang)} – ${day(data.end, lang, { year: true })}`} />
        <KpiCard label={t('Waiting')} value={num(data.waiting)} note={t('{n} customers refused twice or more', { n: num(data.repeat_refusers) })} />
      </div>
      {!data.enough && <Alert tone="info">{t('Call suggestions start after {n} finished orders.', { n: data.needed })}</Alert>}
      {data.calls.length > 0 && (
        <Card title={t('Call these first')}><p className="muted">{t('Confirm the order and the address by phone before you ship. The chance is an estimate from your own past orders, not a reason to refuse a customer.')}</p>
          <div className="table-wrap"><table>
            <thead><tr><th>{t('Order')}</th><th>{t('Date')}</th><th>{t('Area')}</th><th className="num">{t('Value')}</th><th className="num">{t('Chance of refusal')}</th><th>{t('Why')}</th></tr></thead>
            <tbody>{data.calls.slice(0, 20).map((c) => <tr key={c.order_id}><td className="strong">{c.order_id}</td><td>{day(c.date, lang)}</td><td>{t(c.governorate) || '–'}</td><td className="num">{egp(c.value_egp, lang, false)}</td>
              <td className="num"><Pill tone={c.risk_pct >= data.rate_pct * 1.5 ? 'critical' : c.risk_pct > data.rate_pct ? 'warning' : 'good'}>{num(c.risk_pct)}%</Pill></td><td className="muted small">{c.why.map((w) => t(WHY[w])).join(' · ') || '–'}</td></tr>)}</tbody>
          </table></div></Card>)}
      <div className="split split-even">
        <Card title={t('By area')}>{data.areas.length ? <Groups rows={data.areas} label={t('Area')} cost={data.cost_set} /> : <p className="muted">{t('Not enough orders in one area yet.')}</p>}</Card>
        <Card title={t('By product')}>{data.products.length ? <Groups rows={data.products} label={t('Product')} cost={data.cost_set} /> : <p className="muted">{t('Not enough orders of one product yet.')}</p>}</Card>
      </div>
      {foot}
    </>
  );
}
