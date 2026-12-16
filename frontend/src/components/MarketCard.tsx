// Overview: the economic indicators that change what a shop pays and sells. The dollar, gold and EGX 30 update
// live on the server; fuel, inflation and interest rates change when they are announced (Admin enters them).
import { useEffect } from 'react';
import { Card, Pill } from './ui';
import { day, num, pct } from '../lib/format';
import { useI18n } from '../lib/i18n';
import type { MarketData, MarketIndicator } from '../lib/types';
import { useApi } from '../lib/useApi';

const SHOWN = ['usd_egp', 'gold_21k', 'egx30', 'fuel_92', 'diesel', 'inflation', 'cbe_deposit'];
// A rise is bad news for a shop's costs (red), good for the stock market (green); gold is shown without a colour.
const UP_IS = (k: string): 'bad' | 'good' | 'neutral' => (k === 'egx30' ? 'good' : k.startsWith('gold') ? 'neutral' : 'bad');
const REFRESH_MS = 5 * 60 * 1000;

export function changeClass(m: MarketIndicator): string {
  if (!m.change_pct) return 'muted';
  const up = m.change_pct > 0, kind = UP_IS(m.key);
  if (kind === 'neutral') return 'muted';
  return (up ? kind === 'bad' : kind === 'good') ? 'crit' : 'good';
}

export function MarketValue({ m }: { m: MarketIndicator }) {
  const { t } = useI18n();
  if (m.value === null) return <span className="muted small">{t('Waiting for the first update')}</span>;
  return <>{num(m.value, m.decimals)}{m.unit === '%' ? '%' : ''} {m.unit !== '%' && <span className="muted small">{t(m.unit)}</span>}</>;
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
      right={<span className="muted small">{data.live ? t('Dollar, gold and EGX 30 update live') : t('Announced values')}</span>}>
      <div className="market-grid">
        {rows.map((m) => (
          <div className="market-tile" key={m.key} title={m.note}>
            <span className="label">{t(m.label)}</span>
            <span className="value num"><MarketValue m={m} /></span>
            <span className="note">
              {m.change_pct !== null && (
                <span className={changeClass(m)}>{m.change_pct > 0 ? '▲' : m.change_pct < 0 ? '▼' : '•'} {pct(m.change_pct, true)} </span>
              )}
              {m.as_of && <span className="muted">{day(m.as_of, lang, { year: true })}</span>}
              {m.stale && <> <Pill tone="warning">{t('Not updated lately')}</Pill></>}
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
