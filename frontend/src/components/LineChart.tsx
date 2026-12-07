// Weekly units: actual history (solid) and forecast (dashed), with season bands. Pure SVG, scales to its card.
import { useEffect, useMemo, useRef, useState } from 'react';
import { day, monthLabel, num } from '../lib/format';
import { useI18n } from '../lib/i18n';
import type { Point, SeasonEvent } from '../lib/types';

/** Width of an element in CSS pixels, so the chart draws at its real size and its text stays 11px. */
export function useWidth(fallback = 720) {
  const ref = useRef<HTMLDivElement>(null);
  const [w, setW] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof ResizeObserver === 'undefined') return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(280, Math.round(e.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

interface Props { history: Point[]; forecast: Point[]; events?: SeasonEvent[]; height?: number }

export function LineChart({ history, forecast, events = [], height = 250 }: Props) {
  const { t, lang } = useI18n();
  const [box, width] = useWidth();
  const W = width, H = height, L = 48, R = 14, T = 16, B = 28;
  const pts = useMemo(() => [...history, ...forecast], [history, forecast]);
  const geo = useMemo(() => {
    if (pts.length < 2) return null;
    const vals = pts.map((p) => p.units);
    const lo0 = Math.min(...vals), hi0 = Math.max(...vals);
    const step = niceStep((hi0 - lo0) / 4 || 1);
    const lo = Math.max(0, Math.floor(lo0 / step) * step), hi = Math.ceil(hi0 / step) * step;
    const ticks: number[] = [];
    for (let v = lo; v <= hi + 1e-9; v += step) ticks.push(v);
    const time = (iso: string) => Date.parse(iso.slice(0, 10));
    const t0 = time(pts[0].week_end), t1 = time(pts[pts.length - 1].week_end);
    const X = (iso: string) => L + ((time(iso) - t0) / Math.max(1, t1 - t0)) * (W - L - R);
    const Y = (v: number) => T + (H - T - B) * (1 - (v - lo) / Math.max(1, hi - lo));
    return { X, Y, ticks, t0, t1, time };
  }, [pts, W, H]);
  if (!geo) return <div ref={box} className="state">{t('Nothing here right now.')}</div>;
  const { X, Y, ticks, t0, t1, time } = geo;
  const line = (p: Point[]) => p.map((q, i) => `${i ? 'L' : 'M'}${X(q.week_end).toFixed(1)} ${Y(q.units).toFixed(1)}`).join(' ');
  const join = history.length ? [history[history.length - 1], ...forecast] : forecast;
  const today = history.length ? X(history[history.length - 1].week_end) : null;
  const months: { x: number; label: string }[] = [];
  const d = new Date(t0);
  d.setUTCDate(1);
  d.setUTCMonth(d.getUTCMonth() + 1);
  while (d.getTime() <= t1) {
    const iso = d.toISOString().slice(0, 10);
    months.push({ x: X(iso), label: monthLabel(iso, lang) });
    d.setUTCMonth(d.getUTCMonth() + 1);
  }
  const bands = events
    .filter((e) => ['Pre-Ramadan', 'Ramadan', 'Back to school', 'White Friday', 'Pre-Eid al-Adha'].includes(e.event))
    .map((e) => ({ ...e, a: Math.max(time(e.start), t0), b: Math.min(time(e.end), t1) }))
    .filter((e) => e.b > e.a);
  const xt = (ms: number) => L + ((ms - t0) / Math.max(1, t1 - t0)) * (W - L - R);
  const label = `${t('Units sold per week and forecast')}: ${history.length} ${t('Actual')}, ${forecast.length} ${t('Forecast')}`;
  return (
    <div className="chart" ref={box}>
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label} style={{ direction: 'ltr' }}>
        {bands.map((e) => (
          <g key={e.event + e.start}>
            <rect x={xt(e.a)} y={T} width={xt(e.b) - xt(e.a)} height={H - T - B} fill="var(--status-warning-soft)" />
            {xt(e.b) - xt(e.a) > e.event.length * 6.5 && <text x={(xt(e.a) + xt(e.b)) / 2} y={T + 12} textAnchor="middle" fontSize="11" fill="var(--status-warning-text)">{e.event}</text>}
          </g>
        ))}
        {ticks.map((v) => (
          <g key={v}>
            <line x1={L} x2={W - R} y1={Y(v)} y2={Y(v)} stroke="var(--border-default)" />
            <text x={L - 6} y={Y(v) + 4} textAnchor="end" fontSize="11" fill="var(--text-muted)">{v >= 1000 ? `${num(v / 1000, v % 1000 ? 1 : 0)}K` : num(v)}</text>
          </g>
        ))}
        {today !== null && (
          <g>
            <line x1={today} x2={today} y1={T} y2={H - B} stroke="var(--text-muted)" strokeDasharray="3 3" />
            <text x={today + 5} y={H - B - 6} fontSize="11" fill="var(--text-muted)">{t('Today')}</text>
          </g>
        )}
        {history.length > 1 && <path className="draw-line" pathLength={1} d={line(history)} fill="none" stroke="var(--text-secondary)" strokeWidth="2" strokeLinejoin="round" />}
        {join.length > 1 && <path className="fade-late" d={line(join)} fill="none" stroke="var(--accent-default)" strokeWidth="2.5" strokeDasharray="6 4" strokeLinejoin="round" />}
        {months.map((m) => <text key={m.x} x={m.x} y={H - 8} fontSize="11" fill="var(--text-muted)">{m.label}</text>)}
        {forecast.length > 0 && (
          <title>{`${t('Forecast')}: ${day(forecast[0].week_end, lang)} – ${day(forecast[forecast.length - 1].week_end, lang)}`}</title>
        )}
      </svg>
      <div className="legend">
        <span><svg width="22" height="4" aria-hidden="true"><line x1="0" y1="2" x2="22" y2="2" stroke="var(--text-secondary)" strokeWidth="2" /></svg>{t('Actual')}</span>
        <span><svg width="22" height="4" aria-hidden="true"><line x1="0" y1="2" x2="22" y2="2" stroke="var(--accent-default)" strokeWidth="2.5" strokeDasharray="6 4" /></svg>{t('Forecast')}</span>
      </div>
    </div>
  );
}

function niceStep(raw: number): number {
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  const f = raw / p;
  return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p;
}
