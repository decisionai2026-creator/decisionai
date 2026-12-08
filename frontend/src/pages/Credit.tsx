// Credit book (ليك وعليك): customers who owe the shop, and suppliers or people the shop owes. Net position, money due
// in and out over the next 7 days, a WhatsApp reminder for customers. Payments pay off the oldest credit first.
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { Count } from '../components/motion';
import { Alert, Button, Card, KpiCard, PageHeader, Pill, Toast } from '../components/ui';
import { api } from '../lib/api';
import { useAuth } from '../lib/auth';
import { day, egp, num } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { useApi } from '../lib/useApi';

type Side = 'receivable' | 'payable';
interface SideTotals { total_egp: number; overdue_egp: number; due_7d_egp: number; people: number; people_overdue: number; credit_this_month_egp: number; collected_this_month_egp?: number; paid_this_month_egp?: number }
interface AccountRow {
  id: number; side: Side; supplier_id: string; name: string; phone: string; note: string; due_soon_egp: number; next_due: string | null; balance_egp: number; overdue_egp: number; days_overdue: number;
  last_payment: string | null; last_activity: string | null; total_credit_egp: number; total_paid_egp: number;
}
interface Book {
  today: string; accounts: AccountRow[]; owed_to_you: SideTotals; you_owe: SideTotals; net_egp: number;
  next_7_days: { in_egp: number; out_egp: number; gap_egp: number }; total_owed_egp: number; overdue_egp: number; customers_owing: number;
  customers_overdue: number; collected_this_month_egp: number; credit_this_month_egp: number;
}
interface Entry { id: number; kind: 'credit' | 'payment'; amount_egp: number; entry_date: string; due_date: string | null; note: string }
interface Detail extends AccountRow { entries: Entry[] }

const todayIso = () => new Date().toISOString().slice(0, 10);
const plusDays = (iso: string, n: number) => { const d = new Date(iso + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };

/** Egyptian numbers in international form for WhatsApp: 010... becomes 2010... */
export function waNumber(phone: string): string {
  let d = (phone || '').replace(/\D/g, '');
  if (d.startsWith('00')) d = d.slice(2);
  if (d.startsWith('0') && d.length === 11) d = '2' + d;
  return d;
}

function reminderText(name: string, balance: number, store: string, lang: 'ar' | 'en') {
  const amount = Math.round(balance).toLocaleString('en-US');
  return lang === 'ar'
    ? `أهلاً ${name}، معاك ${store}. حابين نفكّرك بلطف إن الحساب عندنا ${amount} جنيه. تقدر تعدّي تسدده في المحل أو تحوّله، وأي استفسار إحنا موجودين. شكراً ليك!`
    : `Hello ${name}, this is ${store}. A friendly reminder that your balance with us is EGP ${amount}. You can pay at the shop or by transfer, and we are happy to help with any question. Thank you!`;
}

function Dialog({ title, step, danger, onClose, children }: { title: string; step?: string; danger?: boolean; onClose: () => void; children: ReactNode }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose(); };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className={`modal${danger ? ' modal-danger' : ''}`} role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}>
        {step && <span className="modal-step">{step}</span>}
        <h2>{title}</h2>
        {children}
      </div>
    </div>
  );
}

type Modal =
  | { type: 'account'; account?: AccountRow; side: Side }
  | { type: 'entry'; account: AccountRow; kind: 'credit' | 'payment' }
  | { type: 'remind'; account: AccountRow }
  | { type: 'delete-entry'; entry: Entry; step: 1 | 2 }
  | { type: 'remove-account'; account: AccountRow; step: 1 | 2 };

