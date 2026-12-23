// Figma: Forecasts (6:179)
import { useState } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { LineChart } from '../components/LineChart';
import { Card, PageHeader, Pill } from '../components/ui';
import { day, num, pct } from '../lib/format';
import { useI18n } from '../lib/i18n';
import type { Forecasts } from '../lib/types';
import { Link } from '../lib/router';
import { useApi } from '../lib/useApi';

export function ForecastsPage() {
  const { t, lang } = useI18n();
  const [series, setSeries] = useState('Store total');
  const { data, error, loading, reload } = useApi<Forecasts>(`/api/forecasts?series=${encodeURIComponent(series)}`);
  if (loading && !data) return <LoadingState />;
  if (error) return <ErrorState status={error.status} message={error.message} onRetry={reload} />;
  if (!data) return null;
  const last = data.forecast[data.forecast.length - 1]?.week_end ?? data.data_up_to;
  return (
    <>
      <PageHeader
        title={t('Forecasts')}
        subtitle={t('Weekly demand for the next 13 weeks, to {date}', { date: day(last, lang, { year: true }) })}
        actions={<>
          <Link to="/proof" className="btn">{t('Was it right? See the test')}</Link>
          <select className="input" style={{ minWidth: 220 }} aria-label={t('Store total')} value={series} onChange={(e) => setSeries(e.target.value)}>
            {data.series_options.map((s) => <option key={s} value={s}>{s === 'Store total' ? t('Store total') : s}</option>)}
          </select></>
        }
      />
      <Card title={t('Units sold per week: actual and forecast')} right={loading ? <span className="muted small">{t('Loading…')}</span> : undefined}>
        <LineChart history={data.history.slice(-52)} forecast={data.forecast} events={data.upcoming_events} height={280} />
        {data.accuracy && (
          <p className="muted small">
            {t('Forecast error on test weeks (WAPE): {v}%, {model}', { v: num(data.accuracy.wape, 1), model: data.accuracy.model })}
            {' · '}{t('baseline {v}%', { v: num(data.accuracy.baseline_wape, 1) })} ({data.accuracy.baseline})
          </p>
        )}
      </Card>
      <div className="split">
        <Card title={t('By category')}>
          <div className="table-wrap">
            <table>
              <thead><tr><th>{t('Category')}</th><th className="num">{t('Last 13 weeks')}</th><th className="num">{t('Next 13 weeks')}</th><th className="num">{t('Change')}</th><th>{t('Model')}</th></tr></thead>
              <tbody>
                {data.by_category.map((c) => (
                  <tr key={c.category} onClick={() => setSeries(c.category)} style={{ cursor: 'pointer' }}>
                    <td className="strong">{c.category}</td>
                    <td className="num">{num(c.last_13_weeks)}</td>
                    <td className="num strong">{num(c.next_13_weeks)}</td>
                    <td className="num"><Pill tone={(c.change_pct ?? 0) >= 5 ? 'good' : (c.change_pct ?? 0) <= -5 ? 'critical' : 'neutral'}>{pct(c.change_pct, true, 0)}</Pill></td>
                    <td className="muted small">{c.model}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card title={t('Coming seasons')}>
          {data.upcoming_events.length === 0 && <p className="muted">{t('Nothing here right now.')}</p>}
          {data.upcoming_events.map((e) => (
            <div className="setting-row" key={e.event + e.start}>
              <div><div className="strong">{e.event}</div><div className="muted small">{day(e.start, lang, { year: true })} – {day(e.end, lang)}</div></div>
              {e.expected_date && <Pill tone="info">{t('expected date')}</Pill>}
            </div>
          ))}
        </Card>
      </div>
    </>
  );
}
