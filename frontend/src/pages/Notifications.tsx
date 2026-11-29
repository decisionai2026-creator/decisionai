// Notifications: alerts from every analysis (urgent restocks, purchase plan, customers to call, seasons) and billing.
import { useState } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { Button, Card, PageHeader, Pill, Tabs, type Tone } from '../components/ui';
import { api } from '../lib/api';
import { day } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { Link, navigate } from '../lib/router';
import type { NotificationItem, NotificationsData } from '../lib/types';
import { useApi } from '../lib/useApi';
import { useUnread } from '../lib/unread';

const TONE: Record<NotificationItem['level'], Tone> = { critical: 'critical', warning: 'warning', info: 'info', good: 'good' };
const KIND_LABEL: Record<string, string> = {
  urgent_restock: 'Restock', weekly_plan: 'Purchase plan', high_value: 'Customers', seasons: 'Season',
  analysis_failed: 'Analysis', billing: 'Billing',
};
const STATUS: Record<string, { label: string; tone: Tone }> = {
  sent: { label: 'Sent', tone: 'good' }, failed: { label: 'Failed', tone: 'critical' }, not_configured: { label: 'Not set up', tone: 'neutral' },
};

export function NotificationsPage() {
  const { t, lang } = useI18n();
  const [filter, setFilter] = useState<'all' | 'unread'>('all');
  const { data, error, loading, reload } = useApi<NotificationsData>(`/api/notifications${filter === 'unread' ? '?unread_only=true' : ''}`);
  const { setUnread } = useUnread();
  if (loading && !data) return <LoadingState />;
  if (error) return <ErrorState status={error.status} message={error.message} onRetry={reload} />;
  if (!data) return null;

  async function open(n: NotificationItem) {
    if (!n.read) {
      const r = await api.post<{ unread: number }>(`/api/notifications/${n.id}/read`).catch(() => null);
      if (r) setUnread(r.unread);
    }
    if (n.link) navigate(n.link); else reload();
  }
  async function readAll() {
    await api.post('/api/notifications/read-all').catch(() => null);
    setUnread(0);
    reload();
  }
  const channelLine = (key: 'email' | 'whatsapp', label: string) => {
    const on = data.channels[key];
    const ready = data.channels_available[key];
    return (
      <div className="setting-row" key={key}>
        <span>{t(label)}</span>
        <Pill tone={on && ready ? 'good' : on ? 'warning' : 'neutral'}>{on ? (ready ? t('On') : t('On, not set up on the server')) : t('Off')}</Pill>
      </div>
    );
  };

  return (
    <>
      <PageHeader title={t('Notifications')}
        subtitle={data.unread ? t('{n} unread', { n: data.unread }) : t('You are all caught up.')}
        actions={<Button onClick={readAll} disabled={!data.unread}>{t('Mark all as read')}</Button>} />
      <div className="split">
        <Card right={<Tabs label={t('Notifications')} value={filter} onChange={setFilter}
          options={[{ value: 'all', label: t('All') }, { value: 'unread', label: t('Unread') }]} />} title={t('Alerts')}>
          {data.items.length === 0 && <p className="muted">{t('Nothing here right now.')}</p>}
          <ul className="notes">
            {data.items.map((n) => (
              <li key={n.id}>
                <button type="button" className={`note${n.read ? '' : ' unread'}`} onClick={() => open(n)}>
                  <span className={`dot tone-${TONE[n.level]}`} aria-hidden="true" />
                  <span className="note-body">
                    <span className="note-top">
                      <span className="strong">{n.title}</span>
                      <Pill tone={TONE[n.level]}>{t(KIND_LABEL[n.kind] ?? n.kind)}</Pill>
                    </span>
                    {n.body && <span className="muted small">{n.body}</span>}
                    <span className="muted small">{n.created_at ? day(n.created_at, lang, { weekday: true }) : ''}{!n.read && <> · <b>{t('New')}</b></>}</span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </Card>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <Card title={t('How you get alerts')}>
            {channelLine('email', 'Email')}
            {channelLine('whatsapp', 'WhatsApp')}
            <p className="muted small">{t('Choose which alerts you get and how in')} <Link to="/settings">{t('Settings')}</Link>. {t('WhatsApp uses the mobile number in your')} <Link to="/profile">{t('Profile')}</Link>.</p>
          </Card>
          <Card title={t('Recently sent')}>
            {data.deliveries.length === 0 && <p className="muted small">{t('Nothing has been sent yet.')}</p>}
            {data.deliveries.map((d, i) => (
              <div className="setting-row" key={i}>
                <span className="small"><span className="strong">{d.channel === 'email' ? t('Email') : 'WhatsApp'}</span> · {d.subject || d.kind}
                  <div className="muted">{d.recipient} · {d.created_at ? day(d.created_at, lang) : ''}</div></span>
                <Pill tone={STATUS[d.status]?.tone ?? 'neutral'}>{t(STATUS[d.status]?.label ?? d.status)}</Pill>
              </div>
            ))}
          </Card>
        </div>
      </div>
    </>
  );
}
