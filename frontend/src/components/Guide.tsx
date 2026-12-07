// First-time voice guide: a one-minute tour that points at each part of the app and explains it in simple
// Egyptian Arabic or English, with voice. It starts on the first login and can be replayed from "Guide".
//
// Voice: if the team has recorded the lines (public/guide/<lang>/<step>.mp3, listed in public/guide/manifest.json)
// those recordings play; otherwise the device's own text-to-speech voice reads the text. Nothing needs a key.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react';
import { api, DEMO } from '../lib/api';
import { useAuth } from '../lib/auth';
import { useI18n } from '../lib/i18n';
import { navigate } from '../lib/router';
import { Button } from './ui';

type Lang = 'en' | 'ar';
interface Step { target: string | null; icon: string; title: Record<Lang, string>; text: Record<Lang, string> }

export const GUIDE_STEPS: Step[] = [
  { target: null, icon: '👋',
    title: { en: 'Welcome to Decisionai', ar: 'أهلاً بيك في Decisionai' },
    text: { en: "Hi, and welcome to Decisionai! I'm your shop assistant. Give me one minute, and I'll show you how to know exactly what to buy, what to sell, and when.",
            ar: 'أهلاً بيك! أنا مساعد محلّك. في دقيقة واحدة هوريك إزاي Decisionai بيساعدك تعرف تشتري إيه، وتبيع إيه، وإمتى.' } },
  { target: 'upload', icon: '📄',
    title: { en: '1. Add your sales', ar: '١. ضيف مبيعاتك' },
    text: { en: "Let's start here. Drop in the Excel file from your cash register, or just snap a photo of your sales notebook. We'll tidy it all up for you.",
            ar: 'ابدأ من هنا. ارفع ملف الإكسل من الكاشير، أو صوّر صفحة من دفتر المبيعات. وإحنا هننضّفه ونرتّبه لك.' } },
  { target: 'overview', icon: '🏠',
    title: { en: '2. Your shop at a glance', ar: '٢. محلّك في نظرة' },
    text: { en: "This is your home page: a quick look at how your shop is doing this week, and what needs you today.",
            ar: 'دي الصفحة الرئيسية. بتوريك المحل ماشي إزاي الأسبوع ده، وإيه اللي محتاج تاخد بالك منه.' } },
  { target: 'inventory', icon: '📦',
    title: { en: '3. What to order and what to discount', ar: '٣. تطلب إيه وتعمل خصم على إيه' },
    text: { en: "Every week, we'll tell you what to order, how much, and what to put on sale. No more empty shelves, and no more stock gathering dust.",
            ar: 'كل أسبوع هنقولك تطلب إيه وكام، وتعمل خصم على إيه، عشان البضاعة ما تخلصش منك، وما تفضلش عندك بضاعة مش بتتباع.' } },
  { target: 'forecasts', icon: '📈',
    title: { en: '4. Expected sales', ar: '٤. المبيعات المتوقعة' },
    text: { en: "Wondering about next month? Here are the sales we expect, with Ramadan, Eid and back to school already counted in.",
            ar: 'هنا هتشوف المبيعات المتوقعة في الأسابيع الجاية، ومعاها المواسم زي رمضان والعيد ودخول المدارس.' } },
  { target: 'customers', icon: '👥',
    title: { en: '5. Your customers', ar: '٥. عملاءك' },
    text: { en: "Meet your customers! We sort them into groups, so you know who your best customers are, and who deserves a call back.",
            ar: 'بنقسّم عملاءك لمجموعات، عشان تعرف مين أحسن عملائك، ومين محتاج تكلّمه تاني.' } },
  { target: 'assistant', icon: '💬',
    title: { en: '6. Ask anything', ar: '٦. اسأل أي سؤال' },
    text: { en: "Got a question? Just ask, in Arabic or English. Try this one: what sold best this month?",
            ar: 'عندك سؤال؟ اسأل المساعد بالعربي أو بالإنجليزي. مثلاً: إيه أكتر حاجة اتباعت الشهر ده؟' } },
  { target: 'notifications', icon: '🔔',
    title: { en: '7. Alerts', ar: '٧. التنبيهات' },
    text: { en: "Switch on WhatsApp or email alerts, and we'll give you a shout whenever something needs you.",
            ar: 'شغّل التنبيهات على الواتساب أو الإيميل، وهنبلّغك لما يكون فيه حاجة محتاجاك.' } },
  { target: 'guide', icon: '✅',
    title: { en: "You're ready", ar: 'كده إنت جاهز' },
    text: { en: "And that's it! You can replay this guide any time from the Guide button. Ready? Let's add your first file.",
            ar: 'خلاص كده! تقدر تشوف الشرح ده تاني في أي وقت من زرار الشرح. يلا نبدأ ونضيف أول ملف.' } },
];

