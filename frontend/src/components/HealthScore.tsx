// Business health score card for the Overview: one score out of 100, the six parts behind it, and what to do next.
import { Count, reducedMotion } from './motion';
import { Card, Pill } from './ui';
import { egp, num, pct } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { Link } from '../lib/router';
import { useApi } from '../lib/useApi';

type Level = 'strong' | 'good' | 'attention' | 'risk' | 'none';
interface Part {
  key: string; score: number | null; level: Level; value: number | null; weight: number; link: string; reason: string;
  compare?: string; urgent?: number; products?: number; slow_share_pct?: number; lost_egp?: number; top?: string | null;
  customers?: number; overdue_egp?: number; people_overdue?: number;
}
export interface Health { score: number | null; level: Level; as_of: string; parts: Part[]; parts_used?: number; strongest: string | null; weakest: string | null }

const TONE: Record<Level, 'good' | 'info' | 'warning' | 'critical' | 'neutral'> = { strong: 'good', good: 'info', attention: 'warning', risk: 'critical', none: 'neutral' };
const LEVEL: Record<Level, string> = { strong: 'Strong', good: 'Good', attention: 'Needs attention', risk: 'At risk', none: 'Not enough data' };
const NAME: Record<string, string> = {
  sales_trend: 'Sales trend', margin: 'Profit margin', stock: 'Stock health', leaks: 'Money leaks',
  customers: 'Returning customers', collections: 'Getting paid on time',
};
const TODO: Record<string, string> = {
  sales_trend: 'See which products and months fell in Reports.',
  margin: 'Test a small price rise on your best sellers in What if.',
  stock: 'Order the urgent products and discount the slow ones.',
  leaks: 'Open Money leaks and fix the biggest one first.',
  customers: 'Send an offer to customers who bought only once.',
  collections: 'Send WhatsApp reminders from the credit book.',
};
const LEAK: Record<string, string> = { below_cost: 'sold below cost', deep_discounts: 'big discounts', returns: 'returns' };

function why(p: Part, t: (k: string, v?: Record<string, string | number>) => string, lang: 'en' | 'ar'): string {
  if (p.score === null) {
    return t({
      too_short: 'Needs at least 5 months of sales.', no_costs: 'Add the cost of your products to see this.',
      no_analysis: 'Shown after the first analysis finishes.', no_sales: 'No sales yet.',
      few_registered: 'Needs sales with customer codes or names.', nothing_owed: 'Nobody owes you money right now.',
    }[p.reason] ?? 'Not enough data.');
  }
  const v = p.value ?? 0;
  switch (p.key) {
    case 'sales_trend': return t(p.compare === 'last_year' ? 'Last 90 days are {v} on the same time last year.' : 'Last 90 days are {v} on the 90 days before.', { v: pct(v, true) });
    case 'margin': return t('You keep {v} of every sale after the cost of the goods (last 12 months).', { v: pct(v) });
    case 'stock': return t('{u} of {n} products are running out; {s} of your stock value is in slow stock.', { u: num(p.urgent ?? 0), n: num(p.products ?? 0), s: pct(p.slow_share_pct ?? 0) });
    case 'leaks': return t('{v} lost in the last 90 days ({p} of sales){top}.', { v: egp(p.lost_egp ?? 0, lang), p: pct(v), top: p.top ? t(', mostly {x}', { x: t(LEAK[p.top] ?? p.top) }) : '' });
    case 'customers': return t('{v} of your {n} registered customers bought more than once this year.', { v: pct(v), n: num(p.customers ?? 0) });
    case 'collections': return t('{v} of what customers owe you is late ({a}, {n} people).', { v: pct(v), a: egp(p.overdue_egp ?? 0, lang), n: num(p.people_overdue ?? 0) });
    default: return '';
  }
}

function Ring({ score, level }: { score: number | null; level: Level }) {
  const r = 52, c = 2 * Math.PI * r, frac = (score ?? 0) / 100;
  return (
    <svg className={`hs-ring lvl-${level}`} width="140" height="140" viewBox="0 0 140 140" role="img" aria-hidden="true">
      <circle cx="70" cy="70" r={r} className="hs-track" />
      <circle cx="70" cy="70" r={r} className={`hs-arc${reducedMotion() ? '' : ' grow'}`} strokeDasharray={`${c * frac} ${c}`} transform="rotate(-90 70 70)" />
    </svg>
  );
}

export function HealthScoreCard() {
  const { t, lang } = useI18n();
  const { data } = useApi<Health>('/api/health-score');
  if (!data) return null;
  const weakest = data.parts.find((p) => p.key === data.weakest);
  const strongest = data.parts.find((p) => p.key === data.strongest);
  return (
    <div data-guide="health"><Card className="hs-card" title={t('Business health score')} right={<span className="muted small">{t('Updated after every upload')}</span>}>
      <div className="hs-body">
        <div className="hs-main">
          <div className="hs-gauge">
            <Ring score={data.score} level={data.level} />
            <div className="hs-num">
              <span className="hs-value num">{data.score === null ? '–' : <Count value={data.score} format={(v) => num(v)} />}</span>
              <span className="hs-of">/ 100</span>
            </div>
          </div>
          <Pill tone={TONE[data.level]}>{t(LEVEL[data.level])}</Pill>
          <div className="hs-summary">
            {strongest && <p><b>{t('Strongest:')}</b> {t(NAME[strongest.key])}</p>}
            {weakest && <p><b>{t('Fix first:')}</b> {t(NAME[weakest.key])}. {t(TODO[weakest.key])}</p>}
          </div>
        </div>
        <ul className="hs-parts">
          {data.parts.map((p) => (
            <li key={p.key} className={p.score === null ? 'off' : ''}>
              <div className="hs-row">
                <Link to={p.link} className="hs-name">{t(NAME[p.key])}</Link>
                <span className={`hs-score num lvl-${p.level}`}>{p.score === null ? t('n/a') : p.score}</span>
              </div>
              <div className="hs-bar" aria-hidden="true"><span className={`lvl-${p.level}`} style={{ width: `${p.score ?? 0}%` }} /></div>
              <p className="muted small">{why(p, t, lang)}</p>
            </li>
          ))}
        </ul>
      </div>
      <p className="muted small hs-foot">{t('Sales trend, margin and stock count 20 points each; money leaks and returning customers 15; getting paid on time 10. Parts without data are left out.')}</p>
    </Card></div>
  );
}
