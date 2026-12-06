// Admin: season calendar. Dates are computed for every year, confirmed by the online holiday calendar,
// and an admin can correct any date (for example right after Dar al-Ifta's announcement).
import { useState } from 'react';
import { Button, Card, Pill } from './ui';
import { api, ApiError } from '../lib/api';
import { day } from '../lib/format';
import { useI18n } from '../lib/i18n';
import type { CalendarData, CalendarDateRow } from '../lib/types';
import { useApi } from '../lib/useApi';

const SOURCE_TONE = { admin: 'good', synced: 'good', official: 'info', computed: 'warning' } as const;
const SOURCE_LABEL = { admin: 'Set by admin', synced: 'Online calendar', official: 'Announced', computed: 'Expected' } as const;

export function SeasonCalendar({ onMessage }: { onMessage: (m: string) => void }) {
  const { t, lang } = useI18n();
  const { data, reload } = useApi<CalendarData>('/api/admin/calendar');
  const [editing, setEditing] = useState<string | null>(null);
  const [value, setValue] = useState('');
  const [busy, setBusy] = useState(false);
  if (!data) return null;
  const fail = (e: unknown) => onMessage(e instanceof ApiError ? e.message : t('Something went wrong.'));
  const id = (r: CalendarDateRow) => `${r.key}-${r.year}`;

  async function save(r: CalendarDateRow, date: string | null) {
    setBusy(true);
    try {
      await api.put(`/api/admin/calendar/${r.key}/${r.year}`, { date });
      reload();
      setEditing(null);
      onMessage(date ? t('Date saved. Forecast screens and alerts use it now.') : t('Back to the automatic date.'));
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  async function syncNow() {
    setBusy(true);
    try {
      const res = await api.post<{ status: string; found: number; changed: number; error: string }>('/api/admin/calendar/sync');
      onMessage(res.status === 'ok' ? t('Calendar synced: {n} dates found, {c} changed.', { n: res.found, c: res.changed })
        : res.status === 'off' ? t('Online sync is off (no calendar link set on the server).') : res.error);
      reload();
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  const last = data.sync.last_sync;
  const today = new Date().toISOString().slice(0, 10);
  const rows = data.dates.filter((r) => r.date >= today).slice(0, 16);

  return (
    <Card title={t('Season calendar')}
      right={data.can_edit ? <Button size="small" disabled={busy} onClick={() => void syncNow()}>{t('Sync now')}</Button> : undefined}>
      <p className="muted small">
        {t('Dates are calculated for every year (Hijri calendar for Ramadan and Eid), then confirmed by the online Egypt holiday calendar. An admin can correct any date.')}
        {' '}
        {last ? t('Last sync: {d} ({s}).', { d: day(last.at, lang, { year: true }), s: t(last.status) }) : data.sync.feed ? t('First sync is running.') : t('Online sync is off.')}
      </p>
      <div className="table-wrap">
        <table>
          <thead><tr><th>{t('Season')}</th><th>{t('Date')}</th><th>{t('Source')}</th>{data.can_edit && <th />}</tr></thead>
          <tbody>
            {rows.map((r) => (
              <tr key={id(r)}>
                <td>{t(r.label)}</td>
                <td>
                  {editing === id(r)
                    ? <input className="input" type="date" value={value} onChange={(e) => setValue(e.target.value)} aria-label={t('New date')} />
                    : day(r.date, lang, { weekday: true, year: true })}
                  {r.source !== 'computed' && r.computed && r.computed !== r.date && (
                    <div className="muted small">{t('Calculated: {d}', { d: day(r.computed, lang) })}</div>
                  )}
                </td>
                <td><Pill tone={SOURCE_TONE[r.source]}>{t(SOURCE_LABEL[r.source])}</Pill></td>
                {data.can_edit && (
                  <td style={{ whiteSpace: 'nowrap' }}>
                    {editing === id(r) ? (
                      <>
                        <Button size="small" variant="primary" disabled={busy || !value} onClick={() => void save(r, value)}>{t('Save')}</Button>{' '}
                        <Button size="small" onClick={() => setEditing(null)}>{t('Cancel')}</Button>
                      </>
                    ) : (
                      <>
                        <Button size="small" onClick={() => { setEditing(id(r)); setValue(r.date); }}>{t('Correct')}</Button>{' '}
                        {r.source === 'admin' && <Button size="small" disabled={busy} onClick={() => void save(r, null)}>{t('Reset')}</Button>}
                      </>
                    )}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}
