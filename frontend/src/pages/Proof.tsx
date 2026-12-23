// The proof: 13 weeks were hidden from Decisionai, it forecast them, and this page shows what really sold. Made to print.
import { ErrorState, LoadingState } from '../components/Layout';
import { niceStep, useWidth } from '../components/LineChart';
import { Alert, Button, Card, KpiCard, PageHeader, Pill } from '../components/ui';
import { useAuth } from '../lib/auth';
import { day, num, pct } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { Link } from '../lib/router';
import { useApi } from '../lib/useApi';

interface Week { week_end: string; actual: number; forecast: number; simple: number }
interface Cat { category: string; actual: number; forecast: number; simple: number; closer: boolean }
interface Proof {
  ready: boolean; weeks_needed?: number; start: string; end: string; learned_weeks: number; weeks: Week[]; categories: Cat[]; sold: number; said: number; simple_said: number;
  error_pct: number; simple_error_pct: number; close_weeks: number; categories_closer: number; verdict: 'better' | 'worse' | 'draw';
}
const LINES = [['simple', 'Average of 8 weeks', 'var(--text-muted)', 1.5, '2 4'], ['actual', 'What really sold', 'var(--text-primary)', 2.5, ''], ['forecast', 'What Decisionai said', 'var(--brand-gold)', 2.5, '6 4']] as const;

function Chart({ weeks }: { weeks: Week[] }) {
  const { t, lang } = useI18n();
  const [box, W] = useWidth();
  const H = 280, L = 48, R = 14, T = 12, B = 28;
  const top = Math.max(...weeks.flatMap((w) => [w.actual, w.forecast, w.simple]), 1);
  const step = niceStep(top / 4), hi = Math.ceil(top / step) * step;
  const X = (i: number) => L + (i / Math.max(1, weeks.length - 1)) * (W - L - R);
  const Y = (v: number) => T + (H - T - B) * (1 - v / hi);
  const every = W < 560 ? 4 : 2;
  return (
    <div className="chart" ref={box}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={t('Units sold each week against the forecast')} style={{ direction: 'ltr' }}>
        {Array.from({ length: Math.round(hi / step) + 1 }, (_, i) => i * step).map((v) => (
          <g key={v}><line x1={L} x2={W - R} y1={Y(v)} y2={Y(v)} stroke="var(--border-default)" /><text x={L - 6} y={Y(v) + 4} textAnchor="end" fontSize="11" fill="var(--text-muted)">{num(v)}</text></g>))}
        {LINES.map(([k, , colour, width, dash]) => <path key={k} d={weeks.map((w, i) => `${i ? 'L' : 'M'}${X(i).toFixed(1)} ${Y(w[k]).toFixed(1)}`).join(' ')} fill="none" stroke={colour} strokeWidth={width} strokeDasharray={dash} strokeLinejoin="round" />)}
        {weeks.map((w, i) => i % every === 0 && <text key={w.week_end} x={X(i)} y={H - 8} textAnchor={i === 0 ? 'start' : i === weeks.length - 1 ? 'end' : 'middle'} fontSize="11" fill="var(--text-muted)">{day(w.week_end, lang)}</text>)}
        {weeks.map((w, i) => <rect key={w.week_end} x={X(i) - (W - L - R) / 24} y={T} width={(W - L - R) / 12} height={H - T - B} fill="transparent"><title>{`${day(w.week_end, lang)}: ${LINES.map(([k, n]) => `${t(n)} ${num(w[k])}`).join(' · ')}`}</title></rect>)}
      </svg>
      <div className="legend" style={{ flexWrap: 'wrap' }}>{[1, 2, 0].map((i) => { const [k, n, c, w, d] = LINES[i]; return <span key={k} style={{ whiteSpace: 'nowrap' }}><svg width="22" height="4" style={{ width: 22, flex: 'none' }} aria-hidden="true"><line x1="0" y1="2" x2="22" y2="2" stroke={c} strokeWidth={w} strokeDasharray={d} /></svg>{t(n)}</span>; })}</div>
    </div>
  );
}

