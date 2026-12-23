// Sizes and colours: how many of each size to buy, which sizes are missing, and (for clothes) when to start the sale.
import { useEffect, useState } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { Alert, Button, Card, KpiCard, PageHeader, Pill } from '../components/ui';
import { day, egp, num, pct, productName } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { Link } from '../lib/router';
import { useApi } from '../lib/useApi';

interface SizeRow { size: string; sold: number; hand: number; coming: number; order: number }
interface Colour { colour: string; sizes: SizeRow[]; order: number; missing_sizes: string[] }
interface Sale { advice: 'full_price' | 'later' | 'now' | 'clear' | 'sold_out'; start_in_weeks: number | null; discount_pct: number; below_cost?: boolean }
interface Style { style: string; category: string; sold: number; stock: number; weekly: number; sell_through_pct: number; weeks_to_sell: number | null; order: number; colours: Colour[]; sale: Sale | null }
interface Curve { category: string; units: number; sizes: { size: string; pct: number; of_100: number }[] }
interface Data {
  styles: Style[]; curve: Curve[]; total: number; page: number; page_size: number; season_end?: string; weeks_left?: number; seasonal?: boolean;
  summary: { styles: number; units_to_order: number; broken: number; to_mark_down: number; cash_in_markdown_egp: number } | null;
}

function SaleNote({ sale }: { sale: Sale }) {
  const { t } = useI18n();
  const off = pct(sale.discount_pct, false, 0);
  const [tone, text] = ({
    full_price: ['good', t('Keep the full price')], sold_out: ['neutral', t('Sold out')],
    later: ['info', t('Start a {p} sale in {n} weeks', { p: off, n: sale.start_in_weeks ?? 0 })],
    now: ['warning', t('Start a {p} sale now', { p: off })], clear: ['critical', t('Clear it now, up to {p} off', { p: off })],
  } as const)[sale.advice];
  return <><Pill tone={tone}>{text}</Pill>{sale.below_cost && <span className="small crit"> {t('This price is below cost.')}</span>}</>;
}

export function SizesPage() {
  const { t, lang } = useI18n();
  const [q, setQ] = useState('');
  const [term, setTerm] = useState('');
  const [page, setPage] = useState(1);
  const [end, setEnd] = useState('');
  useEffect(() => { const id = setTimeout(() => { setTerm(q.trim()); setPage(1); }, 300); return () => clearTimeout(id); }, [q]);
  const { data, error, loading, reload } = useApi<Data>(`/api/sizes?q=${encodeURIComponent(term)}&page=${page}${end ? `&season_end=${end}` : ''}`);
  const head = <PageHeader title={t('Sizes and colours')} subtitle={t('How many of each size to buy, and which sizes are missing.')} />;
  if (loading && !data) return <>{head}<LoadingState /></>;
  if (error && error.status !== 422) return <>{head}<ErrorState status={error.status} message={error.message} onRetry={reload} /></>;
  if (!data) return head;
  const s = data.summary;
  if (!s) return (
    <>{head}
      <Card title={t('No sizes found yet')}>
        <p>{t('Connect your online store, or put the size in the product name, like "Linen shirt - Black / L". A product needs at least two sizes.')}</p>
        <Link to="/connect" className="btn btn-primary btn-fit">{t('Connect a store')}</Link>
      </Card>
    </>);
  const pages = Math.max(1, Math.ceil(data.total / data.page_size));
  return (
    <>
      <PageHeader title={t('Sizes and colours')} subtitle={t('How many of each size to buy, and which sizes are missing.')}
        actions={data.seasonal && <label className="small">{t('Season ends')}{' '}
          <input className="input" type="date" style={{ width: 170 }} value={end || data.season_end} onChange={(e) => setEnd(e.target.value)} /></label>} />
      {error && <Alert tone="warning">{t(error.message)}</Alert>}
      <div className="grid grid-4">
        <KpiCard label={t('Products with sizes')} value={num(s.styles)} />
        <KpiCard label={t('Pieces to order')} value={num(s.units_to_order)} note={t('From your purchase plan')} />
        <KpiCard label={t('Missing a size')} value={num(s.broken)} note={t('In stock, but a size that sells has run out')} />
        {data.seasonal && <KpiCard label={t('Need a sale now')} value={num(s.to_mark_down)} note={t('{egp} of stock at cost', { egp: egp(s.cash_in_markdown_egp, lang) })} />}
      </div>
      {data.curve.length > 0 && (
        <Card title={t('Your size mix')}>
          <p className="muted">{t('For every 100 pieces you buy, this is how your customers choose sizes.')}</p>
          <div className="table-wrap"><table><tbody>
            {data.curve.slice(0, 6).map((c, i) => (
              <tr key={i}><td className="strong">{t(c.category)}<div className="muted small">{t('{n} pieces sold', { n: num(c.units) })}</div></td>
                <td><div className="size-mix">{c.sizes.map((z) => <span key={z.size}><b>{t(z.size)}</b><span className="num">{num(z.of_100)}</span></span>)}</div></td></tr>
            ))}
          </tbody></table></div>
        </Card>
      )}
      <Card title={t('Products')} right={<input className="input" type="search" style={{ maxWidth: 240 }} placeholder={t('Search products')} aria-label={t('Search products')} value={q} onChange={(e) => setQ(e.target.value)} />}>
        {data.styles.length === 0 && <p className="muted">{t('No products match.')}</p>}
        {data.styles.map((g) => (
          <div className="size-style" key={g.style}>
            <div className="size-head">
              <div><span className="strong">{productName(g.style)}</span>
                <div className="muted small">{t('{s} sold · {k} in stock · {w} a week', { s: num(g.sold), k: num(g.stock), w: num(g.weekly, 1) })}</div></div>
              {g.sale && <span><SaleNote sale={g.sale} /></span>}
            </div>
            <div className="table-wrap"><table>
              <thead><tr><th>{t('Colour')}</th>{g.colours[0].sizes.length > 0 && <th>{t('Size: in stock → order')}</th>}<th className="num">{t('Order')}</th></tr></thead>
              <tbody>{g.colours.map((c) => (
                <tr key={c.colour}>
                  <td>{c.colour || '–'}{c.missing_sizes.length > 0 && <div className="small crit">{t('Out of {s}', { s: c.missing_sizes.map((x) => t(x)).join('، ') })}</div>}</td>
                  <td><div className="size-cells">{c.sizes.map((z) => (
                    <span key={z.size} className={z.order ? 'need' : ''}><b>{z.size ? t(z.size) : '–'}</b><span className="num" dir="ltr">{num(z.hand)} → {z.order ? `+${num(z.order)}` : '0'}</span></span>))}</div></td>
                  <td className="num strong">{num(c.order)}</td>
                </tr>))}</tbody>
            </table></div>
          </div>
        ))}
        <div className="pager">
          <span className="muted small">{t('Page {p} of {n}', { p: page, n: pages })}</span>
          <Button size="small" disabled={page <= 1} onClick={() => setPage(page - 1)}>{t('Previous')}</Button>
          <Button size="small" disabled={page >= pages} onClick={() => setPage(page + 1)}>{t('Next')}</Button>
        </div>
      </Card>
      <p className="muted small">{t('The number of pieces is the one in your purchase plan. Here it is shared over the sizes, using the product’s own sales and the usual size mix of its category. A size that was out of stock sold less than it could have, so check it yourself.')}
        {data.seasonal && data.season_end && ` ${t('Sale advice aims to sell everything by {d}. It is an estimate.', { d: day(data.season_end, lang, { year: true }) })}`}</p>
    </>
  );
}
