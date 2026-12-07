// Figma: Upload data (5:225)
import { useEffect, useRef, useState, type DragEvent } from 'react';
import { Alert, Button, Card, KpiCard, PageHeader, Pill, Toast } from '../components/ui';
import { api, ApiError } from '../lib/api';
import { day, egp, num } from '../lib/format';
import { useI18n } from '../lib/i18n';
import type { MappingRequest, SavedMapping, UploadRecord } from '../lib/types';
import { useApi } from '../lib/useApi';

const STATUS_TONE: Record<string, 'good' | 'info' | 'critical' | 'warning' | 'neutral'> = {
  undone: 'neutral',
  analysed: 'good', saved: 'good', processing: 'info', failed: 'critical', needs_mapping: 'warning' };
const ACCEPT = '.csv,.xlsx,.xls,.xlsm,.ods,.txt,.tsv,.pdf,.jpg,.jpeg,.png,.webp,image/*';
const STEPS = ['Reading your file', 'Understanding the columns', 'Cleaning the data', 'Saving'];
const isPhoto = (f: File) => /\.(jpe?g|png|webp|pdf)$/i.test(f.name) || f.type.startsWith('image/');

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
    <Card title={t('Check the columns')} right={<Pill tone="warning">{t('needs_mapping')}</Pill>}>
      <p className="muted small">{t('We read the file but are not sure about some columns. Choose which column holds each item. We will remember this layout for your next files.')}</p>
      {req.ai_note && <Alert tone="info">{t('AI: {x}', { x: req.ai_note })}</Alert>}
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

interface UndoPreview {
  can_undo: boolean; reason?: string; kind?: string; removes_lines?: number; removes_sales_egp?: number;
  restores?: number; products_added?: number; only_record?: boolean;
}

/** Undo an upload, asking twice: first what will change, then a final "are you sure". */
function UndoDialog({ upload, onClose, onDone }: { upload: UploadRecord; onClose: () => void; onDone: (msg: string) => void }) {
  const { t, lang } = useI18n();
  const [info, setInfo] = useState<UndoPreview | null>(null);
  const [step, setStep] = useState<1 | 2>(1);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api.get<UndoPreview>(`/api/uploads/${upload.id}/undo`).then(setInfo).catch((e: Error) => setError(t(e.message)));
  }, [upload.id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  async function go() {
    setBusy(true);
    try {
      await api.post(`/api/uploads/${upload.id}/undo`, { confirm: true });
      onDone(info?.only_record ? t('Removed from the list.') : t('Upload undone. Your plan is being worked out again without it.'));
    } catch (e) { setError(t((e as Error).message)); setBusy(false); }
  }
  const what = (i: UndoPreview) => {
    if (i.only_record) return t('Nothing from this file was saved, so it will only be removed from the list.');
    if (i.kind === 'sales') {
      const parts = [t('{n} sales lines worth {egp} will be removed.', { n: num(i.removes_lines ?? 0), egp: egp(i.removes_sales_egp ?? 0, lang, false) })];
      if (i.restores) parts.push(t('{n} earlier lines that this file replaced will be put back.', { n: num(i.restores) }));
      if (i.products_added) parts.push(t('Products this file added ({n}) will be removed if no other sales use them.', { n: num(i.products_added) }));
      return parts.join(' ');
    }
    return t('The {kind} list from this file ({n} rows) will be removed and the list from before it ({m} rows) will be put back.', { kind: t(i.kind ?? ''), n: num(i.removes_lines ?? 0), m: num(i.restores ?? 0) });
  };
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className={`modal${step === 2 ? ' modal-danger' : ''}`} role="alertdialog" aria-modal="true" aria-labelledby="undo-title" onClick={(e) => e.stopPropagation()}>
        <span className="modal-step">{t('Step {n} of 2', { n: step })}</span>
        <h2 id="undo-title">{step === 1 ? t('Undo this upload?') : t('Are you sure?')}</h2>
        <p className="strong">{upload.file_name}</p>
        {error && <Alert tone="critical">{error}</Alert>}
        {!info && !error && <p className="muted">{t('Checking what this file changed…')}</p>}
        {info && !info.can_undo && <Alert tone="warning">{t(info.reason ?? 'This upload cannot be undone.')}</Alert>}
        {info?.can_undo && step === 1 && <p>{what(info)}</p>}
        {info?.can_undo && step === 2 && (
          <p>{info.only_record ? t('The record will be removed from the list.') : t('This cannot be reversed. If you need this file again later, you will have to upload it again.')}</p>
        )}
        <div className="modal-actions">
          <Button onClick={onClose} autoFocus>{t('Cancel')}</Button>
          {info?.can_undo && step === 1 && <Button variant="primary" onClick={() => setStep(2)}>{t('Yes, continue')}</Button>}
          {info?.can_undo && step === 2 && (
            <Button className="btn-danger" disabled={busy} onClick={() => void go()}>{busy ? t('Undoing…') : t('Undo upload')}</Button>
          )}
        </div>
      </div>
    </div>
  );
}

