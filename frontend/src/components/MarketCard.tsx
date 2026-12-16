// Overview: the economic indicators that change what a shop pays and sells. The dollar, gold and EGX 30 update
// live on the server (every 15 minutes); fuel, inflation and interest rates are checked against the official
// announcements every day, and an admin can correct them.
import { useEffect } from 'react';
import { Card, Pill } from './ui';
import { day, num, pct } from '../lib/format';
import { useI18n } from '../lib/i18n';
import type { MarketData, MarketIndicator } from '../lib/types';
import { useApi } from '../lib/useApi';

const SHOWN = ['usd_egp', 'gold_21k', 'egx30', 'fuel_92', 'diesel', 'inflation', 'cbe_deposit'];
// A rise is bad news for a shop's costs (red), good for the stock market (green); gold is shown without a colour.
const UP_IS = (k: string): 'bad' | 'good' | 'neutral' => (k === 'egx30' ? 'good' : k.startsWith('gold') ? 'neutral' : 'bad');
const REFRESH_MS = 60 * 1000;

const SHORT_UNIT: Record<string, string> = { 'EGP per gram': 'EGP/g', 'EGP per litre': 'EGP/L' };
const change = (m: MarketIndicator) => m.change_pts ?? m.change_pct;

export function changeClass(m: MarketIndicator): string {
  const c = change(m);
  if (!c) return 'muted';
  const up = c > 0, kind = UP_IS(m.key);
  if (kind === 'neutral') return 'muted';
  return (up ? kind === 'bad' : kind === 'good') ? 'crit' : 'good';
}

export function MarketValue({ m, short }: { m: MarketIndicator; short?: boolean }) {
  const { t } = useI18n();
  if (m.value === null) return <span className="waiting muted small">{t('Waiting for the first update')}</span>;
  const unit = short ? SHORT_UNIT[m.unit] ?? m.unit : m.unit;
  return <>{num(m.value, m.decimals)}{m.unit === '%' ? '%' : ''} {m.unit !== '%' && <span className="unit muted small">{t(unit)}</span>}</>;
}

/** ▲ +10.1% · ▲ +1.6 points (for values that are already percentages) */
export function MarketChange({ m }: { m: MarketIndicator }) {
  const { t } = useI18n();
  const c = change(m);
  if (c === null) return null;
  const text = m.change_pts !== null ? `${c > 0 ? '+' : c < 0 ? '−' : ''}${num(Math.abs(c), 1)} ${t('pts')}` : pct(c, true);
  return <span className={changeClass(m)}>{c > 0 ? '▲' : c < 0 ? '▼' : '•'} {text}</span>;
}

export function MarketCard() {
  const { t, lang } = useI18n();
  const { data, reload } = useApi<MarketData>('/api/market');
  useEffect(() => {
    const id = window.setInterval(reload, REFRESH_MS);
    return () => window.clearInterval(id);
  }, [reload]);
  if (!data) return null;
  const rows = SHOWN.map((k) => data.indicators.find((i) => i.key === k)).filter((x): x is MarketIndicator => !!x);
  return (
    <Card title={t('Market today')}
      right={<span className="muted small">{data.live ? (data.auto_check ? t('Updates automatically') : t('Dollar, gold and EGX 30 update live')) : t('Announced values')}</span>}>
      <div className="market-grid">
        {rows.map((m) => (
          <div className="market-tile" key={m.key} title={m.note}>
            <span className="label">{t(m.label)}</span>
            <span className="value num"><MarketValue m={m} short /></span>
            <span className="note">
              <MarketChange m={m} />
              {m.as_of && <span className="date">{day(m.as_of, lang, { year: true })}</span>}
              {m.stale && <> <Pill tone="warning">{t('Not updated lately')}</Pill></>}
              {m.source === 'auto' && /^https?:\/\//.test(m.note) && (
                <a className="date" href={m.note} target="_blank" rel="noreferrer">{t('source')}</a>
              )}
            </span>
          </div>
        ))}
      </div>
      <p className="muted small" style={{ marginTop: 8 }}>
        {t('Rising costs (dollar, fuel, inflation, interest) are red. Gold is the world price in pounds; shop prices add workmanship.')}{' '}
        <a href={data.attribution.url} target="_blank" rel="noreferrer">{t(data.attribution.label)}</a>
      </p>
    </Card>
  );
}
