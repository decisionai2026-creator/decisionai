// Billing: plans from the Chapter 3 revenue model, invoices, online payment through Paymob (card, wallet, Fawry),
// and manual payment by InstaPay, bank transfer or wallet.
import { useEffect, useState } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { Alert, Button, Card, Input, PageHeader, Pill, Tabs, Toast, type Tone } from '../components/ui';
import { api, ApiError } from '../lib/api';
import { useAuth } from '../lib/auth';
import { day, egp } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { useRoute } from '../lib/router';
import type { Billing, Invoice } from '../lib/types';
import { useApi } from '../lib/useApi';

const STATUS: Record<Invoice['status'], { label: string; tone: Tone }> = {
  awaiting_payment: { label: 'Awaiting payment', tone: 'warning' },
  awaiting_confirmation: { label: 'Awaiting confirmation', tone: 'info' },
  paid: { label: 'Paid', tone: 'good' },
  cancelled: { label: 'Cancelled', tone: 'neutral' },
};
const METHODS = [['instapay', 'InstaPay'], ['bank_transfer', 'Bank transfer'], ['wallet', 'Mobile wallet']] as const;
const METHOD_LABEL: Record<string, string> = { ...Object.fromEntries(METHODS), paymob: 'Paid online (Paymob)' };

