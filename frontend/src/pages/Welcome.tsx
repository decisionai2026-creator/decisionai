// Welcome page: the first thing a visitor sees, before Log in and Sign up.
// A short animated story: the shop's sales go in, a weekly plan comes out.
import { useEffect, useState } from 'react';
import { Logo } from '../components/Layout';
import { Count, Reveal, reducedMotion } from '../components/motion';
import { egp, pct } from '../lib/format';
import { useI18n } from '../lib/i18n';
import { Link } from '../lib/router';
import { useTheme } from '../lib/theme';

const ACTIONS = [
  { tone: 'critical', en: 'Order 24 boxes of notebooks before Thursday', ar: 'اطلب 24 كرتونة كشاكيل قبل الخميس' },
  { tone: 'warning', en: 'Ramadan is in 12 days: stock up on dates and lanterns', ar: 'رمضان بعد 12 يوم: زوّد البلح والفوانيس' },
  { tone: 'info', en: '3 good customers stopped buying: send them a WhatsApp', ar: '3 عملاء كويسين بطّلوا يشتروا: ابعتلهم واتساب' },
];

const FEATURES = [
  { icon: 'M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3', title: 'Add any file or photo',
    text: 'An Excel sheet from your cash register, a PDF report or a photo of your sales notebook. The AI reads and cleans it.' },
  { icon: 'M3 17l5-5 4 3 8-8M15 7h5v5', title: 'Know what will sell',
    text: 'Sales expected for the next 13 weeks, with Ramadan, Eid and back to school already counted in.' },
  { icon: 'M21 8l-9-5-9 5 9 5 9-5zM3 8v8l9 5 9-5V8', title: 'Clear weekly actions',
    text: 'What to order and how much, what to discount, and which customers to call, with the reason for each.' },
  { icon: 'M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z', title: 'Ask in Arabic or English',
    text: 'Ask “what sold best this month?” and get an answer from your own numbers.' },
];

const STEPS = [
  ['Add your sales', 'Upload a file or take a photo. It takes a minute.'],
  ['See your plan', 'Decisionai forecasts your sales and makes this week’s list.'],
  ['Act and grow', 'Order the right stock, clear slow items and keep your best customers.'],
];

const PLANS = [['Free', 0], ['Basic', 499], ['Pro', 999], ['Business', 1999]] as const;

function Preview() {
  const { t, lang } = useI18n();
  const [shown, setShown] = useState(reducedMotion() ? ACTIONS.length : 0);
  useEffect(() => {
    if (shown >= ACTIONS.length) return;
    const id = setTimeout(() => setShown((n) => n + 1), shown === 0 ? 1300 : 700);
    return () => clearTimeout(id);
  }, [shown]);
  return (
    <div className="wl-preview" aria-hidden="true">
      <div className="wl-preview-top"><span /><span /><span /></div>
      <div className="wl-kpis">
        <div><small>{t('Sales this month')}</small><b><Count value={13663829} format={(v) => egp(v, lang)} duration={1400} /></b></div>
        <div><small>{t('Growth')}</small><b className="up"><Count value={25.9} format={(v) => pct(v, true)} duration={1400} /></b></div>
      </div>
      <svg className="wl-chart" viewBox="0 0 300 90" preserveAspectRatio="none">
        <path className="wl-area" d="M0 78 L40 70 L80 74 L120 55 L160 60 L200 38 L240 44 L300 14 L300 90 L0 90 Z" />
        <path className="wl-line" d="M0 78 L40 70 L80 74 L120 55 L160 60 L200 38 L240 44 L300 14" />
        <path className="wl-forecast" d="M240 44 L300 14" />
        <circle className="wl-dot" cx="300" cy="14" r="4" />
      </svg>
      <ul className="wl-actions">
        {ACTIONS.slice(0, shown).map((a) => (
          <li key={a.en} className={`wl-action tone-${a.tone}`}>{lang === 'ar' ? a.ar : a.en}</li>
        ))}
      </ul>
    </div>
  );
}

export function WelcomePage() {
  const { t, lang, setLang } = useI18n();
  const { theme } = useTheme();
  return (
    <div className={`welcome theme-${theme}`}>
      <div className="wl-bg" aria-hidden="true"><i /><i /><i /></div>
      <header className="wl-top">
        <span className="wl-brand"><Logo size={34} /><b>Decisionai</b></span>
        <span className="wl-top-actions">
          <button type="button" className="btn btn-small" onClick={() => setLang(lang === 'en' ? 'ar' : 'en')}>{lang === 'en' ? 'العربية' : 'English'}</button>
          <Link to="/login" className="btn btn-small">{t('Log in')}</Link>
        </span>
      </header>

      <section className="wl-hero">
        <div className="wl-hero-text">
          <span className="wl-badge">{t('AI for Egyptian shops and online sellers')}</span>
          <h1>
            <span className="wl-line1">{t('Know what to buy,')}</span>
            <span className="wl-line2"><span className="wl-mark">{t('what to sell, and when.')}</span></span>
          </h1>
          <p className="wl-lead">{t('Decisionai turns your sales into a clear plan every week: what to restock, what to discount and who to call. In Arabic or English, with no technical skills.')}</p>
          <div className="wl-cta">
            <Link to="/signup" className="btn btn-primary wl-big">{t('Start free')}</Link>
            <Link to="/login" className="btn wl-big">{t('Log in')}</Link>
          </div>
          <p className="wl-small">{t('Free plan · no card needed · set up in 3 minutes')}</p>
        </div>
        <Preview />
      </section>

      <section className="wl-section">
        <Reveal><h2>{t('From data to decisions')}</h2></Reveal>
        <div className="wl-features">
          {FEATURES.map((f, i) => (
            <Reveal key={f.title} delay={i * 110} className="wl-feature">
              <span className="wl-icon"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={f.icon} /></svg></span>
              <h3>{t(f.title)}</h3>
              <p>{t(f.text)}</p>
            </Reveal>
          ))}
        </div>
      </section>

      <section className="wl-section">
        <Reveal><h2>{t('How it works')}</h2></Reveal>
        <ol className="wl-steps">
          {STEPS.map(([title, text], i) => (
            <Reveal key={title} delay={i * 140} className="wl-step">
              <span className="wl-num">{i + 1}</span>
              <h3>{t(title)}</h3>
              <p>{t(text)}</p>
            </Reveal>
          ))}
        </ol>
      </section>

      <section className="wl-section">
        <Reveal><h2>{t('Simple plans')}</h2></Reveal>
        <div className="wl-plans">
          {PLANS.map(([name, price], i) => (
            <Reveal key={name} delay={i * 90} className={`wl-plan${name === 'Pro' ? ' best' : ''}`}>
              {name === 'Pro' && <span className="wl-popular">{t('Most popular')}</span>}
              <b>{t(name)}</b>
              <span className="wl-price">{price ? egp(price, lang, false) : t('Free')}</span>
              <small>{price ? t('per month') : t('No card or payment needed')}</small>
            </Reveal>
          ))}
        </div>
        <Reveal className="wl-final">
          <Link to="/signup" className="btn btn-primary wl-big">{t('Start free')}</Link>
        </Reveal>
      </section>

      <footer className="wl-foot">© 2026 Decisionai · {t('From data to decisions')}</footer>
    </div>
  );
}
