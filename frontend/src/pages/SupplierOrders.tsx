// Orders to suppliers: draft from the plan, change it, send it yourself on WhatsApp, then mark it received.
import { useEffect, useState } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { Button, Card, Input, PageHeader, Pill, Toast, type Tone } from '../components/ui';
import { api, ApiError } from '../lib/api';
import { day, egp, num, productName } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { Link, useRoute } from '../lib/router';
import { useApi } from '../lib/useApi';

interface Line { product_id: string; description: string; qty: number; unit_cost_egp: number }
interface Order { id: number; number: string; supplier_id: string; supplier_name: string; status: 'draft' | 'sent' | 'received' | 'cancelled'; lines: Line[]; total_egp: number; note: string; odoo_ref: string; created_at: string; phone: string; can_add_to_odoo: boolean }
const TONE: Record<string, Tone> = { draft: 'info', sent: 'warning', received: 'good', cancelled: 'neutral' };
const LABEL: Record<string, string> = { draft: 'Draft', sent: 'Sent', received: 'Received', cancelled: 'Cancelled' };

function Editor({ o, changed, say }: { o: Order; changed: () => void; say: (m: string) => void }) {
  const { t, lang } = useI18n();
  const [qty, setQty] = useState<Record<string, string>>({});
  const [note, setNote] = useState(o.note);
  const [phone, setPhone] = useState(o.phone);
  const [msgLang, setMsgLang] = useState<'ar' | 'en'>('ar');
  const [wa, setWa] = useState<{ text: string; whatsapp_url: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const draft = o.status === 'draft';
  useEffect(() => { setQty(Object.fromEntries(o.lines.map((l) => [l.product_id, String(l.qty)]))); setNote(o.note); setPhone(o.phone); setWa(null); }, [o]);
  const run = async (f: () => Promise<unknown>, ok?: string) => {
    setBusy(true);
    try { await f(); if (ok) say(ok); changed(); } catch (e) { say(t((e as Error).message)); } finally { setBusy(false); }
  };
  const save = () => api.patch(`/api/purchase-orders/${o.id}`, { note, lines: o.lines.map((l) => ({ product_id: l.product_id, qty: Math.max(0, Math.round(Number(qty[l.product_id] ?? l.qty) || 0)) })) });
  const prepare = async () => {
    setBusy(true);
    try {
      if (draft) await save();
      if (phone !== o.phone) await api.put(`/api/purchase-orders/suppliers/${encodeURIComponent(o.supplier_id)}/phone`, { phone });
      setWa(await api.get(`/api/purchase-orders/${o.id}/message?lang=${msgLang}`));
    } catch (e) { say(t((e as Error).message)); } finally { setBusy(false); }
  };
  const status = (s: string, ok: string) => run(() => api.post(`/api/purchase-orders/${o.id}/status`, { status: s }), ok);
  const total = o.lines.reduce((a, l) => a + (Number(qty[l.product_id] ?? l.qty) || 0) * l.unit_cost_egp, 0);
  return (
    <Card title={`${o.number} · ${o.supplier_name}`} right={<Pill tone={TONE[o.status]}>{t(LABEL[o.status])}</Pill>}>
      <div className="table-wrap"><table>
        <thead><tr><th>{t('Product')}</th><th className="num">{t('Cost')}</th><th className="num">{t('Order')}</th></tr></thead>
        <tbody>{o.lines.map((l) => <tr key={l.product_id}><td className="strong">{productName(l.description)}<div className="muted small">{l.product_id}</div></td><td className="num">{egp(l.unit_cost_egp, lang, false)}</td>
          <td className="num">{draft ? <input className="input qty" type="number" min={0} aria-label={`${t('Order')}: ${l.description}`} value={qty[l.product_id] ?? ''} onChange={(e) => setQty({ ...qty, [l.product_id]: e.target.value })} /> : num(l.qty)}</td></tr>)}
          <tr><td className="strong">{t('Total at cost')}</td><td /><td className="num strong">{egp(total, lang, false)}</td></tr></tbody>
      </table></div>
      {draft && <p className="muted small">{t('Set a quantity to 0 to leave the product out.')}</p>}
      {(draft || o.status === 'sent') && <>
        <div className="grid grid-3">
          {draft && <Input id="po-note" label={t('Note to the supplier')} maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />}
          <Input id="po-phone" label={t('Supplier WhatsApp number')} type="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
          <div className="field"><label htmlFor="po-lang">{t('Message language')}</label><select id="po-lang" className="input" value={msgLang} onChange={(e) => { setMsgLang(e.target.value as 'ar' | 'en'); setWa(null); }}><option value="ar">العربية</option><option value="en">English</option></select></div>
        </div>
        <div className="form-actions">
          <Button className="btn-wa" disabled={busy} onClick={() => void prepare()}>{t('Prepare WhatsApp message')}</Button>
          {draft && <Button disabled={busy} onClick={() => void run(save, t('Saved.'))}>{t('Save')}</Button>}
          {o.can_add_to_odoo && <Button disabled={busy} onClick={() => void run(async () => { if (draft) await save(); await api.post(`/api/purchase-orders/${o.id}/odoo`); }, t('Added to Odoo as a draft. Confirm it there.'))}>{t('Add to Odoo as a draft')}</Button>}
          {draft && <Button variant="primary" disabled={busy} onClick={() => void run(async () => { await save(); await api.post(`/api/purchase-orders/${o.id}/status`, { status: 'sent' }); }, t('Marked as sent. These pieces now count as on the way.'))}>{t('I sent it')}</Button>}
          {o.status === 'sent' && <Button variant="primary" disabled={busy} onClick={() => void status('received', t('Marked as received.'))}>{t('It arrived')}</Button>}
          <Button disabled={busy} onClick={() => { if (window.confirm(t('Cancel this order?'))) void status('cancelled', t('Order cancelled.')); }}>{t('Cancel order')}</Button>
        </div>
        {wa && <div className="wa-preview"><pre dir="auto">{wa.text}</pre><a className="btn btn-wa" href={wa.whatsapp_url} target="_blank" rel="noreferrer">{t('Open WhatsApp')}</a>
          <span className="muted small">{t('You press Send in WhatsApp. Then come back and press "I sent it".')}</span></div>}
      </>}
      {o.odoo_ref && <p className="muted small">{t('In Odoo as {r}', { r: o.odoo_ref })}</p>}
    </Card>
  );
}

export function SupplierOrdersPage() {
  const { t, lang } = useI18n();
  const { query } = useRoute();
  const { data, error, loading, reload } = useApi<{ orders: Order[]; already_ordered?: string[]; can_edit: boolean }>('/api/purchase-orders');
  const plan = useApi<{ suppliers: { supplier_id: string; supplier_name: string; products: number; order_value_egp: number; order_date: string }[] }>('/api/inventory/purchase-plan');
  const [openId, setOpenId] = useState<number | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const start = async (id: string) => {
    try { const o = await api.post<Order>('/api/purchase-orders', { supplier_id: id }); setOpenId(o.id); reload(); } catch (e) { setToast(t((e as ApiError).message)); }
  };
  const wanted = query.get('open');
  useEffect(() => { if (wanted) setOpenId(Number(wanted)); }, [wanted]);
  const head = <PageHeader title={t('Supplier orders')} subtitle={t('Turn the purchase plan into an order, check it, and send it on WhatsApp.')} />;
  if (loading && !data) return <>{head}<LoadingState /></>;
  if (error) return <>{head}<ErrorState status={error.status} message={error.message} onRetry={reload} /></>;
  if (!data) return head;
  const open = data.orders.find((o) => o.id === openId);
  const busy = new Set((data.already_ordered ?? []).concat(data.orders.filter((o) => o.status === 'draft').map((o) => o.supplier_id)));
  const todo = (plan.data?.suppliers ?? []).filter((s) => s.supplier_id && !busy.has(s.supplier_id));
  return (
    <>{head}
      {open && data.can_edit && <Editor key={open.id} o={open} changed={reload} say={setToast} />}
      {data.can_edit && todo.length > 0 && <Card title={t('From this week’s plan')}><div className="table-wrap"><table>
        <thead><tr><th>{t('Supplier')}</th><th>{t('Order date')}</th><th className="num">{t('Products')}</th><th className="num">{t('Value at cost')}</th><th /></tr></thead>
        <tbody>{todo.map((s) => <tr key={s.supplier_id}><td className="strong">{s.supplier_name}</td><td>{day(s.order_date, lang, { weekday: true })}</td><td className="num">{num(s.products)}</td><td className="num">{egp(s.order_value_egp, lang, false)}</td>
          <td className="num"><Button size="small" onClick={() => void start(s.supplier_id)}>{t('Draft an order')}</Button></td></tr>)}</tbody></table></div></Card>}
      <Card title={t('Orders')}>{data.orders.length === 0 ? <p className="muted">{t('No orders yet. Draft one from the plan above.')}{' '}<Link to="/inventory">{t('Open the purchase plan')}</Link></p> : (
        <div className="table-wrap"><table>
          <thead><tr><th>{t('Order')}</th><th>{t('Supplier')}</th><th>{t('Date')}</th><th className="num">{t('Products')}</th><th className="num">{t('Value at cost')}</th><th>{t('Status')}</th><th /></tr></thead>
          <tbody>{data.orders.map((o) => <tr key={o.id}><td className="strong">{o.number}</td><td>{o.supplier_name}</td><td>{day(o.created_at, lang)}</td><td className="num">{num(o.lines.length)}</td><td className="num">{egp(o.total_egp, lang, false)}</td>
            <td><Pill tone={TONE[o.status]}>{t(LABEL[o.status])}</Pill></td><td className="num">{data.can_edit && <Button size="small" onClick={() => setOpenId(openId === o.id ? null : o.id)}>{openId === o.id ? t('Close') : t('Open')}</Button>}</td></tr>)}</tbody>
        </table></div>)}</Card>
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
