// Figma: Upload data (5:225)
import { useEffect, useRef, useState, type DragEvent } from 'react';
import { Alert, Button, Card, KpiCard, PageHeader, Pill, Toast } from '../components/ui';
import { api, ApiError } from '../lib/api';
import { day, egp, num } from '../lib/format';
import { useI18n } from '../lib/i18n';
import type { MappingRequest, SavedMapping, UploadRecord } from '../lib/types';
import { useApi } from '../lib/useApi';

const STATUS_TONE: Record<string, 'good' | 'info' | 'critical' | 'warning' | 'neutral'> = {
  analysed: 'good', saved: 'good', processing: 'info', failed: 'critical', needs_mapping: 'warning' };
const ACCEPT = '.csv,.xlsx,.xls,.xlsm,.ods,.txt,.tsv';

/** "Match your columns": shown when Decisionai is not sure which column is which. The answer is saved
 *  for this store, so the next file with the same columns is read automatically. */
function MatchColumns({ req, file, busy, onSubmit, onPickFile, onCancel }: {
  req: MappingRequest; file: File | null; busy: boolean;
  onSubmit: (mapping: Record<string, string>) => void; onPickFile: (f: File) => void; onCancel: () => void;
}) {
  const { t, lang } = useI18n();
  const pick = useRef<HTMLInputElement>(null);
  const [map, setMap] = useState<Record<string, string>>(req.guesses ?? {});
  useEffect(() => setMap(req.guesses ?? {}), [req]);
  const has = (r: string) => Boolean(map[r]);
  const ok = has('date') && (has('product_id') || has('product_name')) && (has('unit_price') || has('line_total'));
  const roles = [...req.roles].sort((a, b) => Number(b.required) - Number(a.required));
  const label = (r: MappingRequest['roles'][number]) => (lang === 'ar' ? r.ar : r.en);
  return (
    <Card title={t('Match your columns')} right={<Pill tone="warning">{t('needs_mapping')}</Pill>}>
      <p className="muted small">{t('We read the file but are not sure about some columns. Choose which column holds each item. We will remember this layout for your next files.')}</p>
      {req.read_as && <p className="muted small">{t('Read as: {x}', { x: req.read_as })} · {t('{n} rows', { n: num(req.rows_read ?? 0) })}</p>}
      <div className="grid grid-3" style={{ marginBlock: 12 }}>
        {roles.map((r) => (
          <div className="field" key={r.role}>
            <label htmlFor={`m-${r.role}`}>
              {label(r)}{r.required ? ' *' : ''}
              {req.missing.includes(r.role) && <span className="muted small"> · {t('please check')}</span>}
            </label>
            <select id={`m-${r.role}`} className="input" value={map[r.role] ?? ''}
              onChange={(e) => setMap((m) => ({ ...m, [r.role]: e.target.value }))}>
              <option value="">{t('— not in my file —')}</option>
              {req.columns.map((c) => <option key={c} value={c}>{c}</option>)}
            </select>
          </div>
        ))}
      </div>
      <p className="muted small">{t('* Needed: date, product (code or name), and unit price or line total. Quantity is 1 if missing.')}</p>
      <div className="table-wrap">
        <table>
          <thead><tr>{req.columns.map((c) => {
            const role = Object.entries(map).find(([, col]) => col === c)?.[0];
            const r = req.roles.find((x) => x.role === role);
            return <th key={c}>{c}{r && <div className="muted small">→ {label(r)}</div>}</th>;
          })}</tr></thead>
          <tbody>{req.sample.map((row, i) => <tr key={i}>{row.map((v, j) => <td key={j}>{v}</td>)}</tr>)}</tbody>
        </table>
      </div>
      <div className="setting-row">
        {file
          ? <span className="muted small">{file.name}</span>
          : <span className="muted small">{t('Choose the same file again to continue.')}</span>}
        <span style={{ display: 'flex', gap: 8 }}>
          <Button size="small" onClick={onCancel}>{t('Cancel')}</Button>
          {!file && <Button size="small" onClick={() => pick.current?.click()}>{t('Choose file')}</Button>}
          <Button size="small" variant="primary" disabled={!ok || !file || busy}
            onClick={() => onSubmit(Object.fromEntries(Object.entries(map).filter(([, v]) => v)))}>
            {busy ? t('Uploading and cleaning…') : t('Read the file with these columns')}
          </Button>
        </span>
        <input ref={pick} type="file" accept={ACCEPT} hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) onPickFile(f); e.target.value = ''; }} />
      </div>
    </Card>
  );
}

