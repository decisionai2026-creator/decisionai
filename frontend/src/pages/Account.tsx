// Forgot password and Reset password (designed with the Login screen, Figma 3:21)
import { useState, type FormEvent } from 'react';
import { Button, Input } from '../components/ui';
import { api, ApiError } from '../lib/api';
import { useI18n } from '../lib/i18n';
import { Link, navigate, useRoute } from '../lib/router';
import { Brand, LangSwitch } from './Auth';

export function ForgotPasswordPage() {
  const { t } = useI18n();
  const [email, setEmail] = useState('');
  const [sent, setSent] = useState(false);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await api.post('/api/auth/forgot-password', { email: email.trim() });
      setSent(true);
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
            <h1>{t('Forgot your password?')}</h1>
            <p className="muted">{t('Enter the email you use for Decisionai. We will send you a link to choose a new password.')}</p>
          </div>
          {sent ? (
            <div className="alert alert-info" role="status">
              <b>{t('Check your email.')}</b> {t('If an account uses {email}, a reset link is on its way. It works for one hour.', { email: email.trim() })}
            </div>
          ) : (
            <>
              <Input id="email" label={t('Email')} type="email" autoComplete="username" placeholder={t('Enter your email')}
                value={email} onChange={(e) => setEmail(e.target.value)} required />
              {error && <div className="form-error" role="alert">{error}</div>}
              <Button type="submit" variant="primary" block disabled={busy || email.trim().length < 5}>{busy ? t('Loading…') : t('Send reset link')}</Button>
            </>
          )}
          <p className="muted" style={{ textAlign: 'center' }}><Link to="/login">{t('Back to log in')}</Link></p>
        </form>
      </div>
    </div>
  );
}

export function ResetPasswordPage() {
  const { t } = useI18n();
  const { query } = useRoute();
  const token = query.get('token') ?? '';
  const [pw, setPw] = useState('');
  const [pw2, setPw2] = useState('');
  const [error, setError] = useState('');
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const strong = pw.length >= 8;
  async function submit(e: FormEvent) {
    e.preventDefault();
    if (pw !== pw2) { setError(t('Passwords do not match.')); return; }
    setBusy(true);
    setError('');
    try {
      await api.post('/api/auth/reset-password', { token, password: pw });
      setDone(true);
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
            <h1>{t('Choose a new password')}</h1>
            <p className="muted">{t('Use at least 8 characters. You will be logged out on other devices.')}</p>
          </div>
          {!token && <div className="alert alert-critical" role="alert">{t('This reset link is not complete. Open the link from the email again.')}</div>}
          {done ? (
            <>
              <div className="alert alert-info" role="status"><b>{t('Your password has been changed.')}</b> {t('You can log in now.')}</div>
              <Button variant="primary" block onClick={() => navigate('/login')}>{t('Log in')}</Button>
            </>
          ) : (
            <>
              <Input id="pw" label={t('New password')} type="password" autoComplete="new-password" value={pw} onChange={(e) => setPw(e.target.value)} />
              <div className={`small ${pw && !strong ? 'crit' : 'muted'}`}>{t('At least 8 characters')}</div>
              <Input id="pw2" label={t('Confirm password')} type="password" autoComplete="new-password" value={pw2} onChange={(e) => setPw2(e.target.value)} />
              {error && <div className="form-error" role="alert">{error}</div>}
              <Button type="submit" variant="primary" block disabled={busy || !token || !strong || !pw2}>{busy ? t('Loading…') : t('Save new password')}</Button>
            </>
          )}
          <p className="muted" style={{ textAlign: 'center' }}><Link to="/login">{t('Back to log in')}</Link></p>
        </form>
      </div>
    </div>
  );
}