const LOCAL_KEY = 'decisionai.guide_done';
const BASE = (import.meta.env.BASE_URL || '/').replace(/\/?$/, '/');

export function guideSeen(user: { id: number; preferences?: { guide_done?: boolean } } | null): boolean {
  if (!user) return true;
  if (user.preferences?.guide_done) return true;
  try { return localStorage.getItem(`${LOCAL_KEY}.${user.id}`) === '1' || localStorage.getItem('decisionai.guide_off') === '1'; } catch { return false; }
}

/** Picks the most natural device voice: Egyptian Arabic and "Natural"/"Online"/neural voices first.
 *  Microsoft Edge offers Microsoft Salma and Shakir (Arabic, Egypt) and natural English voices for free. */
function pickVoice(lang: Lang): SpeechSynthesisVoice | null {
  if (typeof window === 'undefined' || !('speechSynthesis' in window)) return null;
  const voices = window.speechSynthesis.getVoices();
  const natural = (v: SpeechSynthesisVoice) => /natural|online|neural|premium|enhanced|wavenet/i.test(v.name);
  const score = (v: SpeechSynthesisVoice) => {
    const l = v.lang.replace('_', '-').toLowerCase();
    if (lang === 'ar' ? !l.startsWith('ar') : !l.startsWith('en')) return -1;
    let n = natural(v) ? 100 : 0;
    if (lang === 'ar') n += l === 'ar-eg' ? 50 : l === 'ar-sa' ? 10 : 5;
    else n += l === 'en-us' || l === 'en-gb' ? 20 : 5;
    if (/google/i.test(v.name)) n += 30;            // Chrome's Google voices sound better than the old system ones
    if (/salma|shakir|ava|andrew|emma|jenny|sonia|samantha/i.test(v.name)) n += 15;
    return n;
  };
  const best = voices.map((v) => [score(v), v] as const).filter(([n]) => n >= 0).sort((a, b) => b[0] - a[0])[0];
  return best ? best[1] : null;
}