export function ProofPage() {
  const { t, lang } = useI18n();
  const { user } = useAuth();
  const { data, error, loading, reload } = useApi<Proof>('/api/forecasts/proof');
  const head = <PageHeader title={t('Was the forecast right?')} subtitle={t('Tested on your own sales, in weeks Decisionai had not seen.')} actions={data?.ready && <span className="no-print"><Button variant="primary" onClick={() => window.print()}>{t('Print or save as PDF')}</Button></span>} />;
  if (loading && !data) return <>{head}<LoadingState /></>;
  if (error) return <>{head}<ErrorState status={error.status} message={error.message} onRetry={reload} /></>;
  if (!data) return head;
  if (!data.ready) return <>{head}<Card title={t('Not enough sales history yet')}><p>{t('The test needs {n} weeks of sales: it learns from the older weeks and is tested on the last 13.', { n: data.weeks_needed ?? 39 })}</p><Link to="/upload" className="btn btn-fit">{t('Upload data')}</Link></Card></>;
  const off = Math.abs(data.said / data.sold - 1) * 100;
  return (
    <>{head}
      <p className="print-only"><b>{user?.store_name}</b> · Decisionai</p>
      <Card title={t('How the test works')}><p>{t('We hid your sales from {from} to {to}. Decisionai learned only from the {n} weeks before, and said what would sell. Then we compared that with what really sold.', { from: day(data.start, lang, { year: true }), to: day(data.end, lang, { year: true }), n: data.learned_weeks })}</p></Card>
      {data.verdict === 'better' && <Alert tone="info"><b>{t('Decisionai was closer than the usual way.')}</b> {t('Weekly error {a}, against {b} for the average of the last 8 weeks.', { a: pct(data.error_pct), b: pct(data.simple_error_pct) })}</Alert>}
      {data.verdict === 'draw' && <Alert tone="info"><b>{t('Both ways were equally close.')}</b> {t('Weekly error {a}, against {b} for the average of the last 8 weeks.', { a: pct(data.error_pct), b: pct(data.simple_error_pct) })}</Alert>}
      {data.verdict === 'worse' && <Alert tone="warning"><b>{t('This time the simple average was closer.')}</b> {t('Weekly error {a}, against {b} for the average of the last 8 weeks.', { a: pct(data.error_pct), b: pct(data.simple_error_pct) })} {t('When the gap is large, Decisionai switches to the average for you.')}</Alert>}
      <div className="grid grid-4">
        <KpiCard label={t('What really sold')} value={num(data.sold)} note={t('pieces in 13 weeks')} />
        <KpiCard label={t('What Decisionai said')} value={num(data.said)} note={t('{p} away from the real number', { p: pct(off) })} />
        <KpiCard label={t('Close weeks')} value={`${data.close_weeks} / ${data.weeks.length}`} note={t('Within 20% of what sold')} />
        <KpiCard label={t('Categories where it was closer')} value={`${data.categories_closer} / ${data.categories.length}`} note={t('Than the average of 8 weeks')} />
      </div>
      <Card title={t('Week by week')}><Chart weeks={data.weeks} /></Card>
      <Card title={t('By category')}><div className="table-wrap"><table>
        <thead><tr><th>{t('Category')}</th><th className="num">{t('What really sold')}</th><th className="num">{t('What Decisionai said')}</th><th className="num">{t('Average of 8 weeks')}</th><th>{t('Closer')}</th></tr></thead>
        <tbody>{data.categories.map((c) => <tr key={c.category}><td className="strong">{t(c.category)}</td><td className="num">{num(c.actual)}</td><td className="num">{num(c.forecast)}</td><td className="num">{num(c.simple)}</td><td><Pill tone={c.closer ? 'good' : 'neutral'}>{c.closer ? 'Decisionai' : t('Average')}</Pill></td></tr>)}</tbody>
      </table></div></Card>
      <p className="muted small">{t('This is one test on past sales, not a promise about the future. Weeks when a product was out of stock count as low sales, because the data cannot show what customers wanted.')}</p>
    </>
  );
}
