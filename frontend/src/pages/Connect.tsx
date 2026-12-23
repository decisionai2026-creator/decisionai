// Connections: Shopify and Odoo. The key goes to the server once and never comes back to the screen.
import { useEffect, useState } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { Alert, Button, Card, Input, PageHeader, Pill, Toast } from '../components/ui';
import { api } from '../lib/api';
import { num } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { Link } from '../lib/router';
import { useApi } from '../lib/useApi';

type Kind = 'shopify' | 'odoo';
interface Conn { kind: Kind; address: string; name: string; status: 'new' | 'syncing' | 'ok' | 'failed'; error: string; finished_at: string | null; report: { products?: number; orders?: number; sales_lines?: number; sizes?: number; notes?: string[] } }
const NAME: Record<Kind, string> = { shopify: 'Shopify', odoo: 'Odoo' };
const FIELDS: Record<Kind, { id: string; label: string; secret?: boolean; optional?: boolean; hint?: string }[]> = {
  shopify: [{ id: 'shop', label: 'Store address', hint: 'my-shop.myshopify.com' }, { id: 'client_id', label: 'Client ID', optional: true }, { id: 'secret', label: 'Client secret', secret: true }],
  odoo: [{ id: 'url', label: 'Odoo address', hint: 'https://my-company.odoo.com' }, { id: 'database', label: 'Database name' }, { id: 'login', label: 'Login email', optional: true }, { id: 'key', label: 'API key', secret: true }],
};
const HELP: Record<Kind, string[]> = {
  shopify: ['Open Shopify’s Dev Dashboard from the store owner’s account and create an app.', 'Give it these scopes: read_products, read_inventory, read_orders, read_customers. Install it on your store.', 'Copy the Client ID and Client secret from the app’s Settings.'],
  odoo: ['On Odoo’s cloud, connections need the Custom plan. Check yours first.', 'In Odoo, open My profile, then Account security, and create an API key.', 'Odoo keys last three months at most, so you will need to connect again with a new one.'],
};
const NOTE: Record<string, string> = {
  sixty_days: 'Shopify shows only the last 60 days of orders. For good forecasts, export all your orders from Shopify once and upload the file. Nothing is counted twice.',
  no_customer_data: 'Shopify did not share customers and areas, so customer groups and delivery areas are missing. Turn on customer data access for the app.',
  stock_from_odoo: 'Stock comes from Odoo, because it knows the shop and the online store together.',
  online_from_shopify: 'Online orders come from Shopify, so Odoo brings only till sales. Nothing is counted twice.',
};

