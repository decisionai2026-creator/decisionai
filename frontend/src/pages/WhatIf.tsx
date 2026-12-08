// "What if" simulator: try a price change or a change in demand before doing it, and see sales, profit and the
// stock you would need. The server sends every product's plan; the arithmetic runs here, so it answers instantly.
import { useMemo, useState } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { Count } from '../components/motion';
import { Alert, Button, Card, KpiCard, PageHeader, Tabs } from '../components/ui';
import { egp, num, pct } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { useApi } from '../lib/useApi';

interface WhatIfData {
  run_id: number; cols: string[]; products: (string | number)[][];
  categories: { name: string; elasticity: number; source: 'your sales' | 'typical'; observations: number }[];
}
interface Row { id: string; name: string; cat: string; fc4: number; fc13: number; price: number; cost: number; stock: number; onOrder: number; caseSize: number }
interface Line { row: Row; baseUnits: number; units: number; baseProfit: number; profit: number; sales: number; baseSales: number; short: number; orderUnits: number; orderCost: number }

const PRESETS = [
  { key: 'off15', label: '15% off', price: -15, demand: 0 },
  { key: 'ramadan', label: 'Ramadan: 30% more demand', price: 0, demand: 30 },
  { key: 'raise10', label: 'Raise prices 10%', price: 10, demand: 0 },
  { key: 'slow', label: 'Slow month: 20% less demand', price: 0, demand: -20 },
] as const;

function simulate(rows: Row[], elasticity: Record<string, number>, priceChange: number, demandChange: number, weeks: 4 | 13): Line[] {
  const pc = priceChange / 100, dc = demandChange / 100;
  return rows.map((row) => {
    const baseUnits = weeks === 4 ? row.fc4 : row.fc13;
    const e = elasticity[row.cat] ?? -1.2;
    const units = baseUnits * Math.pow(1 + pc, e) * (1 + dc);
    const newPrice = row.price * (1 + pc);
    const available = row.stock + row.onOrder;
    const short = Math.max(0, units - available);
    const baseShort = Math.max(0, baseUnits - available);
    const extra = Math.max(0, short - baseShort);              // what this scenario needs on top of the normal plan
    const orderUnits = extra > 0 ? Math.ceil(extra / Math.max(1, row.caseSize)) * Math.max(1, row.caseSize) : 0;
    return {
      row, baseUnits, units, short,
      baseSales: baseUnits * row.price, sales: units * newPrice,
      baseProfit: baseUnits * (row.price - row.cost), profit: units * (newPrice - row.cost),
      orderUnits, orderCost: orderUnits * row.cost,
    };
  });
}

const sum = (ls: Line[], f: (l: Line) => number) => ls.reduce((a, l) => a + f(l), 0);
const change = (a: number, b: number) => (b ? ((a - b) / Math.abs(b)) * 100 : null);