export function BillingPage() {
  const { t, lang } = useI18n();
  const { refresh } = useAuth();
  const { data, error, loading, reload } = useApi<Billing>('/api/billing');
  const [cycle, setCycle] = useState<'monthly' | 'annual'>('monthly');
  const [method, setMethod] = useState<string>('instapay');
  const [reference, setReference] = useState('');
  const [toast, setToast] = useState<string | null>(null);
  const [paying, setPaying] = useState(false);
  const { query } = useRoute();
  const result = query.get('payment');
  useEffect(() => { if (result === 'success') refresh(); }, [result]); // eslint-disable-line react-hooks/exhaustive-deps
  if (loading && !data) return <LoadingState />;
  if (error) return <ErrorState status={error.status} message={error.message} onRetry={reload} />;
  if (!data) return null;
  const fail = (e: unknown) => setToast(e instanceof ApiError ? e.message : t('Something went wrong.'));
  const open = data.invoices.find((i) => i.status === 'awaiting_payment');
  const toConfirm = data.invoices.filter((i) => i.status === 'awaiting_confirmation');

  async function choose(plan: string) {
    try {
      await api.post('/api/billing/plan', { plan, billing_cycle: cycle });
      setToast(plan === 'Free' ? t('You are on the Free plan now.') : t('Invoice created. Pay it to start the plan.'));
      await refresh();
      reload();
    } catch (e) { fail(e); }
  }
  async function reportPayment(inv: Invoice) {
    try {
      await api.post(`/api/billing/invoices/${inv.id}/payment`, { payment_method: method, payment_reference: reference.trim() });
      setReference('');
      setToast(t('Thank you. We will confirm your payment soon.'));
      reload();
    } catch (e) { fail(e); }
  }
  async function payOnline(inv: Invoice) {
    setPaying(true);
    try {
      const r = await api.post<{ checkout_url: string }>(`/api/billing/invoices/${inv.id}/checkout`);
      window.location.href = r.checkout_url;      // Paymob's secure page; it sends the customer back to Billing
    } catch (e) { setPaying(false); fail(e); }
  }
  async function confirm(inv: Invoice) {
    try {
      await api.post(`/api/billing/invoices/${inv.id}/confirm`);
      setToast(t('Payment confirmed. The plan is active.'));
      await refresh();
      reload();
    } catch (e) { fail(e); }
  }
  const destination = (m: string) => data.payment_methods[m as keyof Billing['payment_methods']] || t('Ask Decisionai for the details');

  return (
    <>
      <PageHeader title={t('Plan and billing')}
        subtitle={data.paid_until ? t('{plan} plan, paid until {date}', { plan: data.plan, date: day(data.paid_until, lang, { year: true }) })
          : t('{plan} plan', { plan: data.plan })}
        actions={<Tabs label={t('Billing cycle')} value={cycle} onChange={setCycle}
          options={[{ value: 'monthly', label: t('Monthly') }, { value: 'annual', label: t('Annual: 2 months free') }]} />} />
      {data.can_confirm && toConfirm.length > 0 && (
        <Alert tone="warning"><b>{t('{n} payment(s) to confirm.', { n: toConfirm.length })}</b> {t('Check the reference in your InstaPay, bank or wallet account first.')}</Alert>
      )}
      {result === 'success' && <Alert tone="good"><b>{t('Payment received.')}</b> {t('Thank you. Your plan is active.')}</Alert>}
      {result === 'pending' && <Alert tone="info"><b>{t('Payment pending.')}</b> {t('Your plan starts as soon as Paymob confirms the payment (for Fawry or Aman, after you pay at the kiosk).')}</Alert>}
      {result === 'failed' && <Alert tone="warning"><b>{t('The payment did not go through.')}</b> {t('No money was taken. Try again or pay by InstaPay below.')}</Alert>}
      {result === 'unverified' && <Alert tone="warning">{t('We could not confirm this payment yet. If money was taken, your plan will start once Paymob tells us.')}</Alert>}
      <div className="grid grid-4">
        {data.plans.map((p) => {
          const current = p.name === data.plan;
          const price = cycle === 'annual' ? p.annual_price_egp : p.price_egp;
          return (
            <div key={p.name} className={`card plan-card${current ? ' current' : ''}`}>
              <div className="card-head"><h2>{p.name}</h2>{current && <Pill tone="good">{t('Current plan')}</Pill>}</div>
              <div className="value num">{egp(price, lang, false)}</div>
              <div className="muted small">{price ? (cycle === 'annual' ? t('per year (12 months for the price of 10)') : t('per month')) : t('No card or payment needed')}</div>
              <p className="small strong">{t(p.for)}</p>
              <ul className="features">{p.features.map((f) => <li key={f}>✓ {t(f)}</li>)}</ul>
              {data.can_manage && !current && (
                <Button variant={p.name === 'Pro' ? 'primary' : 'secondary'} block onClick={() => choose(p.name)}>
                  {p.name === 'Free' ? t('Move to Free') : t('Choose {plan}', { plan: p.name })}
                </Button>
              )}
            </div>
          );
        })}
      </div>
      {open && data.can_manage && (
        <Card title={t('Pay invoice {n}', { n: open.number })} right={<span className="strong num">{egp(open.amount_egp, lang, false)}</span>}>
          {data.online_payment?.enabled && (
            <div className="pay-online">
              <div className="two" style={{ alignItems: 'center' }}>
                <div>
                  <b>{t('Pay online now')}</b> {data.online_payment.test_mode && <Pill tone="info">{t('Test mode: no real money')}</Pill>}
                  <div className="muted small">{t('Card (Visa, Mastercard, Meeza), mobile wallet or Fawry/Aman. The plan starts as soon as you pay.')}</div>
                </div>
                <div><Button variant="primary" disabled={paying} onClick={() => payOnline(open)}>
                  {paying ? t('Opening Paymob…') : t('Pay {amount} online', { amount: egp(open.amount_egp, lang, false) })}</Button></div>
              </div>
              <p className="muted small">{t('Card details are entered on Paymob’s secure page, never in Decisionai.')}</p>
              <hr />
              <p className="strong">{t('Or pay by transfer')}</p>
            </div>
          )}
          <p>{t('Send {amount} for the {plan} plan ({months} months), then enter the transfer reference below.', {
            amount: egp(open.amount_egp, lang, false), plan: open.plan, months: open.months })}</p>
          <div className="pay-methods">
            {METHODS.map(([key, label]) => (
              <button key={key} type="button" className="plan" aria-pressed={method === key} onClick={() => setMethod(key)}>
                <b>{t(label)}</b><div className="muted small">{destination(key)}</div>
              </button>
            ))}
          </div>
          <div className="two" style={{ alignItems: 'end' }}>
            <Input id="ref" label={t('Transfer reference')} placeholder={t('e.g. the InstaPay reference number')} value={reference}
              onChange={(e) => setReference(e.target.value)} />
            <div><Button variant="primary" disabled={reference.trim().length < 4} onClick={() => reportPayment(open)}>{t('I have paid')}</Button></div>
          </div>
          <p className="muted small">{t('Decisionai never asks for card numbers or passwords.')}</p>
        </Card>
      )}
      <Card title={t('Invoices')}>
        <div className="table-wrap">
          <table>
            <thead><tr><th>{t('Invoice')}</th><th>{t('Plan')}</th><th>{t('Date')}</th><th>{t('Period')}</th><th className="num">{t('Amount')}</th><th>{t('Status')}</th><th /></tr></thead>
            <tbody>
              {data.invoices.length === 0 && <tr><td colSpan={7} className="muted">{t('No invoices yet.')}</td></tr>}
              {data.invoices.map((i) => (
                <tr key={i.id}>
                  <td className="strong">{i.number}</td>
                  <td>{i.plan} · {i.billing_cycle === 'annual' ? t('Annual') : t('Monthly')}</td>
                  <td>{i.created_at ? day(i.created_at, lang, { year: true }) : '–'}</td>
                  <td>{i.period_start && i.period_end ? `${day(i.period_start, lang)} – ${day(i.period_end, lang, { year: true })}` : '–'}</td>
                  <td className="num">{egp(i.amount_egp, lang, false)}</td>
                  <td><Pill tone={STATUS[i.status].tone}>{t(STATUS[i.status].label)}</Pill>
                    {i.payment_reference && <div className="muted small">{t(METHOD_LABEL[i.payment_method] ?? '')} · {i.payment_reference}</div>}</td>
                  <td>{data.can_confirm && i.status === 'awaiting_confirmation' && <Button size="small" variant="primary" onClick={() => confirm(i)}>{t('Confirm payment')}</Button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