export function CreditPage() {
  const { t, lang } = useI18n();
  const { user } = useAuth();
  const { data, error, loading, reload } = useApi<Book>('/api/credit');
  const [openId, setOpenId] = useState<number | null>(null);
  const detail = useApi<Detail>(openId ? `/api/credit/accounts/${openId}` : null);
  const [modal, setModal] = useState<Modal | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [q, setQ] = useState('');
  const [showSettled, setShowSettled] = useState(false);
  const [side, setSide] = useState<Side>('receivable');
  const canFix = user?.role !== 'staff';

  const refresh = () => { reload(); if (openId) detail.reload(); };
  const fail = (e: unknown) => setToast(t((e as Error).message));
  const rows = useMemo(() => (data?.accounts ?? []).filter((a) => a.side === side && (showSettled || Math.abs(a.balance_egp) > 0.005 || a.last_activity === null)
    && (a.name + ' ' + a.phone + ' ' + a.note).toLowerCase().includes(q.trim().toLowerCase())), [data, q, showSettled, side]);

  if (loading && !data) return <><PageHeader title={t('Credit book')} /><LoadingState /></>;
  if (error) return <><PageHeader title={t('Credit book')} /><ErrorState status={error.status} message={error.message} onRetry={reload} /></>;
  if (!data) return null;
  const open = data.accounts.find((a) => a.id === openId) ?? null;

  return (
    <>
      <PageHeader title={t('Credit book')} subtitle={t('What customers owe you and what you owe suppliers and others, in one place.')}
        actions={<>
          <Button onClick={() => api.download('/api/credit/export', 'decisionai_credit_book.xlsx').catch(fail)}>{t('Download Excel')}</Button>
          <Button variant="primary" onClick={() => setModal({ type: 'account', side })}>+ {side === 'receivable' ? t('Add customer') : t('Add supplier or person')}</Button>
        </>} />

      <div className="grid grid-4">
        <KpiCard label={t('Owed to you')} value={<Count value={data.owed_to_you.total_egp} format={(v) => egp(v, lang)} />}
          note={data.owed_to_you.overdue_egp > 0 ? t('{egp} late', { egp: egp(data.owed_to_you.overdue_egp, lang) }) : t('Nothing late')} />
        <KpiCard label={t('You owe')} value={<Count value={data.you_owe.total_egp} format={(v) => egp(v, lang)} />}
          note={data.you_owe.overdue_egp > 0 ? t('{egp} late', { egp: egp(data.you_owe.overdue_egp, lang) }) : t('Nothing late')} />
        <KpiCard label={t('Net')} value={<Count value={Math.abs(data.net_egp)} format={(v) => egp(v, lang)} />}
          note={data.net_egp >= 0 ? t('You are owed more than you owe') : t('You owe more than you are owed')} />
        <KpiCard label={t('Next 7 days')} value={<span className="credit-week"><span className="in">↓ {egp(data.next_7_days.in_egp, lang)}</span><span className="out">↑ {egp(data.next_7_days.out_egp, lang)}</span></span>}
          note={t('Due to come in · due to pay (including late)')} />
      </div>

      {data.next_7_days.gap_egp < 0 && (
        <Alert tone="warning"><b>{t('You need {egp} more this week.', { egp: egp(-data.next_7_days.gap_egp, lang) })}</b> {t('You must pay more in the next 7 days than customers are due to pay you. Collect late payments first, or agree a later date with a supplier.')}</Alert>
      )}
      {side === 'receivable' && data.customers_overdue > 0 && (
        <Alert tone="info"><b>{t('{n} customers are late.', { n: num(data.customers_overdue) })}</b> {t('Send them a friendly WhatsApp reminder with the Remind button.')}</Alert>
      )}
      {side === 'payable' && data.you_owe.people_overdue > 0 && (
        <Alert tone="critical"><b>{t('You are late paying {n}.', { n: num(data.you_owe.people_overdue) })}</b> {t('Paying suppliers on time keeps good prices and credit terms.')}</Alert>
      )}

      <div className="tabs credit-side" role="group" aria-label={t('Side')}>
        <button type="button" className="tab" aria-pressed={side === 'receivable'} onClick={() => { setSide('receivable'); setOpenId(null); }}>
          {t('Owed to you (ليك)')} <span className="tab-count">{num(data.owed_to_you.people)}</span></button>
        <button type="button" className="tab" aria-pressed={side === 'payable'} onClick={() => { setSide('payable'); setOpenId(null); }}>
          {t('You owe (عليك)')} <span className="tab-count">{num(data.you_owe.people)}</span></button>
      </div>

      <Card title={side === 'receivable' ? t('Customers') : t('Suppliers and others')} right={
        <span className="credit-tools">
          <input className="input" placeholder={t('Search by name or phone')} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t('Search by name or phone')} />
          <label className="small"><input type="checkbox" checked={showSettled} onChange={(e) => setShowSettled(e.target.checked)} /> {t('Show paid up')}</label>
        </span>}>
        {data.accounts.filter((a) => a.side === side).length === 0 ? (
          <div className="empty">
            <p className="strong">{side === 'receivable' ? t('Start your credit book') : t('Add what you owe')}</p>
            <p className="muted">{side === 'receivable' ? t('Add a customer who buys on credit, then record what they take and what they pay.')
              : t('Add a supplier, a wholesaler, your landlord or anyone you owe, then record what you buy on credit and what you pay.')}</p>
            <Button variant="primary" onClick={() => setModal({ type: 'account', side })}>+ {side === 'receivable' ? t('Add customer') : t('Add supplier or person')}</Button>
          </div>
        ) : (
          <div className="table-wrap">
            <table>
              <thead><tr><th>{side === 'receivable' ? t('Customer') : t('Name')}</th><th className="num">{side === 'receivable' ? t('Owes') : t('You owe')}</th><th>{t('Status')}</th><th>{t('Last payment')}</th><th /></tr></thead>
              <tbody>
                {rows.map((a) => (
                  <tr key={a.id} className={`credit-row${a.id === openId ? ' selected' : ''}`} onClick={() => setOpenId(a.id === openId ? null : a.id)}>
                    <td><span className="strong">{a.name}</span>{a.phone && <span className="muted small"> · {a.phone}</span>}
                      {a.note && <div className="muted small">{a.note}</div>}</td>
                    <td className="num strong">{egp(a.balance_egp, lang, false)}</td>
                    <td>{a.overdue_egp > 0.005
                      ? <Pill tone="critical">{t('{egp} late · {d} days', { egp: egp(a.overdue_egp, lang), d: num(a.days_overdue) })}</Pill>
                      : a.balance_egp > 0.005 ? <Pill tone="info">{a.next_due ? t('Due {d}', { d: day(a.next_due, lang) }) : t('Not due yet')}</Pill> : <Pill tone="good">{t('Paid up')}</Pill>}</td>
                    <td>{a.last_payment ? day(a.last_payment, lang, { year: true }) : '–'}</td>
                    <td className="num credit-actions" onClick={(e) => e.stopPropagation()}>
                      <Button size="small" onClick={() => setModal({ type: 'entry', account: a, kind: 'credit' })}>+ {a.side === 'receivable' ? t('Credit') : t('Bought on credit')}</Button>
                      <Button size="small" onClick={() => setModal({ type: 'entry', account: a, kind: 'payment' })}>+ {a.side === 'receivable' ? t('Payment') : t('I paid')}</Button>
                      {a.side === 'receivable' && a.balance_egp > 0.005 && <Button size="small" className="btn-wa" onClick={() => setModal({ type: 'remind', account: a })}>{t('Remind')}</Button>}
                    </td>
                  </tr>
                ))}
                {rows.length === 0 && <tr><td colSpan={5} className="muted">{t('No customers match.')}</td></tr>}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      {open && (
        <Card title={<span className="gold-title">{open.name}</span>} right={
          <span className="credit-tools">
            <Button size="small" onClick={() => setModal({ type: 'account', account: open, side: open.side })}>{t('Edit')}</Button>
            {canFix && Math.abs(open.balance_egp) <= 0.005 && <Button size="small" onClick={() => setModal({ type: 'remove-account', account: open, step: 1 })}>{t('Remove')}</Button>}
            <Button size="small" onClick={() => setOpenId(null)}>{t('Close')}</Button>
          </span>}>
          <div className="credit-sum">
            <span>{open.side === 'receivable' ? t('Took on credit') : t('Bought on credit')}<b>{egp(open.total_credit_egp, lang, false)}</b></span>
            <span>{open.side === 'receivable' ? t('Paid') : t('You paid')}<b>{egp(open.total_paid_egp, lang, false)}</b></span>
            <span>{open.side === 'receivable' ? t('Owes') : t('You owe')}<b>{egp(open.balance_egp, lang, false)}</b></span>
          </div>
          {detail.loading && !detail.data ? <LoadingState /> : (
            <div className="table-wrap">
              <table>
                <thead><tr><th>{t('Date')}</th><th>{t('Type')}</th><th className="num">{t('Amount')}</th><th>{t('Due')}</th><th>{t('Note')}</th><th /></tr></thead>
                <tbody>
                  {(detail.data?.entries ?? []).map((e) => (
                    <tr key={e.id}>
                      <td>{day(e.entry_date, lang, { year: true })}</td>
                      <td>{e.kind === 'credit' ? <Pill tone="warning">{t('Credit')}</Pill> : <Pill tone="good">{t('Payment')}</Pill>}</td>
                      <td className="num">{egp(e.amount_egp, lang, false)}</td>
                      <td>{e.due_date ? day(e.due_date, lang, { year: true }) : '–'}</td>
                      <td>{e.note || '–'}</td>
                      <td className="num">{canFix && <Button size="small" className="btn-undo" onClick={() => setModal({ type: 'delete-entry', entry: e, step: 1 })}>{t('Delete')}</Button>}</td>
                    </tr>
                  ))}
                  {(detail.data?.entries ?? []).length === 0 && <tr><td colSpan={6} className="muted">{t('Nothing recorded yet.')}</td></tr>}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {modal?.type === 'account' && <AccountDialog account={modal.account} side={modal.side} onClose={() => setModal(null)} onSaved={(id, isNew) => {
        setModal(null); setToast(isNew ? t('Added.') : t('Saved')); if (isNew) setOpenId(id); refresh();
      }} />}
      {modal?.type === 'entry' && <EntryDialog account={modal.account} kind={modal.kind} onClose={() => setModal(null)} onSaved={(msg) => {
        setModal(null); setToast(msg); setOpenId(modal.account.id); refresh();
      }} />}
      {modal?.type === 'remind' && <RemindDialog account={modal.account} store={user?.store_name ?? 'Decisionai'} onClose={() => setModal(null)} onCopied={() => setToast(t('Message copied.'))} />}
      {modal?.type === 'delete-entry' && (
        <Dialog title={modal.step === 1 ? t('Delete this line?') : t('Are you sure?')} step={t('Step {n} of 2', { n: modal.step })} danger={modal.step === 2} onClose={() => setModal(null)}>
          <p>{modal.entry.kind === 'credit' ? t('Credit') : t('Payment')} · {egp(modal.entry.amount_egp, lang, false)} · {day(modal.entry.entry_date, lang, { year: true })}</p>
          <p className="muted">{modal.step === 1 ? t('Delete only a line entered by mistake. The balance will be worked out again.') : t('This cannot be reversed.')}</p>
          <div className="modal-actions">
            <Button onClick={() => setModal(null)} autoFocus>{t('Cancel')}</Button>
            {modal.step === 1
              ? <Button variant="primary" onClick={() => setModal({ ...modal, step: 2 })}>{t('Yes, continue')}</Button>
              : <Button className="btn-danger" onClick={() => api.del(`/api/credit/entries/${modal.entry.id}`).then(() => { setModal(null); setToast(t('Line deleted.')); refresh(); }).catch(fail)}>{t('Delete line')}</Button>}
          </div>
        </Dialog>
      )}
      {modal?.type === 'remove-account' && (
        <Dialog title={modal.step === 1 ? t('Remove {name} from the book?', { name: modal.account.name }) : t('Are you sure?')} step={t('Step {n} of 2', { n: modal.step })} danger={modal.step === 2} onClose={() => setModal(null)}>
          <p className="muted">{modal.step === 1 ? t('They owe nothing now. Their history is kept, but they will no longer show in the list.') : t('This cannot be reversed.')}</p>
          <div className="modal-actions">
            <Button onClick={() => setModal(null)} autoFocus>{t('Cancel')}</Button>
            {modal.step === 1
              ? <Button variant="primary" onClick={() => setModal({ ...modal, step: 2 })}>{t('Yes, continue')}</Button>
              : <Button className="btn-danger" onClick={() => api.del(`/api/credit/accounts/${modal.account.id}`).then(() => { setModal(null); setOpenId(null); setToast(t('Customer removed.')); refresh(); }).catch(fail)}>{t('Remove customer')}</Button>}
          </div>
        </Dialog>
      )}
      <Toast message={toast} onClose={() => setToast(null)} tone="good" />
    </>
  );

}

function AccountDialog({ account, side, onClose, onSaved }: { account?: AccountRow; side: Side; onClose: () => void; onSaved: (id: number, isNew: boolean) => void }) {
  const { t } = useI18n();
  const sup = useApi<{ suppliers: { supplier_id: string; name: string; phone: string }[] }>(side === 'payable' ? '/api/credit/suppliers' : null);
  const [supplierId, setSupplierId] = useState(account?.supplier_id ?? '');
  const [name, setName] = useState(account?.name ?? '');
  const [phone, setPhone] = useState(account?.phone ?? '');
  const [note, setNote] = useState(account?.note ?? '');
  const [err, setErr] = useState<string | null>(null);
  const save = async () => {
    if (!name.trim()) { setErr(t('Enter a name.')); return; }
    try {
      const body = { side, supplier_id: side === 'payable' ? supplierId : '', name, phone, note };
      const r = account ? await api.patch<{ id: number }>(`/api/credit/accounts/${account.id}`, body) : await api.post<{ id: number }>('/api/credit/accounts', body);
      onSaved(r.id, !account);
    } catch (e) { setErr(t((e as Error).message)); }
  };
  return (
    <Dialog title={account ? t('Edit') : side === 'receivable' ? t('Add customer') : t('Add supplier or person')} onClose={onClose}>
      {side === 'payable' && (sup.data?.suppliers ?? []).length > 0 && (
        <label className="field"><span>{t('One of your suppliers (optional)')}</span>
          <select className="input" value={supplierId} onChange={(e) => {
            const v = e.target.value; setSupplierId(v);
            const found = sup.data?.suppliers.find((x) => x.supplier_id === v);
            if (found) { setName(found.name); if (found.phone && !phone) setPhone(found.phone); }
          }}>
            <option value="">{t('Someone else (landlord, a person…)')}</option>
            {sup.data?.suppliers.map((x) => <option key={x.supplier_id} value={x.supplier_id}>{x.name}</option>)}
          </select>
        </label>
      )}
      <label className="field"><span>{t('Name')}</span><input className="input" value={name} onChange={(e) => { setName(e.target.value); setErr(null); }} autoFocus placeholder={side === 'receivable' ? t('Om Youssef') : t('El Nour Wholesale')} /></label>
      <label className="field"><span>{t('Phone or WhatsApp (optional)')}</span><input className="input" inputMode="tel" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="010 1234 5678" /></label>
      <label className="field"><span>{t('Note (optional)')}</span><input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder={t('Pays at the end of each month')} /></label>
      {err && <p className="error-text">{err}</p>}
      <div className="modal-actions"><Button onClick={onClose}>{t('Cancel')}</Button><Button variant="primary" onClick={() => void save()}>{t('Save')}</Button></div>
    </Dialog>
  );
}

function EntryDialog({ account, kind, onClose, onSaved }: { account: AccountRow; kind: 'credit' | 'payment'; onClose: () => void; onSaved: (msg: string) => void }) {
  const { t, lang } = useI18n();
  const [amount, setAmount] = useState(kind === 'payment' && account.balance_egp > 0 ? String(Math.round(account.balance_egp)) : '');
  const [date, setDate] = useState(todayIso());
  const [due, setDue] = useState(plusDays(todayIso(), account.side === 'payable' ? 14 : 30));
  const [note, setNote] = useState('');
  const [err, setErr] = useState<string | null>(null);
  const save = async () => {
    const n = Number(amount);
    if (!(n > 0)) { setErr(t('Enter an amount above zero.')); return; }
    if (kind === 'credit' && due < date) { setErr(t('The due date cannot be before the date.')); return; }
    try {
      await api.post(`/api/credit/accounts/${account.id}/entries`, { kind, amount_egp: n, entry_date: date, due_date: kind === 'credit' ? due : null, note });
      onSaved(kind === 'credit' ? t('Saved') : t('Payment recorded.'));
    } catch (e) { setErr(t((e as Error).message)); }
  };
  return (
    <Dialog title={account.side === 'payable'
      ? (kind === 'credit' ? t('You bought from {name} on credit', { name: account.name }) : t('You paid {name}', { name: account.name }))
      : (kind === 'credit' ? t('{name} took goods on credit', { name: account.name }) : t('{name} paid', { name: account.name }))} onClose={onClose}>
      <label className="field"><span>{t('Amount (EGP)')}</span><input className="input" inputMode="decimal" value={amount} onChange={(e) => { setAmount(e.target.value.replace(/[^\d.]/g, '')); setErr(null); }} autoFocus placeholder="500" /></label>
      {kind === 'payment' && account.balance_egp > 0 && <p className="muted small">{account.side === 'payable' ? t('You owe {egp}.', { egp: egp(account.balance_egp, lang, false) }) : t('They owe {egp}.', { egp: egp(account.balance_egp, lang, false) })}</p>}
      <div className="two">
        <label className="field"><span>{t('Date')}</span><input className="input" type="date" value={date} max={todayIso()} onChange={(e) => { setDate(e.target.value); if (kind === 'credit') setDue(plusDays(e.target.value, account.side === 'payable' ? 14 : 30)); }} /></label>
        {kind === 'credit' && <label className="field"><span>{t('Pay by')}</span><input className="input" type="date" value={due} min={date} onChange={(e) => setDue(e.target.value)} /></label>}
      </div>
      <label className="field"><span>{t('Note (optional)')}</span><input className="input" value={note} onChange={(e) => setNote(e.target.value)} placeholder={kind === 'credit' ? (account.side === 'payable' ? t('What you bought') : t('What they took')) : t('Cash, InstaPay…')} /></label>
      {err && <p className="error-text">{err}</p>}
      <div className="modal-actions"><Button onClick={onClose}>{t('Cancel')}</Button><Button variant="primary" onClick={() => void save()}>{t('Save')}</Button></div>
    </Dialog>
  );
}

function RemindDialog({ account, store, onClose, onCopied }: { account: AccountRow; store: string; onClose: () => void; onCopied: () => void }) {
  const { t, lang } = useI18n();
  const [msgLang, setMsgLang] = useState<'ar' | 'en'>('ar');   // most customers read Arabic
  const [text, setText] = useState(reminderText(account.name, account.balance_egp, store, 'ar'));
  const number = waNumber(account.phone);
  const switchLang = (l: 'ar' | 'en') => { setMsgLang(l); setText(reminderText(account.name, account.balance_egp, store, l)); };
  return (
    <Dialog title={t('Remind {name}', { name: account.name })} onClose={onClose}>
      <p className="muted small">{t('They owe {egp}. You can change the message before sending.', { egp: egp(account.balance_egp, lang, false) })}</p>
      <div className="tabs" role="group">
        <button type="button" className="tab" aria-pressed={msgLang === 'ar'} onClick={() => switchLang('ar')}>العربية</button>
        <button type="button" className="tab" aria-pressed={msgLang === 'en'} onClick={() => switchLang('en')}>English</button>
      </div>
      <textarea className="input" rows={5} dir={msgLang === 'ar' ? 'rtl' : 'ltr'} value={text} onChange={(e) => setText(e.target.value)} aria-label={t('Message')} />
      {!number && <p className="muted small">{t('Add a WhatsApp number to this customer to open WhatsApp directly. You can still copy the message.')}</p>}
      <div className="modal-actions">
        <Button onClick={() => { void navigator.clipboard?.writeText(text); onCopied(); }}>{t('Copy message')}</Button>
        {number && <a className="btn btn-primary btn-wa" href={`https://wa.me/${number}?text=${encodeURIComponent(text)}`} target="_blank" rel="noreferrer" onClick={onClose}>{t('Open WhatsApp')}</a>}
      </div>
    </Dialog>
  );
}