function Box({ kind, conn, canEdit, changed, say }: { kind: Kind; conn?: Conn; canEdit: boolean; changed: () => void; say: (m: string) => void }) {
  const { t } = useI18n();
  const [v, setV] = useState<Record<string, string>>({});
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const run = async (f: () => Promise<unknown>) => {
    setBusy(true); setError(null);
    try { await f(); setV({}); setOpen(false); changed(); } catch (e) { setError(t((e as Error).message)); } finally { setBusy(false); }
  };
  const r = conn?.report ?? {};
  return (
    <Card title={NAME[kind]} right={conn && <Pill tone={conn.status === 'ok' ? 'good' : conn.status === 'failed' ? 'critical' : 'info'}>{t(conn.status === 'ok' ? 'Connected' : conn.status === 'failed' ? 'Needs attention' : 'Reading your data…')}</Pill>}>
      {conn ? <>
        <p><b>{conn.name}</b> <span className="muted" dir="ltr">{conn.address}</span></p>
        {conn.status === 'failed' && <Alert tone="critical">{t(conn.error)}</Alert>}
        {conn.finished_at && conn.status === 'ok' && <p className="muted">{t('Last sync: {d} (UTC). {p} products, {o} orders new or changed.', { d: conn.finished_at.slice(0, 16), p: num(r.products ?? 0), o: num(r.orders ?? 0) })}</p>}
        {(r.notes ?? []).map((n) => NOTE[n] && <Alert key={n} tone="info">{t(NOTE[n])}{n === 'sixty_days' && <> <Link to="/upload">{t('Upload data')}</Link></>}</Alert>)}
        <div className="form-actions">
          <Button variant="primary" disabled={busy || conn.status === 'syncing'} onClick={() => void run(() => api.post(`/api/connections/${kind}/sync`))}>{t('Sync now')}</Button>
          {canEdit && <Button disabled={busy} onClick={() => setOpen(!open)}>{t('Change key')}</Button>}
          {canEdit && <Button disabled={busy} onClick={() => { if (window.confirm(t('Disconnect? The data that already came in stays.'))) void run(async () => { await api.del(`/api/connections/${kind}`); say(t('Disconnected.')); }); }}>{t('Disconnect')}</Button>}
        </div></> : <p>{t(kind === 'shopify' ? 'Brings in your products, sizes, stock, orders and deliveries. It only reads: nothing in your store changes.' : 'Brings in your products, stock, suppliers and till sales. It can add supplier orders to Odoo as drafts, only when you ask.')}</p>}
      {!canEdit && !conn && <p className="muted">{t('Only the owner can connect a store.')}</p>}
      {canEdit && !conn && !open && <Button variant="primary" className="btn-fit" onClick={() => setOpen(true)}>{t('Connect {n}', { n: NAME[kind] })}</Button>}
      {canEdit && open && (
        <form onSubmit={(e) => { e.preventDefault(); void run(() => api.post(`/api/connections/${kind}`, v)); }}>
          <ol className="connect-help">{HELP[kind].map((h) => <li key={h}>{t(h)}</li>)}</ol>
          <div className="grid grid-3">{FIELDS[kind].map((f) => <Input key={f.id} id={`${kind}-${f.id}`} label={t(f.label)} type={f.secret ? 'password' : 'text'} autoComplete="off" dir="ltr" required={!f.optional} placeholder={f.hint} value={v[f.id] ?? ''} onChange={(e) => setV({ ...v, [f.id]: e.target.value })} />)}</div>
          {error && <Alert tone="critical">{error}</Alert>}
          <div className="form-actions"><Button type="submit" variant="primary" disabled={busy}>{busy ? t('Checking…') : t('Connect')}</Button><Button onClick={() => { setOpen(false); setError(null); }}>{t('Cancel')}</Button></div>
        </form>)}
      {!open && error && <Alert tone="critical">{error}</Alert>}
    </Card>
  );
}

export function ConnectPage() {
  const { t } = useI18n();
  const { data, error, loading, reload } = useApi<{ connections: Conn[]; every_hours: number; can_edit: boolean }>('/api/connections');
  const [toast, setToast] = useState<string | null>(null);
  const working = data?.connections.some((c) => c.status === 'syncing' || c.status === 'new');
  useEffect(() => { if (!working) return; const id = setInterval(reload, 4000); return () => clearInterval(id); }, [working, reload]);
  const head = <PageHeader title={t('Connections')} subtitle={t('Bring your sales and stock in by themselves, with no files to upload.')} />;
  if (loading && !data) return <>{head}<LoadingState /></>;
  if (error) return <>{head}<ErrorState status={error.status} message={error.message} onRetry={reload} /></>;
  if (!data) return head;
  return (
    <>{head}
      {(['shopify', 'odoo'] as Kind[]).map((k) => <Box key={k} kind={k} conn={data.connections.find((c) => c.kind === k)} canEdit={data.can_edit} changed={reload} say={setToast} />)}
      <Card title={t('Daftra and other programs')}><p>{t('Download your products and sales from Daftra as CSV or Excel, then upload them. If a column is not clear, you match it once and we remember it.')}</p><Link to="/upload" className="btn btn-fit">{t('Upload data')}</Link></Card>
      <p className="muted small">{data.every_hours > 0 ? t('New orders and stock are read every {n} hours.', { n: data.every_hours }) : t('Automatic sync is off on this server. Press Sync now.')} {t('Your key is stored encrypted and is never shown again.')}</p>
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
