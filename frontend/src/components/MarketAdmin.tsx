// Admin: market data. The dollar, gold and EGX 30 are fetched live; fuel prices, inflation and the Central Bank's
// rates are entered here when they are announced, and every shop's Overview shows them at once.
import { useState } from 'react';
import { Button, Card, Pill } from './ui';
import { MarketValue } from './MarketCard';
import { api, ApiError } from '../lib/api';
import { day } from '../lib/format';
import { useI18n } from '../lib/i18n';
import type { MarketData, MarketIndicator } from '../lib/types';
import { useApi } from '../lib/useApi';

const SOURCE = { live: ['Live', 'good'], auto: ['Checked automatically', 'good'], admin: ['Set by admin', 'good'], default: ['Announced', 'info'] } as const;

export function MarketAdmin({ canEdit, onMessage }: { canEdit: boolean; onMessage: (m: string) => void }) {
  const { t, lang } = useI18n();
  const { data, reload } = useApi<MarketData>('/api/market');
  const [editing, setEditing] = useState<string | null>(null);
  const [form, setForm] = useState({ value: '', as_of: '', note: '' });
  const [busy, setBusy] = useState(false);
  if (!data) return null;
  const fail = (e: unknown) => onMessage(e instanceof ApiError ? e.message : t('Something went wrong.'));

  async function updateNow() {
    setBusy(true);
    try {
      const r = await api.post<MarketData & { results: Record<string, string> }>('/api/admin/market/sync');
      const bad = Object.entries(r.results).filter(([, v]) => v !== 'ok');
      onMessage(bad.length ? `${t('Some values could not be updated:')} ${bad.map(([k, v]) => `${k} (${v})`).join(', ')}` : t('Market data updated.'));
      reload();
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  async function save(m: MarketIndicator) {
    setBusy(true);
    try {
      await api.put(`/api/admin/market/${m.key}`, { value: Number(form.value), as_of: form.as_of, note: form.note });
      setEditing(null);
      reload();
      onMessage(t('Value saved. Every shop sees it now.'));
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  const start = (m: MarketIndicator) => {
    setEditing(m.key);
    setForm({ value: m.value === null ? '' : String(m.value), as_of: new Date().toISOString().slice(0, 10), note: '' });
  };

  async function checkNow() {
    setBusy(true);
    try {
      const r = await api.post<MarketData & { results: Record<string, string> }>('/api/admin/market/check');
      const updated = Object.entries(r.results).filter(([, v]) => v === 'updated').map(([k]) => k);
      const doubt = Object.entries(r.results).filter(([, v]) => v.startsWith('rejected') || v.startsWith('failed'));
      onMessage([updated.length ? `${t('Updated:')} ${updated.join(', ')}` : t('No new announcements.'),
        doubt.length ? `${t('Check by hand:')} ${doubt.map(([k, v]) => `${k} (${v})`).join(', ')}` : ''].filter(Boolean).join(' '));
      reload();
    } catch (e) { fail(e); } finally { setBusy(false); }
  }

  return (
    <Card title={t('Market data')}
      right={canEdit ? <>
        {data.auto_check && <><Button size="small" disabled={busy} onClick={() => void checkNow()}>{t('Check announcements')}</Button>{' '}</>}
        <Button size="small" disabled={busy} onClick={() => void updateNow()}>{t('Update now')}</Button>
      </> : undefined}>
      <p className="muted small">
        {t('The dollar, gold and EGX 30 update live every {n} minutes.', { n: data.every_minutes })}{' '}
        {data.auto_check
          ? t('Fuel prices, inflation and the Central Bank rates are checked against the official announcements every {n} hours; a value is taken only with its source link. You can still correct any of them here.', { n: data.check_every_hours })
          : t('Fuel prices, inflation and the Central Bank rates change when they are announced: enter the new value here. Add ANTHROPIC_API_KEY to the server to check them automatically.')}{' '}
        {data.last_sync ? t('Last update: {d}.', { d: day(data.last_sync, lang, { year: true }) }) : data.live ? t('First update is running.') : t('Live updates are off.')}
        {data.last_check && <> {t('Last check: {d}.', { d: day(data.last_check, lang, { year: true }) })}</>}
      </p>
      <div className="table-wrap">
        <table>
          <thead><tr><th>{t('Indicator')}</th><th>{t('Value')}</th><th>{t('Date')}</th><th>{t('Source')}</th>{canEdit && <th />}</tr></thead>
          <tbody>
            {data.indicators.map((m) => (
              <tr key={m.key}>
                <td>{t(m.label)}</td>
                <td className="num">
                  {editing === m.key
                    ? <input className="input" type="number" step="any" min="0" value={form.value} aria-label={t('Value')}
                        onChange={(e) => setForm({ ...form, value: e.target.value })} />
                    : <MarketValue m={m} />}
                </td>
                <td>
                  {editing === m.key
                    ? <input className="input" type="date" value={form.as_of} aria-label={t('Date')} onChange={(e) => setForm({ ...form, as_of: e.target.value })} />
                    : m.as_of ? day(m.as_of, lang, { year: true }) : '–'}
                </td>
                <td>
                  {editing === m.key
                    ? <input className="input" placeholder={t('Source, for example CAPMAS, December 2026')} value={form.note}
                        onChange={(e) => setForm({ ...form, note: e.target.value })} aria-label={t('Note')} />
                    : m.source ? <><Pill tone={SOURCE[m.source][1]}>{t(SOURCE[m.source][0])}</Pill>{' '}
                        {/^https?:\/\//.test(m.note)
                          ? <a className="small" href={m.note} target="_blank" rel="noreferrer">{new URL(m.note).hostname.replace(/^www\./, '')}</a>
                          : <span className="muted small">{m.note}</span>}</> : '–'}
                </td>
                {canEdit && (
                  <td style={{ whiteSpace: 'nowrap' }}>
                    {m.live ? null : editing === m.key ? (
                      <>
                        <Button size="small" variant="primary" disabled={busy || !form.value || !form.as_of} onClick={() => void save(m)}>{t('Save')}</Button>{' '}
                        <Button size="small" onClick={() => setEditing(null)}>{t('Cancel')}</Button>
                      </>
                    ) : <Button size="small" onClick={() => start(m)}>{t('Edit')}</Button>}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small"><a href={data.attribution.url} target="_blank" rel="noreferrer">{t(data.attribution.label)}</a></p>
    </Card>
  );
}