export function UploadPage() {
  const { t, lang } = useI18n();
  const input = useRef<HTMLInputElement>(null);
  const camera = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [step, setStep] = useState(0);
  const [error, setError] = useState('');
  const [last, setLast] = useState<UploadRecord | null>(null);
  const [undoing, setUndoing] = useState<UploadRecord | null>(null);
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
  // The server answers once; move through the steps so the user sees it is working.
  useEffect(() => {
    if (!busy) return;
    setStep(0);
    const id = setInterval(() => setStep((s) => Math.min(s + 1, STEPS.length - 1)), file && isPhoto(file) ? 6000 : 1500);
    return () => clearInterval(id);
  }, [busy, file]);

  async function send(f: File, fields: Record<string, string> = {}) {
    setBusy(true);
    setError('');
    setFile(f);
    setLast(null);
    try {
      const rec = await api.upload<UploadRecord>('/api/uploads', f, fields);
      setLast(rec);
      list.reload();
      layouts.reload();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t('Something went wrong.'));
    } finally {
      setBusy(false);
    }
  }
  const pickFile = (el: HTMLInputElement) => { const f = el.files?.[0]; if (f) void send(f); el.value = ''; };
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
  const ins = last?.report.insights;
  const aiNote = last?.report.ai_note?.[lang === 'ar' ? 'ar' : 'en'];
  const readerNote = last?.report.checks?.ai_reader_note || last?.report.ai_reader_note;
  const noData = list.data && list.data.uploads.length === 0;

  return (
    <>
      <PageHeader title={t('Upload data')} subtitle={t('Drop any file or photo. Decisionai reads it, cleans it and updates your analysis.')} />
      {noData && <Alert tone="info">{t('Start with your sales: an export from your cash register or online store, an Excel sheet, a PDF report or even a photo of your sales notebook.')}</Alert>}
      <div
        className={`drop${dragging ? ' dragging' : ''}`} role="button" tabIndex={0} aria-busy={busy}
        onClick={() => !busy && input.current?.click()} onKeyDown={(e) => { if (!busy && (e.key === 'Enter' || e.key === ' ')) input.current?.click(); }}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={onDrop}
      >
        {busy ? (
          <ol className="upload-steps" aria-live="polite">
            {STEPS.map((s, i) => (
              <li key={s} className={i < step ? 'done' : i === step ? 'now' : ''}>{i < step ? '✓ ' : i === step ? '… ' : ''}{t(s)}</li>
            ))}
            {file && isPhoto(file) && <li className="muted small">{t('Photos and PDFs are read by the AI. This can take up to a minute.')}</li>}
          </ol>
        ) : (
          <>
            <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="var(--accent-default)" strokeWidth="2" aria-hidden="true"><path d="M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" /></svg>
            <div className="strong">{t('Drop a file or photo here')}</div>
            <div className="muted small">{t('Excel, CSV, PDF or a photo of a receipt, invoice, sales notebook or stock count · Arabic or English · up to 50 MB')}</div>
            <div style={{ display: 'flex', gap: 8, justifyContent: 'center', marginTop: 12 }}>
              <Button variant="primary" onClick={(e) => { e.stopPropagation(); input.current?.click(); }}>{t('Choose file')}</Button>
              <Button onClick={(e) => { e.stopPropagation(); camera.current?.click(); }}>{t('Take a photo')}</Button>
            </div>
          </>
        )}
        <input ref={input} type="file" accept={ACCEPT} hidden onChange={(e) => pickFile(e.target)} />
        <input ref={camera} type="file" accept="image/*" capture="environment" hidden onChange={(e) => pickFile(e.target)} />
      </div>
      {error && <Alert tone="critical">{error}</Alert>}
      {mappingReq && last && (
        <MatchColumns req={mappingReq} file={file && file.name === last.file_name ? file : null} busy={busy}
          onPickFile={(f) => setFile(f)} onCancel={() => setLast(null)}
          onSubmit={(m) => file && void send(file, { mapping: JSON.stringify(m), replace_id: String(last.id) })} />
      )}
      {last && !mappingReq && (
        <Card title={last.file_name} right={<Pill tone={STATUS_TONE[last.status] ?? 'neutral'}>{last.status === 'processing' ? t('Analysing…') : t(last.status)}</Pill>}>
          {last.kind === 'sales' && ins ? (
            <>
              <p className="strong">
                {t('{n} sales lines from {a} to {b}', { n: num(ins.lines), a: day(ins.first_day, lang, { year: true }), b: day(ins.last_day, lang, { year: true }) })}
              </p>
              {aiNote && <Alert tone="info">{aiNote}</Alert>}
              <div className="grid grid-3">
                <KpiCard label={t('Net sales')} value={egp(ins.net_sales_egp, lang)} note={ins.returns_egp > 0 ? t('Returns {x}', { x: egp(ins.returns_egp, lang) }) : undefined} />
                <KpiCard label={t('Best day')} value={day(ins.best_day.date, lang, { weekday: true })} note={egp(ins.best_day.sales_egp, lang)} />
                <KpiCard label={t('Top product')} value={ins.top_products[0]?.name ?? '–'} note={ins.top_products[0] ? `${num(ins.top_products[0].units)} ${t('units')}` : undefined} />
              </div>
            </>
          ) : (
            <p className="strong">{t('{n} rows saved to your {k} list.', { n: num(last.lines), k: t(last.kind) })}</p>
          )}
          {readerNote && <p className="muted small">{t('AI: {x}', { x: readerNote })}</p>}
          {(last.report.checks?.new_products ?? 0) > 0 && (
            <Alert tone="info">{t('{n} products were new and have been added to your product list. Add their cost and supplier in a product file to improve the restock plan.', { n: num(last.report.checks?.new_products ?? 0) })}</Alert>
          )}
          {(last.report.rows_skipped ?? 0) > 0 && <Alert tone="warning">{t('{n} rows were skipped because the product was not found.', { n: num(last.report.rows_skipped ?? 0) })}</Alert>}
          {last.report.checks?.matches_report_total && <p className="muted small">✓ {t('Total matches the POS report')}</p>}
          {issues.length > 0 && (
            <details>
              <summary className="small">{t('What we fixed ({n})', { n: num(last.report.issues_fixed ?? 0) })} · {t('Read as: {x}', { x: last.detected_format })}</summary>
              <div className="table-wrap">
                <table>
                  <tbody>{issues.map(([k, n]) => <tr key={k}><td>{k}</td><td className="num">{num(n)}</td></tr>)}</tbody>
                </table>
              </div>
            </details>
          )}
          <p className="muted small">{t('After each upload the models update forecasts, segments and recommendations automatically.')}</p>
        </Card>
      )}
      <Card title={t('Recent uploads')}>
        <div className="table-wrap">
          <table>
            <thead><tr><th>{t('File')}</th><th>{t('Date')}</th><th className="num">{t('Lines')}</th><th>{t('Status')}</th><th /></tr></thead>
            <tbody>
              {(list.data?.uploads ?? []).length === 0 && <tr><td colSpan={5} className="muted">{t('Nothing here right now.')}</td></tr>}
              {(list.data?.uploads ?? []).map((u) => (
                <tr key={u.id}>
                  <td><div className="strong">{u.file_name}</div><div className="muted small">{u.error || u.detected_format}</div></td>
                  <td>{day(u.created_at, lang, { year: true })}</td>
                  <td className="num">{num(u.lines)}</td>
                  <td>
                    {u.status === 'needs_mapping'
                      ? <Button size="small" onClick={() => setLast(u)}>{t('Check the columns')}</Button>
                      : <Pill tone={STATUS_TONE[u.status] ?? 'neutral'}>{t(u.status)}</Pill>}
                  </td>
                  <td className="num">
                    {u.status !== 'undone' && (
                      <Button size="small" className="btn-undo" onClick={() => setUndoing(u)} aria-label={t('Undo {file}', { file: u.file_name })}>↶ {t('Undo')}</Button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <details className="card">
        <summary className="strong">{t('Templates and saved layouts (optional)')}</summary>
        <p className="muted small">{t('You do not need a template: your own files work. Templates are there if you are starting from nothing.')}</p>
        {['products', 'suppliers', 'stock', 'sales'].map((k) => (
          <div className="setting-row" key={k}>
            <span className="strong">{k}.csv</span>
            <Button size="small" onClick={() => api.download(`/api/uploads/templates/${k}`, `decisionai_${k}_template.csv`).catch((e: Error) => setToast(e.message))}>↓ CSV</Button>
          </div>
        ))}
        {(layouts.data?.mappings ?? []).map((m) => (
          <div className="setting-row" key={m.id}>
            <span><span className="strong">{m.file_name}</span><div className="muted small">{Object.values(m.mapping).join(' · ')}</div></span>
            <Button size="small" onClick={() => void forgetLayout(m.id)}>{t('Forget')}</Button>
          </div>
        ))}
      </details>
      {undoing && (
        <UndoDialog upload={undoing} onClose={() => setUndoing(null)}
          onDone={(msg) => { setUndoing(null); if (last?.id === undoing.id) setLast(null); setToast(msg); list.reload(); }} />
      )}
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
