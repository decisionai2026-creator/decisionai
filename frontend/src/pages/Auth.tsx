// Figma: Login (3:21) and Sign up (3:61).
import { useState, type FormEvent } from 'react';
import { Logo } from '../components/Layout';
import { Button, Input } from '../components/ui';
import { ApiError, DEMO } from '../lib/api';
import { useAuth } from '../lib/auth';
import { useI18n } from '../lib/i18n';
import { Link, navigate } from '../lib/router';
import { BUSINESS_GROUPS, DEFAULT_BUSINESS_TYPE, groupOf } from '../lib/businessTypes';

export function Brand({ signup }: { signup?: boolean }) {
  const { t } = useI18n();
  const points = signup
    ? ['Set up your store in 3 minutes.', 'Upload your sales file', 'Get your first recommendations']
    : ['13-week demand forecasts, Ramadan and Eid included', 'Restock quantities by supplier and order day', 'Customer groups and who to contact this week'];
  return (
    <aside className="auth-brand">
      <Link to="/welcome" className="brand" ><Logo size={40} /><b style={{ fontSize: 22 }}>Decisionai</b></Link>
      <div className="headline">{t('Know what to restock, discount and promote.')}</div>
      <p className="lead">{t('AI decision support for retail and e-commerce SMEs in Egypt.')}</p>
      <ul>{points.map((p) => <li key={p}>✓&nbsp;&nbsp;{t(p)}</li>)}</ul>
    </aside>
  );
}

export function LangSwitch() {
  const { lang, setLang, t } = useI18n();
  return (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
      <Link to="/welcome" className="muted small">{lang === 'ar' ? '→ ' : '← '}{t('Home')}</Link>
      <Button size="small" onClick={() => setLang(lang === 'en' ? 'ar' : 'en')}>{lang === 'en' ? 'العربية' : 'English'}</Button>
    </div>
  );
}

export function LoginPage() {
  const { t } = useI18n();
  const { login } = useAuth();
  const [email, setEmail] = useState(DEMO ? 'owner@decisionai.app' : '');
  const [password, setPassword] = useState(DEMO ? 'demo-password' : '');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await login(email.trim(), password);
      navigate('/overview');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('Something went wrong.'));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="auth">
      <Brand />
      <div className="auth-form-area">
        <form className="auth-form" onSubmit={submit} noValidate>
          <LangSwitch />
          <div>
            <h1>{t('Welcome back')}</h1>
            <p className="muted">{t('Log in to your store')}</p>
          </div>
          <Input id="email" label={t('Email')} type="email" autoComplete="username" placeholder={t('Enter your email')}
            value={email} onChange={(e) => setEmail(e.target.value)} required />
          <Input id="password" label={t('Password')} type="password" autoComplete="current-password" placeholder={t('Enter your password')}
            value={password} onChange={(e) => setPassword(e.target.value)} required />
          <div style={{ textAlign: 'end', marginTop: -6 }}><Link to="/forgot-password">{t('Forgot password?')}</Link></div>
          {error && <div className="form-error" role="alert">{error}</div>}
          <Button type="submit" variant="primary" block disabled={busy || !email || !password}>{busy ? t('Loading…') : t('Log in')}</Button>
          <p className="muted" style={{ textAlign: 'center' }}>
            {t("Don't have an account?")} <Link to="/signup">{t('Create an account')}</Link>
          </p>
        </form>
      </div>
    </div>
  );
}

// Chapter 3 revenue model
const PLANS = [['Free', 0], ['Basic', 499], ['Pro', 999], ['Business', 1999]] as const;

export function SignupPage() {
  const { t, lang } = useI18n();
  const { signup } = useAuth();
  const [f, setF] = useState({ name: '', store_name: '', business_type: DEFAULT_BUSINESS_TYPE, phone: '', email: '', password: '', confirm: '', plan: 'Free' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (f.password !== f.confirm) { setError(t('Passwords do not match.')); return; }
    setBusy(true);
    setError('');
    try {
      const { confirm: _c, ...body } = f;
      await signup(body);
      navigate('/upload');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : t('Something went wrong.'));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="auth">
      <Brand signup />
      <div className="auth-form-area">
        <form className="auth-form wide" onSubmit={submit} noValidate>
          <LangSwitch />
          <div>
            <h1>{t('Create your account')}</h1>
            <p className="muted">{t('Start free. Upgrade any time.')}</p>
          </div>
          <div className="two">
            <Input id="name" label={t('Full name')} value={f.name} onChange={set('name')} autoComplete="name" />
            <Input id="store" label={t('Store name')} value={f.store_name} onChange={set('store_name')} />
          </div>
          <div className="two">
            <div className="field">
              <label htmlFor="bfield">{t('Business field')}</label>
              <select id="bfield" className="input" value={groupOf(f.business_type).en}
                onChange={(e) => setF({ ...f, business_type: BUSINESS_GROUPS.find((g) => g.en === e.target.value)!.items[0].en })}>
                {BUSINESS_GROUPS.map((g) => <option key={g.en} value={g.en}>{lang === 'ar' ? g.ar : g.en}</option>)}
              </select>
            </div>
            <div className="field">
              <label htmlFor="btype">{t('Specialisation')}</label>
              <select id="btype" className="input" value={f.business_type} onChange={set('business_type')}>
                {groupOf(f.business_type).items.map((x) => <option key={x.en} value={x.en}>{lang === 'ar' ? x.ar : x.en}</option>)}
              </select>
            </div>
          </div>
          <div className="two">
            <Input id="phone" label={t('Phone')} type="tel" value={f.phone} onChange={set('phone')} autoComplete="tel" />
            <Input id="email" label={t('Email')} type="email" value={f.email} onChange={set('email')} autoComplete="email" />
          </div>
          <div className="two">
            <Input id="pw" label={t('Password')} type="password" value={f.password} onChange={set('password')} autoComplete="new-password" />
            <Input id="pw2" label={t('Confirm password')} type="password" value={f.confirm} onChange={set('confirm')} autoComplete="new-password" />
          </div>
          <div className="field">
            <span className="caption">{t('Plan')}</span>
            <div className="plans">
              {PLANS.map(([name, price]) => (
                <button key={name} type="button" className="plan" aria-pressed={f.plan === name} onClick={() => setF({ ...f, plan: name })}>
                  <b>{name}</b>
                  <div className="muted small">{price ? `${lang === 'ar' ? `${price.toLocaleString('ar-EG')} ج.م` : `EGP ${price.toLocaleString('en-US')}`} / ${t('month')}` : t('Free')}</div>
                </button>
              ))}
            </div>
          </div>
          {error && <div className="form-error" role="alert">{error}</div>}
          <Button type="submit" variant="primary" block disabled={busy}>{busy ? t('Loading…') : t('Create account')}</Button>
          <p className="muted" style={{ textAlign: 'center' }}>
            {t('Already have an account?')} <Link to="/login">{t('Log in')}</Link>
          </p>
        </form>
      </div>
    </div>
  );
}
