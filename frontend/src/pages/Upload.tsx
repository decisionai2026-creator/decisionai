// Figma: Upload data (5:225)
import { useEffect, useRef, useState, type DragEvent } from 'react';
import { Alert, Button, Card, KpiCard, PageHeader, Pill, Toast } from '../components/ui';
import { api, ApiError } from '../lib/api';
import { day, egp, num } from '../lib/format';
import { useI18n } from '../lib/i18n';
import type { UploadRecord } from '../lib/types';
import { useApi } from '../lib/useApi';

const STATUS_TONE: Record<string, 'good' | 'info' | 'critical' | 'neutral'> = { analysed: 'good', saved: 'good', processing: 'info', failed: 'critical' };

export function UploadPage() {
  const { t, lang } = useI18n();
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [last, setLast] = useState<UploadRecord | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const list = useApi<{ uploads: UploadRecord[]; analysis_status: string }>('/api/uploads');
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

  async function send(file: File) {
    setBusy(true);
    setError('');
    try {
      const rec = await api.upload<UploadRecord>('/api/uploads', file);
      setLast(rec);
      list.reload();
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
  const issues = Object.entries(last?.report.issues ?? {}).filter(([, n]) => n > 0).sort((a, b) => b[1] - a[1]);
  const noData = list.data && list.data.uploads.length === 0;

  return (
    <>
      <PageHeader title={t('Upload data')} subtitle={t('Add your latest sales so forecasts and recommendations stay up to date')} />
      {noData && <Alert tone="info">{t('Start by uploading your product list, then your stock and sales.')}</Alert>}
      <div
        className={`drop${dragging ? ' dragging' : ''}`} role="button" tabIndex={0}
        onClick={() => input.current?.click()} onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') input.current?.click(); }}
        onDragOver={(e) => { e.preventDefault(); setDragging(true); }} onDragLeave={() => setDragging(false)} onDrop={onDrop}
      >
        <svg width="40" height="40" viewBox="0 0 24 24" fill="none" stroke="var(--accent-default)" strokeWidth="2" aria-hidden="true"><path d="M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" /></svg>
        <div className="strong">{busy ? t('Uploading and cleaning…') : <>{t('Drag your file here, or')} <u>{t('browse')}</u></>}</div>
        <div className="muted small">{t('POS export (.xlsx), online-store export (.csv) or a Decisionai template · Arabic or English · up to 50 MB')}</div>
        <input ref={input} type="file" accept=".csv,.xlsx,.xls" hidden onChange={(e) => { const f = e.target.files?.[0]; if (f) void send(f); e.target.value = ''; }} />
      </div>
      {error && <Alert tone="critical">{error}</Alert>}
      {last && (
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
                    <td><Pill tone={STATUS_TONE[u.status] ?? 'neutral'}>{t(u.status)}</Pill></td>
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
        </Card>
      </div>
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
