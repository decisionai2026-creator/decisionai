// Weekly, monthly and annual sales reports: totals compared with the previous period and last year,
// highlights in plain words, sales by day or month, best products, categories and channels. Excel or print/PDF.
import { useState } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { useWidth } from '../components/LineChart';
import { BarList, Button, Card, KpiCard, PageHeader, Tabs, Toast } from '../components/ui';
import { api } from '../lib/api';
import { day, egp, monthLabel, num, pct } from '../lib/format';
import { type Lang, useI18n } from '../lib/i18n';
import { Count } from '../components/motion';
import type { Report, ReportPeriod } from '../lib/types';
import { useApi } from '../lib/useApi';

const WORD: Record<Lang, Record<ReportPeriod, string>> = {
  en: { week: 'week', month: 'month', year: 'year' }, ar: { week: 'الأسبوع', month: 'الشهر', year: 'العام' },
};

function periodName(r: { period: ReportPeriod; start: string; end: string }, lang: Lang): string {
  if (r.period === 'year') return r.start.slice(0, 4);
  if (r.period === 'month') return `${monthLabel(r.start, lang)} ${r.start.slice(0, 4)}`;
  return `${day(r.start, lang)} – ${day(r.end, lang, { year: true })}`;
}

function Bars({ r }: { r: Report }) {
  const { lang } = useI18n();
  const [box, W] = useWidth();
  const H = 220, L = 8, B = 24, T = 18;
  const rows = r.breakdown;
  const max = Math.max(1, ...rows.map((b) => b.sales_egp));
  const bw = (W - L * 2) / Math.max(1, rows.length);
  const tick = (b: Report['breakdown'][number], i: number) => {
    if (r.period === 'year') return monthLabel(b.key, lang);
    if (r.period === 'week') return day(b.date, lang, { weekday: true }).split(' ')[0];
    return i % 5 === 0 || i === rows.length - 1 ? String(Number(b.date.slice(8, 10))) : '';
  };
  const best = rows.reduce((m, b, i) => (b.sales_egp > rows[m].sales_egp ? i : m), 0);
  return (
    <div className="chart" ref={box}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label="Sales" style={{ direction: 'ltr' }}>
        {rows.map((b, i) => {
          const h = ((H - T - B) * b.sales_egp) / max;
          const x = L + i * bw + Math.min(4, bw * 0.15);
          const w = Math.max(2, bw - Math.min(8, bw * 0.3));
          const when = r.period === 'year' ? `${monthLabel(b.key, lang)} ${b.key.slice(0, 4)}` : day(b.date, lang, { weekday: true });
          return (
            <g key={b.key}>
              <rect className="grow-bar" style={{ animationDelay: `${i * 25}ms` }} x={x} y={H - B - h} width={w} height={Math.max(h, b.future ? 0 : 1)} rx="3"
                fill={b.future ? 'var(--border-default)' : i === best && b.sales_egp > 0 ? 'var(--brand-gold)' : 'var(--accent-default)'}>
                <title>{`${when}: ${b.future ? '–' : egp(b.sales_egp, lang, false)}`}</title>
              </rect>
              <text x={x + w / 2} y={H - 8} textAnchor="middle" fontSize="11" fill="var(--text-muted)">{tick(b, i)}</text>
              {i === best && b.sales_egp > 0 && (
                <text x={x + w / 2} y={H - B - h - 5} textAnchor="middle" fontSize="11" fill="var(--text-secondary)">{egp(b.sales_egp, lang)}</text>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export function ReportsPage() {
  const { t, lang } = useI18n();
  const [period, setPeriod] = useState<ReportPeriod>('month');
  const [start, setStart] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const qs = `period=${period}${start ? `&start=${start}` : ''}`;
  const { data, error, loading, reload } = useApi<Report>(`/api/reports?${qs}`);
  const choose = (p: ReportPeriod) => { setPeriod(p); setStart(null); };

  const tabs = <Tabs label={t('Report period')} value={period} onChange={choose}
    options={[{ value: 'week', label: t('Weekly') }, { value: 'month', label: t('Monthly') }, { value: 'year', label: t('Annual') }]} />;
  if (loading && !data) return <><PageHeader title={t('Reports')} actions={tabs} /><LoadingState /></>;
  if (error) return <><PageHeader title={t('Reports')} actions={tabs} /><ErrorState status={error.status} message={error.message} onRetry={reload} /></>;
  if (!data || data.empty) return null;
  const r = data;
  const tt = r.totals, ch = r.change_pct;
  const w = WORD[lang][r.period];
  const vsPrev = (v: number | null | undefined) => (ch ? t('{v} vs previous {period}', { v: pct(v, true), period: w }) : t('No earlier data'));

  const highlight = (h: Report['highlights'][number]) => {
    const v = h.values;
    switch (h.key) {
      case `sales_up_${r.period}`: return t('Sales are up {pct} on the previous {period}.', { pct: pct(Number(v.pct)), period: w });
      case `sales_down_${r.period}`: return t('Sales are down {pct} on the previous {period}.', { pct: pct(Number(v.pct)), period: w });
      case 'ly_up': return t('That is {pct} more than the same {period} last year.', { pct: pct(Number(v.pct)), period: w });
      case 'ly_down': return t('That is {pct} less than the same {period} last year.', { pct: pct(Number(v.pct)), period: w });
      case 'top_product': return t('Best-selling product: {name} ({egp}).', { name: String(v.name), egp: egp(Number(v.egp), lang) });
      case 'fastest_category': return t('Fastest-growing category: {name} ({pct}).', { name: String(v.name), pct: pct(Number(v.pct), true) });
      case 'best_day': return t('Best day: {day} ({egp}).', { day: day(String(v.date), lang, { weekday: true }), egp: egp(Number(v.egp), lang) });
      case 'best_month': return t('Best month: {month} ({egp}).', { month: monthLabel(String(v.month), lang), egp: egp(Number(v.egp), lang) });
      case 'new_customers': return t('{n} new customers bought for the first time.', { n: num(Number(v.n)) });
      case 'returns': return t('Returns: {egp}. Check why products came back.', { egp: egp(Number(v.egp), lang) });
      default: return null;
    }
  };
  const exportXlsx = () => api.download(`/api/reports/export?period=${r.period}&start=${r.start}`, `decisionai_${r.period}ly_report.xlsx`)
    .catch((e: Error) => setToast(t(e.message)));

  return (
    <>
      <PageHeader title={t('Reports')}
        subtitle={r.partial ? t('{name} so far · data up to {date}', { name: periodName(r, lang), date: day(r.data_up_to, lang, { year: true }) })
          : periodName(r, lang)}
        actions={tabs} />
      <div className="report-bar no-print">
        <Button size="small" disabled={!r.previous_start} onClick={() => setStart(r.previous_start)} aria-label={t('Previous')}>
          {lang === 'ar' ? '→' : '←'} {t('Previous')}
        </Button>
        <select className="input" aria-label={t('Choose the period')} value={r.start} onChange={(e) => setStart(e.target.value)}>
          {r.periods.map((p) => <option key={p.start} value={p.start}>{periodName({ period: r.period, start: p.start, end: p.end }, lang)}</option>)}
        </select>
        <Button size="small" disabled={!r.next_start} onClick={() => setStart(r.next_start)} aria-label={t('Next')}>
          {t('Next')} {lang === 'ar' ? '←' : '→'}
        </Button>
        <span style={{ flex: 1 }} />
        <Button size="small" onClick={exportXlsx}>{t('Download Excel')}</Button>
        <Button size="small" onClick={() => window.print()}>{t('Print or save as PDF')}</Button>
      </div>
      <div className="print-only"><h1>Decisionai · {t('Reports')}</h1><p>{periodName(r, lang)}</p></div>
      {r.partial && <p className="muted small">{t('This {period} is not over yet. Comparisons use the same number of days ({n}).', { period: w, n: r.days_covered })}</p>}

      <div className="grid grid-4">
        <KpiCard label={t('Sales')} value={<Count value={tt.sales_egp} format={(v) => egp(v, lang)} />} note={vsPrev(ch?.sales_egp)} />
        <KpiCard label={t('Gross profit')} value={<Count value={tt.gross_profit_egp} format={(v) => egp(v, lang)} />}
          note={`${t('Margin')} ${pct(tt.gross_margin_pct)}`} />
        <KpiCard label={t('Orders')} value={<Count value={tt.orders} format={(v) => num(v)} />} note={`${t('Average order')} ${egp(tt.avg_order_egp, lang)}`} />
        <KpiCard label={t('Customers')} value={<Count value={tt.customers} format={(v) => num(v)} />} note={t('{n} new', { n: num(tt.new_customers) })} />
      </div>

      <div className="split-even">
        <Card title={<span className="gold-title">{t('In short')}</span>}>
          <ul className="features">{r.highlights.map((h, i) => { const s = highlight(h); return s ? <li key={i}>{s}</li> : null; })}</ul>
        </Card>
        <Card title={t('Compared with')}>
          <div className="table-wrap">
            <table>
              <thead><tr><th /><th className="num">{t('This {period}', { period: w })}</th><th className="num">{t('Previous {period}', { period: w })}</th>
                {r.last_year && <th className="num">{t('Same {period} last year', { period: w })}</th>}</tr></thead>
              <tbody>
                {([['Sales', 'sales_egp', true], ['Gross profit', 'gross_profit_egp', true], ['Orders', 'orders', false], ['Units sold', 'units', false],
                   ['Customers', 'customers', false]] as const).map(([name, k, money]) => {
                  const f = (x: number | undefined) => (x === undefined ? '–' : money ? egp(x, lang) : num(x));
                  return (
                    <tr key={k}><td className="strong">{t(name)}</td><td className="num">{f(tt[k])}</td><td className="num">{f(r.previous?.[k])}</td>
                      {r.last_year && <td className="num">{f(r.last_year[k])}</td>}</tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Card>
      </div>

      <Card title={r.period === 'year' ? t('Sales by month') : t('Sales by day')}><Bars r={r} /></Card>

      <Card title={t('Best-selling products')}>
        <div className="table-wrap">
          <table>
            <thead><tr><th>#</th><th>{t('Product')}</th><th className="num">{t('Units')}</th><th className="num">{t('Sales')}</th></tr></thead>
            <tbody>
              {r.top_products.map((p, i) => (
                <tr key={p.product_id}><td>{i + 1}</td><td><span className="strong">{p.description}</span> <span className="muted small">{p.product_id}</span></td>
                  <td className="num">{num(p.units)}</td><td className="num">{egp(p.sales_egp, lang, false)}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="split-even">
        <Card title={t('By category')}>
          <BarList rows={r.by_category.map((c) => ({ label: c.category, sub: c.change_pct === null ? undefined : pct(c.change_pct, true), value: c.sales_egp }))}
            format={(v) => egp(v, lang)} />
        </Card>
        <Card title={t('Channel')}>
          <BarList rows={r.by_channel.map((c) => ({ label: t(c.channel), value: c.sales_egp }))} format={(v) => egp(v, lang)} />
        </Card>
      </div>
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
