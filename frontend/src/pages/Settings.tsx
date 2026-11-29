// Figma: Settings (8:381)
import { useEffect, useState } from 'react';
import { ErrorState, LoadingState } from '../components/Layout';
import { Button, Card, Input, PageHeader, Tabs, Toast, Toggle } from '../components/ui';
import { api, ApiError } from '../lib/api';
import { can, useAuth } from '../lib/auth';
import { useI18n, type Lang } from '../lib/i18n';
import { useTheme } from '../lib/theme';
import type { Channels, SettingsData } from '../lib/types';
import { Link } from '../lib/router';
import { useApi } from '../lib/useApi';

const NOTES: [string, string][] = [
  ['urgent_restock', 'Urgent restock alerts'], ['weekly_plan', 'Weekly purchase plan'],
  ['high_value', 'High-value customer alerts'], ['seasons', 'Season reminders (Ramadan, Eid, school)'],
];
const CHANNELS: ['email' | 'whatsapp', string][] = [['email', 'Email'], ['whatsapp', 'WhatsApp']];

export function SettingsPage() {
  const { t, lang, setLang } = useI18n();
  const { theme, setTheme } = useTheme();
  const { user } = useAuth();
  const { data, error, loading, reload } = useApi<SettingsData>('/api/settings');
  const [store, setStore] = useState<SettingsData['store'] | null>(null);
  const [notes, setNotes] = useState<Record<string, boolean>>({});
  const [channels, setChannels] = useState<Channels>({ email: true, whatsapp: false });
  const [toast, setToast] = useState<string | null>(null);
  useEffect(() => { if (data) { setStore(data.store); setNotes(data.preferences.notifications ?? {}); setChannels(data.preferences.channels ?? { email: true, whatsapp: false }); } }, [data]);
  if (loading && !data) return <LoadingState />;
  if (error) return <ErrorState status={error.status} message={error.message} onRetry={reload} />;
  if (!data || !store) return null;
  const editable = can.editStore(user);

  const savePrefs = (body: Record<string, unknown>) => api.put('/api/settings/preferences', body).catch(() => {});
  const changeLang = (l: Lang) => { setLang(l); void savePrefs({ language: l }); };
  const changeTheme = (dark: boolean) => { setTheme(dark ? 'dark' : 'light'); void savePrefs({ theme: dark ? 'dark' : 'light' }); };
  const changeNote = (k: string, v: boolean) => { const n = { ...notes, [k]: v }; setNotes(n); void savePrefs({ notifications: n }); };
  const changeChannel = (k: 'email' | 'whatsapp', v: boolean) => { const c = { ...channels, [k]: v }; setChannels(c); void savePrefs({ channels: c }); };
  async function saveStore() {
    try {
      const { plan: _p, ...body } = store!;
      await api.put('/api/settings/store', body);
      setToast(t('Saved.'));
    } catch (e) {
      setToast(e instanceof ApiError ? e.message : t('Something went wrong.'));
    }
  }
  const set = (k: keyof SettingsData['store']) => (e: { target: { value: string } }) => setStore({ ...store, [k]: e.target.value });

  return (
    <>
      <PageHeader title={t('Settings')} subtitle={t('Store, language, appearance and notifications')}
        actions={editable ? <Button variant="primary" onClick={saveStore}>{t('Save changes')}</Button> : undefined} />
      <div className="split-even">
        <Card title={t('Store')}>
          <fieldset disabled={!editable} style={{ border: 0, padding: 0, margin: 0, display: 'flex', flexDirection: 'column', gap: 14 }}>
            <Input id="s-name" label={t('Store name')} value={store.name} onChange={set('name')} />
            <div className="two">
              <Input id="s-type" label={t('Business type')} value={store.business_type} onChange={set('business_type')} />
              <Input id="s-city" label={t('City')} value={store.city} onChange={set('city')} />
            </div>
            <div className="two">
              <Input id="s-phone" label={t('Phone')} value={store.phone} onChange={set('phone')} />
              <Input id="s-cur" label={t('Currency')} value={store.currency} onChange={set('currency')} />
            </div>
            <div className="field">
              <label htmlFor="s-week">{t('Week ends on')}</label>
              <select id="s-week" className="input" value={store.week_ends_on} onChange={set('week_ends_on')}>
                {['Thursday', 'Friday', 'Saturday', 'Sunday'].map((d) => <option key={d}>{d}</option>)}
              </select>
            </div>
          </fieldset>
          <div className="setting-row" style={{ marginTop: 8 }}>
            <span>{t('Plan')}: <b>{store.plan}</b></span>
            {can.billing(user) && <Link to="/billing" className="btn btn-small">{t('Plan and billing')}</Link>}
          </div>
        </Card>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          <Card title={t('Language and appearance')}>
            <div className="setting-row">
              <span>{t('Language')}</span>
              <Tabs label={t('Language')} value={lang} onChange={changeLang} options={[{ value: 'en', label: 'English' }, { value: 'ar', label: 'العربية' }]} />
            </div>
            <div className="setting-row">
              <span>{t('Dark mode')}</span>
              <Toggle label={t('Dark mode')} checked={theme === 'dark'} onChange={changeTheme} />
            </div>
          </Card>
          <Card title={t('Notifications')}>
            {NOTES.map(([k, label]) => (
              <div className="setting-row" key={k}>
                <span>{t(label)}</span>
                <Toggle label={t(label)} checked={notes[k] ?? true} onChange={(v) => changeNote(k, v)} />
              </div>
            ))}
            <h3 className="caption" style={{ marginTop: 12 }}>{t('Send alerts by')}</h3>
            {CHANNELS.map(([k, label]) => (
              <div className="setting-row" key={k}>
                <span>{t(label)}{k === 'whatsapp' && <div className="muted small">{data.phone ? data.phone : <>{t('Add your mobile number in')} <Link to="/profile">{t('Profile')}</Link></>}</div>}
                  {!data.channels_available[k] && channels[k] && <div className="muted small">{t('Not set up on the server yet: alerts stay in Notifications.')}</div>}</span>
                <Toggle label={t(label)} checked={channels[k]} onChange={(v) => changeChannel(k, v)} />
              </div>
            ))}
          </Card>
        </div>
      </div>
      <Toast message={toast} onClose={() => setToast(null)} />
    </>
  );
}