export function WhatIfPage() {
  const { t, lang } = useI18n();
  const { data, error, loading, reload } = useApi<WhatIfData>('/api/whatif/data');
  const [priceChange, setPrice] = useState(-15);
  const [demandChange, setDemand] = useState(0);
  const [weeks, setWeeks] = useState<4 | 13>(4);
  const [scope, setScope] = useState('all');           // all | cat:<name> | prod:<id>
  const [query, setQuery] = useState('');

  const rows = useMemo<Row[]>(() => {
    if (!data) return [];
    const i = Object.fromEntries(data.cols.map((c, k) => [c, k]));
    return data.products.map((p) => ({
      id: String(p[i.product_id]), name: String(p[i.description]), cat: String(p[i.category]),
      fc4: Number(p[i.fc_4w]), fc13: Number(p[i.fc_13w]), price: Number(p[i.price_egp]), cost: Number(p[i.cost_egp]),
      stock: Number(p[i.stock]), onOrder: Number(p[i.on_order]), caseSize: Number(p[i.case_size]) || 1,
    }));
  }, [data]);
  const elasticity = useMemo(() => Object.fromEntries((data?.categories ?? []).map((c) => [c.name, c.elasticity])), [data]);
  const inScope = useMemo(() => rows.filter((r) => scope === 'all' || (scope.startsWith('cat:') ? r.cat === scope.slice(4) : r.id === scope.slice(5))), [rows, scope]);
  const lines = useMemo(() => simulate(inScope, elasticity, priceChange, demandChange, weeks), [inScope, elasticity, priceChange, demandChange, weeks]);

  if (loading && !data) return <><PageHeader title={t('What if')} /><LoadingState /></>;
  if (error) return <><PageHeader title={t('What if')} /><ErrorState status={error.status} message={error.message} onRetry={reload} /></>;
  if (!data) return null;

  const T = {
    baseSales: sum(lines, (l) => l.baseSales), sales: sum(lines, (l) => l.sales),
    baseProfit: sum(lines, (l) => l.baseProfit), profit: sum(lines, (l) => l.profit),
    baseUnits: sum(lines, (l) => l.baseUnits), units: sum(lines, (l) => l.units),
    orderUnits: sum(lines, (l) => l.orderUnits), orderCost: sum(lines, (l) => l.orderCost),
    runOut: lines.filter((l) => l.orderUnits > 0).length,
  };
  const margin = T.baseSales ? T.baseProfit / T.baseSales : 0;   // share of each sale that is profit today
  const cats = data.categories;
  const scopeCats = scope.startsWith('cat:') ? cats.filter((c) => c.name === scope.slice(4))
    : scope.startsWith('prod:') ? cats.filter((c) => c.name === inScope[0]?.cat) : cats;
  const avgE = scopeCats.length ? scopeCats.reduce((a, c) => a + c.elasticity, 0) / scopeCats.length : -1.2;
  const learned = scopeCats.some((c) => c.source === 'your sales');
  const reaction = Math.abs(avgE) * 10;
  const profitDelta = T.profit - T.baseProfit;
  const needed = priceChange < 0 && margin + priceChange / 100 > 0 ? (margin / (margin + priceChange / 100) - 1) * 100 : null;
  const expectedUplift = (Math.pow(1 + priceChange / 100, avgE) - 1) * 100;
  const top = [...lines].sort((a, b) => Math.abs(b.profit - b.baseProfit) - Math.abs(a.profit - a.baseProfit)).slice(0, 10);
  const matches = query.trim().length >= 2
    ? rows.filter((r) => (r.name + ' ' + r.id).toLowerCase().includes(query.trim().toLowerCase())).slice(0, 8) : [];
  const priceLabel = priceChange === 0 ? t('No change') : priceChange < 0 ? t('{n}% off', { n: -priceChange }) : t('{n}% higher', { n: priceChange });
  const demandLabel = demandChange === 0 ? t('No change') : demandChange > 0 ? t('{n}% more', { n: demandChange }) : t('{n}% less', { n: -demandChange });
  const scopeName = scope === 'all' ? t('All products') : scope.startsWith('cat:') ? scope.slice(4) : inScope[0]?.name ?? '';

  return (
    <>
      <PageHeader title={t('What if')} subtitle={t('Try a decision before you make it: see what happens to sales, profit and stock.')}
        actions={<Tabs label={t('Period')} value={String(weeks)} onChange={(v) => setWeeks(Number(v) as 4 | 13)}
          options={[{ value: '4', label: t('Next 4 weeks') }, { value: '13', label: t('Next 13 weeks') }]} />} />

      <Card title={t('Your scenario')}>
        <div className="wi-presets">
          {PRESETS.map((p) => (
            <button key={p.key} type="button" className={`chip${priceChange === p.price && demandChange === p.demand ? ' on' : ''}`}
              onClick={() => { setPrice(p.price); setDemand(p.demand); }}>{t(p.label)}</button>
          ))}
          <button type="button" className="chip" onClick={() => { setPrice(0); setDemand(0); }}>↺ {t('Reset')}</button>
        </div>
        <div className="wi-controls">
          <label className="wi-slider">
            <span className="wi-label">{t('Price change')} <b className={priceChange < 0 ? 'neg' : priceChange > 0 ? 'pos' : ''}>{priceLabel}</b></span>
            <input type="range" min={-50} max={30} step={1} value={priceChange} onChange={(e) => setPrice(Number(e.target.value))} aria-label={t('Price change')} />
            <span className="wi-scale"><span>-50%</span><span>0</span><span>+30%</span></span>
          </label>
          <label className="wi-slider">
            <span className="wi-label">{t('Change in demand (season or event)')} <b className={demandChange > 0 ? 'pos' : demandChange < 0 ? 'neg' : ''}>{demandLabel}</b></span>
            <input type="range" min={-50} max={100} step={5} value={demandChange} onChange={(e) => setDemand(Number(e.target.value))} aria-label={t('Change in demand (season or event)')} />
            <span className="wi-scale"><span>-50%</span><span>0</span><span>+100%</span></span>
          </label>
          <div className="wi-scope">
            <span className="wi-label">{t('Which products')}</span>
            <select className="input" value={scope.startsWith('prod:') ? '' : scope} onChange={(e) => { setScope(e.target.value || 'all'); setQuery(''); }} aria-label={t('Which products')}>
              <option value="all">{t('All products')}</option>
              {cats.map((c) => <option key={c.name} value={`cat:${c.name}`}>{c.name}</option>)}
              {scope.startsWith('prod:') && <option value="">{inScope[0]?.name}</option>}
            </select>
            <input className="input" placeholder={t('Or search one product')} value={query} onChange={(e) => setQuery(e.target.value)} aria-label={t('Or search one product')} />
            {matches.length > 0 && (
              <ul className="wi-matches">
                {matches.map((r) => (
                  <li key={r.id}><button type="button" onClick={() => { setScope(`prod:${r.id}`); setQuery(''); }}>
                    <span className="strong">{r.name}</span> <span className="muted small">{r.id} · {r.cat}</span></button></li>
                ))}
              </ul>
            )}
          </div>
        </div>
      </Card>

      {inScope.length === 0 ? <Alert tone="info">{t('No products match.')}</Alert> : (
        <>
          <div className="grid grid-4">
            <KpiCard label={t('Sales')} value={<Count value={T.sales} format={(v) => egp(v, lang)} duration={450} />}
              note={`${pct(change(T.sales, T.baseSales), true)} ${t('vs the plan')}`} />
            <KpiCard label={t('Gross profit')} value={<Count value={T.profit} format={(v) => egp(v, lang)} duration={450} />}
              note={`${pct(change(T.profit, T.baseProfit), true)} ${t('vs the plan')}`} />
            <KpiCard label={t('Units sold')} value={<Count value={T.units} format={(v) => num(v)} duration={450} />}
              note={`${pct(change(T.units, T.baseUnits), true)} ${t('vs the plan')}`} />
            <KpiCard label={t('Extra stock to buy')} value={<Count value={T.orderCost} format={(v) => egp(v, lang)} duration={450} />}
              note={T.runOut ? t('{n} products would run out without it', { n: num(T.runOut) }) : t('Your stock covers it')} />
          </div>

          <div className="split-even">
            <Card title={<span className="gold-title">{t('What it means')}</span>}>
              <ul className="features wi-verdict">
                <li className={profitDelta >= 0 ? 'good' : 'bad'}>
                  {profitDelta >= 0
                    ? t('Profit goes up by {egp} for {scope} over the next {w} weeks.', { egp: egp(profitDelta, lang), scope: scopeName, w: weeks })
                    : t('Profit goes down by {egp} for {scope} over the next {w} weeks.', { egp: egp(-profitDelta, lang), scope: scopeName, w: weeks })}
                </li>
                {needed !== null && (
                  <li>{t('To keep the same profit, a {d}% discount needs {n} more sales; your customers usually buy about {u} more.', {
                    d: -priceChange, n: pct(needed), u: pct(expectedUplift) })} {expectedUplift >= needed ? t('So the discount pays for itself.') : t('So the discount costs you profit, but it can clear stock.')}</li>
                )}
                {priceChange < 0 && needed === null && <li>{t('At this discount the price is below the cost: every extra sale loses money.')}</li>}
                {priceChange > 0 && <li>{t('Customers buy about {u} fewer units at the higher price, but each sale earns more.', { u: pct(-expectedUplift) })}</li>}
                {T.orderUnits > 0
                  ? <li>{t('You would need {n} more units ({egp}) from suppliers, or {p} products would run out.', { n: num(T.orderUnits), egp: egp(T.orderCost, lang), p: num(T.runOut) })}</li>
                  : <li>{t('Your current stock and open orders cover this scenario.')}</li>}
                <li className="muted">{t('In these products, a 10% lower price usually brings about {r}% more units ({how}).', {
                  r: reaction.toFixed(0), how: learned ? t('learned from your sales') : t('a typical retail value') })}</li>
              </ul>
            </Card>
            <Card title={t('Plan vs your scenario')}>
              {([['Sales', T.baseSales, T.sales], ['Gross profit', T.baseProfit, T.profit]] as const).map(([name, a, b]) => {
                const max = Math.max(a, b, 1);
                return (
                  <div className="wi-compare" key={name}>
                    <span className="strong">{t(name)}</span>
                    <div className="wi-bar"><i style={{ width: `${(a / max) * 100}%` }} /><span>{t('Plan')} · {egp(a, lang)}</span></div>
                    <div className="wi-bar scenario"><i style={{ width: `${(Math.max(b, 0) / max) * 100}%` }} /><span>{t('Scenario')} · {egp(b, lang)}</span></div>
                  </div>
                );
              })}
            </Card>
          </div>

          <Card title={t('Products that change the most')}>
            <div className="table-wrap">
              <table>
                <thead><tr><th>{t('Product')}</th><th className="num">{t('Units: plan → scenario')}</th><th className="num">{t('Profit change')}</th><th className="num">{t('Extra to order')}</th></tr></thead>
                <tbody>
                  {top.map((l) => (
                    <tr key={l.row.id}>
                      <td><span className="strong">{l.row.name}</span> <span className="muted small">{l.row.cat}</span></td>
                      <td className="num">{num(l.baseUnits)} → {num(l.units)}</td>
                      <td className={`num ${l.profit - l.baseProfit >= 0 ? 'pos' : 'neg'}`}>{egp(l.profit - l.baseProfit, lang, false)}</td>
                      <td className="num">{l.orderUnits ? num(l.orderUnits) : '–'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="muted small">{t('The plan is the latest forecast. Results are estimates: try a small test first, then check the result in Reports.')}</p>
          </Card>
          <div><Button onClick={() => { setPrice(0); setDemand(0); setScope('all'); }}>{t('Start again')}</Button></div>
        </>
      )}
    </>
  );
}
