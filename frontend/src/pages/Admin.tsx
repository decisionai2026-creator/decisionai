// Figma: Admin (8:483)
import { useState, type FormEvent } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { MarketAdmin } from '../components/MarketAdmin';
import { SeasonCalendar } from '../components/SeasonCalendar';
import { Alert, Button, Card, Input, KpiCard, PageHeader, Pill, Toast } from '../components/ui';
import { Link } from '../lib/router';
import { api, ApiError } from '../lib/api';
import { useAuth } from '../lib/auth';
import { day, num } from '../lib/format';
import { useI18n } from '../lib/i18n';
import type { AdminOverview, Role } from '../lib/types';
import { useApi } from '../lib/useApi';

const ROLES: Role[] = ['owner', 'manager', 'staff', 'admin'];

export function AdminPage() {
  const { user: me } = useAuth();
  const { t, lang } = useI18n();
  const { data, error, loading, reload } = useApi<AdminOverview>('/api/admin/overview');
  const [toast, setToast] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [nu, setNu] = useState({ name: '', email: '', role: 'staff', password: '' });
  if (loading && !data) return <LoadingState />;
  if (error) return <ErrorState status={error.status} message={error.message} onRetry={reload} />;
  if (!data) return null;
  const fail = (e: unknown) => setToast(e instanceof ApiError ? e.message : t('Something went wrong.'));

  async function retrain() {
    try { await api.post('/api/admin/retrain'); setToast(t('Retraining started. Results update in a few minutes.')); setTimeout(reload, 4000); } catch (e) { fail(e); }
  }
  async function patch(id: number, body: { role?: string; is_active?: boolean }) {
    try { await api.patch(`/api/admin/users/${id}`, body); reload(); } catch (e) { fail(e); }
  }
  async function addUser(e: FormEvent) {
    e.preventDefault();
    try { await api.post('/api/admin/users', nu); setAdding(false); setNu({ name: '', email: '', role: 'staff', password: '' }); reload(); } catch (err) { fail(err); }
  }
  const run = data.last_run;
  const totalSec = run ? Object.values(run.seconds ?? {}).reduce((a, b) => a + b, 0) : 0;

  return (
    <>
      <PageHeader title={t('Admin dashboard')} subtitle={t('Users, data uploads and AI model health')}
        actions={<Button variant="primary" onClick={retrain}>{t('Retrain models now')}</Button>} />
      {!!data.payments_to_confirm && (
        <Alert tone="warning"><b>{t('{n} payment(s) to confirm.', { n: data.payments_to_confirm })}</b> <Link to="/billing">{t('Open Plan and billing')}</Link></Alert>
      )}
      <div className="grid grid-4">
        {data.model_health.slice(0, 4).map((m) => (
          <KpiCard key={m.level + m.model} label={`${m.level} · ${m.model}`} value={`${num(m.wape, 1)}%`}
            note={<span className={m.wape <= m.baseline_wape ? 'good' : 'crit'}>WAPE · {t('baseline {v}%', { v: num(m.baseline_wape, 1) })}</span>} />
        ))}
      </div>
      <div className="split">
        <Card title={t('Users and roles')} right={<Button size="small" onClick={() => setAdding((a) => !a)}>{adding ? t('Cancel') : t('Add user')}</Button>}>
          {adding && (
            <form onSubmit={addUser} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
              <div className="two">
                <Input id="nu-name" label={t('Name')} value={nu.name} onChange={(e) => setNu({ ...nu, name: e.target.value })} />
                <Input id="nu-email" label={t('Email')} type="email" value={nu.email} onChange={(e) => setNu({ ...nu, email: e.target.value })} />
              </div>
              <div className="two">
                <div className="field">
                  <label htmlFor="nu-role">{t('Role')}</label>
                  <select id="nu-role" className="input" value={nu.role} onChange={(e) => setNu({ ...nu, role: e.target.value })}>
                    {ROLES.map((r) => <option key={r} value={r}>{t(r)}</option>)}
                  </select>
                </div>
                <Input id="nu-pw" label={t('Password')} type="password" autoComplete="new-password" value={nu.password} onChange={(e) => setNu({ ...nu, password: e.target.value })} />
              </div>
              <Button type="submit" variant="primary">{t('Add user')}</Button>
            </form>
          )}
          <div className="table-wrap">
            <table>
              <thead><tr><th>{t('Name')}</th><th>{t('Role')}</th><th>{t('Last active')}</th><th>{t('Status')}</th></tr></thead>
              <tbody>
                {data.users.map((u) => (
                  <tr key={u.id}>
                    <td><div className="strong">{u.name}</div><div className="muted small">{u.email}</div></td>
                    <td>
                      <select className="input" style={{ minHeight: 32, padding: '4px 8px' }} aria-label={`${t('Role')}: ${u.name}`}
                        value={u.role} onChange={(e) => patch(u.id, { role: e.target.value })}>
                        {ROLES.map((r) => <option key={r} value={r}>{t(r)}</option>)}
                      </select>
                    </td>
                    <td>{u.last_active ? day(u.last_active, lang, { year: true }) : '–'}</td>
                    <td>
                      <button type="button" className="pill-btn" style={{ background: 'none', border: 0, padding: 0, cursor: 'pointer' }}
                        onClick={() => patch(u.id, { is_active: !u.is_active })} aria-label={`${u.is_active ? t('Disabled') : t('Active')}: ${u.name}`}>
                        <Pill tone={u.is_active ? 'good' : 'neutral'}>{u.is_active ? t('Active') : t('Disabled')}</Pill>
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <Card title={t('Last model run')}>
            {run ? (
              <>
                <div className="setting-row"><span>{t('Status')}</span><Pill tone={run.status === 'done' ? 'good' : run.status === 'failed' ? 'critical' : 'info'}>{run.status}</Pill></div>
                <div className="setting-row"><span>{t('Date')}</span><span>{day(run.started_at, lang, { year: true })} · {run.trigger}</span></div>
                <div className="setting-row"><span>{t('Run time')}</span><span className="num">{num(totalSec, 1)} s</span></div>
                {run.error && <p className="crit small">{run.error}</p>}
              </>
            ) : <p className="muted">{t('Nothing here right now.')}</p>}
          </Card>
          <Card title={t('Pipeline checks')}>
            {Object.entries(data.checks).map(([k, ok]) => (
              <div className="setting-row" key={k}><span className="small">{k.replaceAll('_', ' ')}</span><Pill tone={ok ? 'good' : 'critical'}>{ok ? t('Passed') : t('Failed')}</Pill></div>
            ))}
          </Card>
          {data.alerts && (
            <Card title={t('Alert channels')}>
              {(['email', 'whatsapp'] as const).map((k) => (
                <div className="setting-row" key={k}><span>{k === 'email' ? t('Email') : 'WhatsApp'}</span>
                  <Pill tone={data.alerts!.channels_available[k] ? 'good' : 'neutral'}>{data.alerts!.channels_available[k] ? t('Set up') : t('Not set up')}</Pill></div>
              ))}
              <p className="muted small">{t('{n} messages tried recently', { n: data.alerts.deliveries.length })}. {t('Set SMTP_HOST or WHATSAPP_TOKEN on the server to send them.')}</p>
            </Card>
          )}
          <Card title={t('Recent uploads')}>
            {data.uploads.slice(0, 5).map((u, i) => (
              <div className="setting-row" key={i}><span className="small">{u.file_name}</span><Pill tone={u.status === 'failed' ? 'critical' : 'good'}>{t(u.status)}</Pill></div>
            ))}
          </Card>
        </div>
      </div>
      <SeasonCalendar onMessage={setToast} />
      <MarketAdmin canEdit={me?.role === 'admin'} onMessage={setToast} />
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
