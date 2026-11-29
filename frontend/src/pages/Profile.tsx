// Profile: name, phone (for WhatsApp alerts), photo and password.
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { Avatar } from '../components/Avatar';
import { Button, Card, Input, PageHeader, Pill, Toast } from '../components/ui';
import { api, ApiError } from '../lib/api';
import { useAuth } from '../lib/auth';
import { day } from '../lib/format';
import { useI18n } from '../lib/i18n';
import type { Profile } from '../lib/types';
import { useApi } from '../lib/useApi';

/** Crops the chosen image to a square and shrinks it to 256 px, so the photo stays well under the 300 KB limit. */
function toAvatar(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => {
      const size = Math.min(img.width, img.height);
      const c = document.createElement('canvas');
      c.width = c.height = 256;
      c.getContext('2d')!.drawImage(img, (img.width - size) / 2, (img.height - size) / 2, size, size, 0, 0, 256, 256);
      URL.revokeObjectURL(img.src);
      resolve(c.toDataURL('image/jpeg', 0.85));
    };
    img.onerror = () => reject(new Error('bad image'));
    img.src = URL.createObjectURL(file);
  });
}

export function ProfilePage() {
  const { t, lang } = useI18n();
  const { refresh, replaceToken } = useAuth();
  const { data, error, loading, reload } = useApi<Profile>('/api/profile');
  const [name, setName] = useState('');
  const [phone, setPhone] = useState('');
  const [toast, setToast] = useState<string | null>(null);
  const [pw, setPw] = useState({ current: '', next: '', confirm: '' });
  const [pwError, setPwError] = useState('');
  const file = useRef<HTMLInputElement>(null);
  useEffect(() => { if (data) { setName(data.name); setPhone(data.phone); } }, [data]);
  if (loading && !data) return <LoadingState />;
  if (error) return <ErrorState status={error.status} message={error.message} onRetry={reload} />;
  if (!data) return null;
  const fail = (e: unknown) => setToast(e instanceof ApiError ? e.message : t('Something went wrong.'));

  async function save(body: Record<string, string>) {
    try {
      await api.put('/api/profile', body);
      await refresh();
      reload();
      setToast(t('Saved.'));
    } catch (e) { fail(e); }
  }
  async function pickPhoto(f: File | undefined) {
    if (!f) return;
    try { await save({ avatar: await toAvatar(f) }); } catch { setToast(t('The photo must be a PNG, JPG or WebP image.')); }
  }
  async function changePassword(e: FormEvent) {
    e.preventDefault();
    if (pw.next !== pw.confirm) { setPwError(t('Passwords do not match.')); return; }
    setPwError('');
    try {
      const r = await api.post<{ token: string }>('/api/profile/password', { current_password: pw.current, new_password: pw.next });
      replaceToken(r.token);
      setPw({ current: '', next: '', confirm: '' });
      setToast(t('Password changed. Other devices have been logged out.'));
    } catch (err) { setPwError(err instanceof ApiError ? err.message : t('Something went wrong.')); }
  }

  return (
    <>
      <PageHeader title={t('Profile')} subtitle={t('Your details, photo and password')} />
      <div className="split-even">
        <Card title={t('Your details')}>
          <div className="profile-head">
            <Avatar name={data.name} src={data.avatar} size={72} />
            <div>
              <div className="strong" style={{ fontSize: 18 }}>{data.name}</div>
              <div className="muted small">{data.email}</div>
              <div style={{ marginTop: 6, display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                <Pill tone="info">{t(data.role)}</Pill><Pill tone="neutral">{data.store_name}</Pill>
              </div>
            </div>
          </div>
          <div className="actions-row" style={{ marginBottom: 8 }}>
            <Button size="small" onClick={() => file.current?.click()}>{data.avatar ? t('Change photo') : t('Add photo')}</Button>
            {data.avatar && <Button size="small" onClick={() => save({ avatar: '' })}>{t('Remove photo')}</Button>}
            <input ref={file} type="file" accept="image/png,image/jpeg,image/webp" hidden
              onChange={(e) => { void pickPhoto(e.target.files?.[0]); e.target.value = ''; }} />
          </div>
          <form onSubmit={(e) => { e.preventDefault(); void save({ name: name.trim(), phone: phone.trim() }); }}
            style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <Input id="p-name" label={t('Full name')} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" />
            <Input id="p-email" label={t('Email')} value={data.email} disabled />
            <Input id="p-phone" label={t('Mobile number (for WhatsApp alerts)')} type="tel" placeholder="010 1234 5678"
              value={phone} onChange={(e) => setPhone(e.target.value)} autoComplete="tel" />
            <p className="muted small">
              {data.member_since && t('Member since {date}', { date: day(data.member_since, lang, { year: true }) })}
            </p>
            <div><Button type="submit" variant="primary" disabled={name.trim().length < 2}>{t('Save changes')}</Button></div>
          </form>
        </Card>
        <Card title={t('Change password')}>
          <form onSubmit={changePassword} style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
            <Input id="pw-cur" label={t('Current password')} type="password" autoComplete="current-password"
              value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} />
            <Input id="pw-new" label={t('New password')} type="password" autoComplete="new-password"
              value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} />
            <div className={`small ${pw.next && pw.next.length < 8 ? 'crit' : 'muted'}`}>{t('At least 8 characters')}</div>
            <Input id="pw-new2" label={t('Confirm password')} type="password" autoComplete="new-password"
              value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} />
            {pwError && <div className="form-error" role="alert">{pwError}</div>}
            <p className="muted small">{t('Changing your password logs you out on other devices.')}</p>
            <div><Button type="submit" variant="primary" disabled={!pw.current || pw.next.length < 8 || !pw.confirm}>{t('Change password')}</Button></div>
          </form>
        </Card>
      </div>
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