export function Guide({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { lang } = useI18n();
  const L: Lang = lang === 'ar' ? 'ar' : 'en';
  const { user, refresh } = useAuth();
  const [i, setI] = useState(0);
  const [started, setStarted] = useState(false);       // browsers only allow sound after a click
  const [voiceOn, setVoiceOn] = useState(true);
  const [noVoice, setNoVoice] = useState(false);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const [recorded, setRecorded] = useState<{ ar?: number[]; en?: number[]; credit?: string }>({});
  const audio = useRef<HTMLAudioElement | null>(null);
  const card = useRef<HTMLDivElement>(null);
  const step = GUIDE_STEPS[i];
  const last = i === GUIDE_STEPS.length - 1;

  useEffect(() => {
    if (!open) return;
    setI(0); setStarted(false);
    fetch(`${BASE}guide/manifest.json`).then((r) => (r.ok ? r.json() : {})).then(setRecorded).catch(() => setRecorded({}));
    if ('speechSynthesis' in window) window.speechSynthesis.getVoices();   // starts loading the voice list
  }, [open]);

  const stop = useCallback(() => {
    audio.current?.pause();
    if ('speechSynthesis' in window) window.speechSynthesis.cancel();
  }, []);

  const speak = useCallback((n: number) => {
    stop();
    if (!voiceOn) return;
    const s = GUIDE_STEPS[n];
    if (recorded[L]?.includes(n + 1)) {                 // the team's own recording
      audio.current = new Audio(`${BASE}guide/${L}/${n + 1}.mp3`);
      audio.current.play().catch(() => undefined);
      return;
    }
    if (!('speechSynthesis' in window)) { setNoVoice(true); return; }
    const u = new SpeechSynthesisUtterance(s.text[L].replace(/Decisionai/g, 'Decision A I'));   // said as "Decision A.I."
    const v = pickVoice(L);
    if (v) u.voice = v;
    u.lang = v?.lang ?? (L === 'ar' ? 'ar-EG' : 'en-GB');
    u.rate = L === 'ar' ? 0.92 : 0.97;
    u.pitch = 1;
    setNoVoice(!v);
    window.speechSynthesis.speak(u);
  }, [L, recorded, stop, voiceOn]);

  // Speak each step when it appears (after the first click).
  useEffect(() => { if (open && started) speak(i); }, [open, started, i, speak]);
  useEffect(() => () => stop(), [stop]);

  // Spotlight the part of the screen this step is about.
  useLayoutEffect(() => {
    if (!open) return;
    const find = () => {
      const el = step.target ? document.querySelector<HTMLElement>(`[data-guide="${step.target}"]`) : null;
      const r = el?.getBoundingClientRect();
      const visible = r && r.width > 0 && r.height > 0 && r.right > 0 && r.left < window.innerWidth && r.bottom > 0 && r.top < window.innerHeight;
      setRect(visible ? r : null);                      // on phones the menu is hidden: the card shows alone
    };
    find();
    window.addEventListener('resize', find);
    return () => window.removeEventListener('resize', find);
  }, [open, step]);

  useEffect(() => { if (open) card.current?.focus(); }, [open, i]);

  const finish = useCallback(async (goUpload: boolean) => {
    stop();
    try { if (user) localStorage.setItem(`${LOCAL_KEY}.${user.id}`, '1'); } catch { /* private mode */ }
    onClose();
    if (goUpload) navigate('/upload');
    if (!DEMO && user && !user.preferences?.guide_done) {
      try { await api.put('/api/profile', { guide_done: true }); await refresh(); } catch { /* remembered on this device anyway */ }
    }
  }, [onClose, refresh, stop, user]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') void finish(false);
      const fwd = L === 'ar' ? 'ArrowLeft' : 'ArrowRight';
      const back = L === 'ar' ? 'ArrowRight' : 'ArrowLeft';
      if (started && e.key === fwd && !last) setI((n) => n + 1);
      if (started && e.key === back && i > 0) setI((n) => n - 1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, finish, L, started, last, i]);

  if (!open) return null;
  const t = (en: string, ar: string) => (L === 'ar' ? ar : en);
  const pad = 6;
  const spot = rect && { top: rect.top - pad, left: rect.left - pad, width: rect.width + pad * 2, height: rect.height + pad * 2 };
  // Card beside the highlighted item on wide screens; centred otherwise.
  const wide = typeof window !== 'undefined' && window.innerWidth > 900;
  const cardStyle: CSSProperties = spot && wide
    ? { top: Math.min(Math.max(16, spot.top - 20), window.innerHeight - 340),
        ...(L === 'ar' ? { right: window.innerWidth - spot.left + 18 } : { left: spot.left + spot.width + 18 }) }
    : {};

  return (
    <div className="guide" role="dialog" aria-modal="true" aria-labelledby="guide-title" dir={L === 'ar' ? 'rtl' : 'ltr'}>
      {spot ? <div className="guide-spot" style={spot} /> : <div className="guide-dim" />}
      <div ref={card} tabIndex={-1} className={`guide-card${spot && wide ? ' beside' : ''}`} style={cardStyle}>
        <div className="guide-head">
          <span className="guide-icon" aria-hidden="true">{step.icon}</span>
          <h2 id="guide-title">{step.title[L]}</h2>
        </div>
        <p className="guide-text" aria-live="polite">{step.text[L]}</p>
        {!started ? (
          <div className="guide-actions">
            <Button onClick={() => void finish(false)}>{t('Skip', 'تخطّي')}</Button>
            <Button variant="primary" onClick={() => setStarted(true)}>🔊 {t('Start the guide', 'ابدأ الشرح')}</Button>
          </div>
        ) : (
          <>
            <div className="guide-dots" aria-label={t(`Step ${i + 1} of ${GUIDE_STEPS.length}`, `خطوة ${i + 1} من ${GUIDE_STEPS.length}`)}>
              {GUIDE_STEPS.map((_, n) => <span key={n} className={n === i ? 'on' : n < i ? 'done' : ''} />)}
            </div>
            {noVoice && voiceOn && <p className="muted small">{t('This device has no voice for English. Read the text, or install a voice in your system settings.', 'الجهاز ده مفيهوش صوت عربي. اقرا الكلام، أو نزّل صوت عربي من إعدادات الجهاز.')}</p>}
            <div className="guide-actions">
              <span style={{ display: 'flex', gap: 6 }}>
                <Button size="small" onClick={() => { const on = !voiceOn; setVoiceOn(on); if (!on) stop(); }} aria-pressed={!voiceOn}>
                  {voiceOn ? '🔇 ' + t('Mute', 'كتم الصوت') : '🔊 ' + t('Voice on', 'شغّل الصوت')}
                </Button>
                {voiceOn && <Button size="small" onClick={() => speak(i)}>↻ {t('Repeat', 'كرّر')}</Button>}
              </span>
              <span style={{ display: 'flex', gap: 6 }}>
                {i > 0 && <Button onClick={() => setI(i - 1)}>{t('Back', 'رجوع')}</Button>}
                {last
                  ? <Button variant="primary" onClick={() => void finish(true)}>{t('Add my first file', 'ضيف أول ملف')}</Button>
                  : <Button variant="primary" onClick={() => setI(i + 1)}>{t('Next', 'التالي')}</Button>}
              </span>
            </div>
            {recorded.credit && voiceOn && recorded[L]?.includes(i + 1) && <p className="guide-credit">{recorded.credit}</p>}
            {!last && <button type="button" className="guide-skip" onClick={() => void finish(false)}>{t('Skip the guide', 'تخطّي الشرح')}</button>}
            {last && <button type="button" className="guide-skip" onClick={() => void finish(false)}>{t('Close', 'إغلاق')}</button>}
          </>
        )}
      </div>
    </div>
  );
}
