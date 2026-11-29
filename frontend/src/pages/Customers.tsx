// Figma: Customers (7:266)
import { useState } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { Alert, BarList, Button, Card, PageHeader, Pill, Tabs, Toast, type Tone } from '../components/ui';
import { api } from '../lib/api';
import { day, egp, num } from '../lib/format';
import { useI18n } from '../lib/i18n';
import type { Customers } from '../lib/types';
import { useApi } from '../lib/useApi';

const TONE: Record<string, Tone> = { 'Champions': 'good', 'Loyal customers': 'info', 'New & occasional': 'neutral', 'At risk': 'warning', 'Lost': 'critical' };

export function CustomersPage() {
  const { t, lang } = useI18n();
  const [segment, setSegment] = useState('all');
  const [toast, setToast] = useState<string | null>(null);
  const { data, error, loading, reload } = useApi<Customers>(`/api/customers?limit=50${segment === 'all' ? '' : `&segment=${encodeURIComponent(segment)}`}`);
  if (loading && !data) return <LoadingState />;
  if (error) return <ErrorState status={error.status} message={error.message} onRetry={reload} />;
  if (!data) return null;
  return (
    <>
      <PageHeader
        title={t('Customers')}
        subtitle={t('{n} registered customers grouped by recency, frequency and spend (RFM + K-Means)', { n: num(data.total) })}
        actions={<Button variant="primary" onClick={() => api.download('/api/customers/export', 'decisionai_customers.xlsx').catch((e: Error) => setToast(e.message))}>{t('Export contact list')}</Button>}
      />
      {data.high_value_lapsed > 0 && (
        <Alert tone="critical">
          <b>{t('Call {n} high-value customers this week.', { n: num(data.high_value_lapsed) })}</b>{' '}
          {t('They are in the top 10% by spend but have not ordered for over 6 months.')}
        </Alert>
      )}
      <div className="grid grid-5">
        {data.segments.map((s) => (
          <button key={s.segment} type="button" className="card kpi" style={{ textAlign: 'start', cursor: 'pointer', font: 'inherit', color: 'inherit' }}
            aria-pressed={segment === s.segment} onClick={() => setSegment(segment === s.segment ? 'all' : s.segment)}>
            <span className="label"><Pill tone={TONE[s.segment] ?? 'neutral'}>{t(s.segment)}</Pill></span>
            <span className="value num">{num(s.customers)}</span>
            <span className="note">{egp(s.past_spend_egp, lang)} · {t(s.action)}</span>
          </button>
        ))}
      </div>
      <div className="split">
        <Card title={t('Contact this week')} right={
          <Tabs label={t('Segment')} value={segment} onChange={setSegment}
            options={[{ value: 'all', label: t('All segments') }, ...data.segments.map((s) => ({ value: s.segment, label: t(s.segment) }))]} />
        }>
          <div className="table-wrap">
            <table>
              <thead><tr><th>{t('Customer')}</th><th>{t('Segment')}</th><th className="num">{t('Last order')}</th><th className="num">{t('Orders')}</th><th className="num">{t('Sales')}</th><th>{t('Suggested action')}</th></tr></thead>
              <tbody>
                {data.contacts.length === 0 && <tr><td colSpan={6} className="muted">{t('Nothing here right now.')}</td></tr>}
                {data.contacts.map((c) => (
                  <tr key={c.customer_id}>
                    <td><div className="strong">{c.customer_id}</div><div className="muted small">{c.favourite_category} · {c.preferred_channel}</div></td>
                    <td>{c.alert_high_value_lapsed ? <Pill tone="critical">{t('High-value lapsed')}</Pill> : <Pill tone={TONE[c.segment] ?? 'neutral'}>{t(c.segment)}</Pill>}</td>
                    <td className="num">{c.recency_days === 0 ? t('today') : t('{n} days', { n: num(c.recency_days) })}</td>
                    <td className="num">{num(c.frequency)}</td>
                    <td className="num strong">{egp(c.monetary_egp, lang, false)}</td>
                    <td className="small"><div className="strong">{t(c.action)}</div><div className="muted">{c.message}</div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card title={t('Sales')}>
          <BarList rows={data.segments.map((s) => ({ label: t(s.segment), sub: num(s.customers), value: s.past_spend_egp }))} format={(v) => egp(v, lang)} />
          <p className="muted small">{t('Data up to {date} · plan for the next 13 weeks', { date: day(data.data_up_to, lang, { year: true }) })}</p>
        </Card>
      </div>
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