export function UploadPage() {
  const { t, lang } = useI18n();
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [last, setLast] = useState<UploadRecord | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const list = useApi<{ uploads: UploadRecord[]; analysis_status: string }>('/api/uploads');
  const layouts = useApi<{ mappings: SavedMapping[] }>('/api/uploads/mappings');
  const running = list.data?.analysis_status === 'running' || list.data?.uploads.some((u) => u.status === 'processing');

  // While the models run in the background, check every 4 seconds.
  useEffect(() => {
    if (!running) return;
    const id = setInterval(list.reload, 4000);
    return () => clearInterval(id);
  }, [running, list.reload]);
  useEffect(() => {
    if (last && list.data) {
      const fresh = list.data.uploads.find((u) => u.id === last.id);
      if (fresh && fresh.status !== last.status) setLast(fresh);
    }
  }, [list.data, last]);

  async function send(f: File, fields: Record<string, string> = {}) {
    setBusy(true);
    setError('');
    setFile(f);
    try {
      const rec = await api.upload<UploadRecord>('/api/uploads', f, fields);
      setLast(rec);
      list.reload();
      if (fields.mapping) layouts.reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t('Something went wrong.'));
    } finally {
      setBusy(false);
    }
  }
  const onDrop = (e: DragEvent) => {
    e.preventDefault();
    setDragging(false);
    const f = e.dataTransfer.files[0];
    if (f) void send(f);
  };
  const forgetLayout = async (id: number) => {
    try { await api.del(`/api/uploads/mappings/${id}`); layouts.reload(); } catch (e) { setToast((e as Error).message); }
  };
  const mappingReq = last?.status === 'needs_mapping' && last.report.columns ? (last.report as MappingRequest) : null;
  const issues = Object.entries(last?.report.issues ?? {}).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
  const noData = list.data && list.data.uploads.length === 0;

  return (
    <>
      <PageHeader title={t('Upload data')} subtitle={t('Add your latest sales so forecasts and recommendations stay up to date')} />
      {noData && <Alert tone="info">{t('Upload the sales export from your cash register or online store, in any layout. Adding your product list and stock makes the recommendations more accurate.')}</Alert>}
      <div
        className={`drop${dragging ? ' dragging' : ''}`} role="button" tabIndex={0}
        onClick={() => input.current?.click()} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') input.current?.click(); }}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={onDrop}
      >
        <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="var(--accent-default)" strokeWidth="2" aria-hidden="true"><path d="M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" /></svg>
        <div className="strong">{busy ? t('Uploading and cleaning…') : <>{t('Drag your file here, or')} <u>{t('browse')}</u></>}</div>
        <div className="muted small">{t('Any sales, product or stock file from your POS or online store · Excel (.xlsx, .xls), CSV or text · Arabic or English · up to 50 MB')}</div>
        <input ref={input} type="file" accept={ACCEPT} hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) void send(f); e.target.value = ''; }} />
      </div>
      {error && <Alert tone="critical">{error}</Alert>}
      {mappingReq && last && (
        <MatchColumns req={mappingReq} file={file && file.name === last.file_name ? file : null} busy={busy}
          onPickFile={(f) => setFile(f)} onCancel={() => setLast(null)}
          onSubmit={(m) => file && void send(file, { mapping: JSON.stringify(m), replace_id: String(last.id) })} />
      )}
      {last && !mappingReq && (
        <Card title={t('Cleaning report: {f}', { f: last.file_name })} right={<Pill tone={STATUS_TONE[last.status] ?? 'neutral'}>{last.status === 'processing' ? t('Analysing…') : t(last.status)}</Pill>}>
          <div className="grid grid-3">
            <KpiCard label={t('Clean lines')} value={num(last.lines)} note={last.detected_format} />
            <KpiCard label={t('Issues fixed')} value={num(last.report.issues_fixed ?? 0)} note={last.report.rows_read ? `${num(last.report.rows_read)} rows` : undefined} />
            <KpiCard label={t('Net sales')} value={last.kind === 'sales' ? egp(last.net_sales_egp, lang) : '–'}
              note={last.report.checks?.matches_report_total ? `✓ ${t('Total matches the POS report')}` : undefined} />
          </div>
          {issues.length > 0 && (
            <div className="table-wrap">
              <table>
                <thead><tr><th>{t('What the system fixed')}</th><th className="num">{t('Count')}</th></tr></thead>
                <tbody>{issues.map(([k, n]) => <tr key={k}><td>{k}</td><td className="num">{num(n)}</td></tr>)}</tbody>
              </table>
            </div>
          )}
          {(last.report.checks?.new_products ?? 0) > 0 && (
            <Alert tone="info">{t('{n} products were new and have been added to your product list. Add their cost and supplier in a product file to improve the restock plan.', { n: num(last.report.checks?.new_products ?? 0) })}</Alert>
          )}
          <p className="muted small">{t('After each upload the models update forecasts, segments and recommendations automatically.')}</p>
        </Card>
      )}
      <div className="split">
        <Card title={t('Recent uploads')}>
          <div className="table-wrap">
            <table>
              <thead><tr><th>{t('File')}</th><th>{t('Date')}</th><th className="num">{t('Clean lines')}</th><th>{t('Status')}</th></tr></thead>
              <tbody>
                {(list.data?.uploads ?? []).length === 0 && <tr><td colSpan={4} className="muted">{t('Nothing here right now.')}</td></tr>}
                {(list.data?.uploads ?? []).map((u) => (
                  <tr key={u.id}>
                    <td><div className="strong">{u.file_name}</div><div className="muted small">{u.error || u.detected_format}</div></td>
                    <td>{day(u.created_at, lang, { year: true })}</td>
                    <td className="num">{num(u.lines)}</td>
                    <td>
                      {u.status === 'needs_mapping'
                        ? <Button size="small" onClick={() => setLast(u)}>{t('Match columns')}</Button>
                        : <Pill tone={STATUS_TONE[u.status] ?? 'neutral'}>{t(u.status)}</Pill>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
        <Card title={t('Templates')}>
          {['products', 'suppliers', 'stock', 'sales'].map((k) => (
            <div className="setting-row" key={k}>
              <span className="strong">{k}.csv</span>
              <Button size="small" onClick={() => api.download(`/api/uploads/templates/${k}`, `decisionai_${k}_template.csv`).catch((e: Error) => setToast(e.message))}>↓ CSV</Button>
            </div>
          ))}
          <p className="muted small">{t('Templates are optional: your own exports work too.')}</p>
          {(layouts.data?.mappings ?? []).length > 0 && (
            <>
              <h3 className="strong" style={{ marginTop: 16 }}>{t('Saved file layouts')}</h3>
              {layouts.data!.mappings.map((m) => (
                <div className="setting-row" key={m.id}>
                  <span><span className="strong">{m.file_name}</span><div className="muted small">{Object.values(m.mapping).join(' · ')}</div></span>
                  <Button size="small" onClick={() => void forgetLayout(m.id)}>{t('Forget')}</Button>
                </div>
              ))}
            </>
          )}
        </Card>
      </div>
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
