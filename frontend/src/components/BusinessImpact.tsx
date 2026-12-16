// Overview: what the latest market changes mean for this shop, from its business type (backend services/business_impact.py).
import { useEffect } from 'react';
import { Card } from './ui';
import { BUSINESS_GROUPS } from '../lib/businessTypes';
import { useI18n } from '../lib/i18n';
import type { MarketImpact } from '../lib/types';
import { useApi } from '../lib/useApi';

const DOT: Record<string, string> = { bad: 'critical', warning: 'warning', good: 'good', info: 'info' };

function typeName(type: string, lang: string): string {
  for (const g of BUSINESS_GROUPS) {
    const hit = g.items.find((x) => x.en === type);
    if (hit) return lang === 'ar' ? hit.ar : hit.en;
  }
  return type;
}

export function BusinessImpact() {
  const { t, lang } = useI18n();
  const { data, reload } = useApi<MarketImpact>('/api/market/impact');
  useEffect(() => {
    const id = window.setInterval(reload, 5 * 60 * 1000);
    return () => window.clearInterval(id);
  }, [reload]);
  if (!data) return null;
  const p = data.profile;
  return (
    <Card title={t('What this means for your shop')}
      right={<span className="muted small">{typeName(p.business_type, lang)}</span>}>
      {data.items.length === 0
        ? <p className="muted">{t('No market change this month is big enough to affect your shop.')}</p>
        : (
          <ul className="impact-list">
            {data.items.map((i) => (
              <li key={i.kind}>
                <span className={`dot tone-${DOT[i.tone] ?? 'info'}`} aria-hidden />
                <span>{lang === 'ar' ? i.ar : i.en}</span>
              </li>
            ))}
          </ul>
        )}
      <p className="muted small" style={{ marginTop: 8 }}>
        {p.gold
          ? t('About {g}% of your prices follow gold.', { g: Math.round(p.gold * 100) })
          : t('About {d}% of your restock cost follows the dollar and {f}% follows fuel.', { d: Math.round(p.usd * 100), f: Math.round(p.fuel * 100) })}{' '}
        {p.capped && t('Your selling prices are set by the state.')}{' '}
        {t('Estimates for your type of business; they get more exact as your own data grows.')}
      </p>
    </Card>
  );
}
