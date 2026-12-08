// First-time voice guide: a short tour that walks through every page of the app, points at each part and explains
// it in simple Egyptian Arabic or English, with voice. It starts on the first login and can be replayed from "Guide".
//
// Voice: if the team has recorded the lines (public/guide/<lang>/<step id>.mp3, listed in public/guide/manifest.json)
// those recordings play; otherwise the device's own text-to-speech voice reads the text. Nothing needs a key.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from 'react';
import { api, DEMO } from '../lib/api';
import { useAuth } from '../lib/auth';
import { useI18n } from '../lib/i18n';
import { navigate } from '../lib/router';
import { Button } from './ui';

type Lang = 'en' | 'ar';
// id names the recording (public/guide/<lang>/<id>.mp3); route opens that page behind the guide; target is the
// data-guide name of the part of the screen to point at.
interface Step { id: string; target: string | null; route?: string; icon: string; title: Record<Lang, string>; text: Record<Lang, string> }

export const GUIDE_STEPS: Step[] = [
  { id: 'welcome', target: null, icon: '👋',
    title: { en: 'Welcome to Decisionai', ar: 'أهلاً بيك في Decisionai' },
    text: { en: "Hi, and welcome to Decisionai! I'm your shop assistant. Give me one minute, and I'll show you how to know exactly what to buy, what to sell, and when.",
            ar: 'أهلاً بيك! أنا مساعد محلّك. في دقيقة واحدة هوريك إزاي Decisionai بيساعدك تعرف تشتري إيه، وتبيع إيه، وإمتى.' } },
  { id: 'upload', target: 'upload', route: '/upload', icon: '📄',
    title: { en: 'Add your sales', ar: 'ضيف مبيعاتك' },
    text: { en: "Let's start here. Drop in the Excel file from your cash register, or just snap a photo of your sales notebook. We'll tidy it all up for you.",
            ar: 'ابدأ من هنا. ارفع ملف الإكسل من الكاشير، أو صوّر صفحة من دفتر المبيعات. وإحنا هننضّفه ونرتّبه لك.' } },
  { id: 'overview', target: 'overview', route: '/overview', icon: '🏠',
    title: { en: 'Your shop at a glance', ar: 'محلّك في نظرة' },
    text: { en: "This is your home page: a quick look at how your shop is doing this week, and what needs you today.",
            ar: 'دي الصفحة الرئيسية. بتوريك المحل ماشي إزاي الأسبوع ده، وإيه اللي محتاج تاخد بالك منه.' } },
  { id: 'health', target: 'health', route: '/overview', icon: '💚',
    title: { en: 'Your health score', ar: 'صحة محلّك' },
    text: { en: "This is your shop's health score, out of 100. It shows what is going well, and the one thing to fix first.",
            ar: 'ده مؤشر صحة محلّك من 100. بيقولك إيه اللي ماشي كويس، وإيه أول حاجة محتاج تصلّحها.' } },
  { id: 'sales', target: 'sales', route: '/sales', icon: '🧾',
    title: { en: 'Your sales', ar: 'مبيعاتك' },
    text: { en: "Here you see what sold, day by day: your best products, your best days, and what came back.",
            ar: 'هنا هَتْشوف مبيعاتك يوم بيوم: أكتر المنتجات اللي بِتِتْباع، وأحسن أيام البيع، والمرتجعات.' } },
  { id: 'reports', target: 'reports', route: '/reports', icon: '🗂️',
    title: { en: 'Weekly, monthly and yearly reports', ar: 'تقارير الأسبوع والشهر والسنة' },
    text: { en: "Need a summary for the week, the month or the year? It's ready here, and you can download it as Excel.",
            ar: 'محتاج ملخص للأسبوع أو الشهر أو السنة؟ هتلاقيه جاهز هنا، وتقدر تنزّله إكسل.' } },
  { id: 'forecasts', target: 'forecasts', route: '/forecasts', icon: '📈',
    title: { en: 'Expected sales', ar: 'المبيعات المتوقعة' },
    text: { en: "Wondering about next month? Here are the sales we expect, with Ramadan, Eid and back to school already counted in.",
            ar: 'هنا هتشوف المبيعات المتوقعة في الأسابيع الجاية، ومعاها المواسم زي رمضان والعيد ودخول المدارس.' } },
  { id: 'inventory', target: 'inventory', route: '/inventory', icon: '📦',
    title: { en: 'What to order and what to discount', ar: 'تطلب إيه وتعمل خصم على إيه' },
    text: { en: "Every week, we'll tell you what to order, how much, and what to put on sale. No more empty shelves, and no more stock gathering dust.",
            ar: 'كل أسبوع هنقولك تطلب إيه وكام، وتعمل خصم على إيه، عشان البضاعة ما تخلصش منك، وما تفضلش عندك بضاعة مش بتتباع.' } },
  { id: 'whatif', target: 'whatif', route: '/whatif', icon: '🎚️',
    title: { en: 'Try before you decide', ar: 'جرّب قبل ما تقرّر' },
    text: { en: "Thinking about a discount or a new price? Try it here first, and see what it does to your sales and profit.",
            ar: 'بتفكر تعمل خصم أو تغيّر سعر؟ جرّبه هنا الأول، وشوف هيعمل إيه في مبيعاتك ومكسبك.' } },
  { id: 'leaks', target: 'leaks', route: '/leaks', icon: '💧',
    title: { en: 'Where money slips away', ar: 'فين فلوسك بتضيع' },
    text: { en: "This page finds money you are losing: selling below cost, big discounts, returns, and stock that does not sell.",
            ar: 'الصفحة دي بتلاقي الفلوس اللي بتضيع منك: بَيْع بأقل من التكلفة، وخصومات كبيرة، ومرتجعات، وبضاعة مش بِتِتْباع.' } },
  { id: 'customers', target: 'customers', route: '/customers', icon: '👥',
    title: { en: 'Your customers', ar: 'عملاءك' },
    text: { en: "Meet your customers! We sort them into groups, so you know who your best customers are, and who deserves a call back.",
            ar: 'بنقسّم عملاءك لمجموعات، عشان تعرف مين أحسن عملائك، ومين محتاج تكلّمه تاني.' } },
  { id: 'credit', target: 'credit', route: '/credit', icon: '📒',
    title: { en: 'Credit book', ar: 'دفتر ليك وعليك' },
    text: { en: "Write down who owes you and who you owe. We remind you when a payment is due, and you can send a polite WhatsApp reminder.",
            ar: 'سجّل مين عليه فلوس ليك، وإنت عليك فلوس لمين. وهنفكّرك بميعاد الدفع، وتقدر تبعت تذكير واتساب.' } },
  { id: 'assistant', target: 'assistant', route: '/assistant', icon: '💬',
    title: { en: 'Ask anything', ar: 'اسأل أي سؤال' },
    text: { en: "Got a question? Just ask, in Arabic or English. Try this one: what sold best this month?",
            ar: 'عندك سؤال؟ اسأل المساعد بالعربي أو بالإنجليزي. مثلاً: إيه أكتر حاجة اتباعت الشهر ده؟' } },
  { id: 'notifications', target: 'notifications', route: '/notifications', icon: '🔔',
    title: { en: 'Alerts', ar: 'التنبيهات' },
    text: { en: "Switch on WhatsApp or email alerts, and we'll give you a shout whenever something needs you.",
            ar: 'شغّل التنبيهات على الواتساب أو الإيميل، وهنبلّغك لما يكون فيه حاجة محتاجاك.' } },
  { id: 'settings', target: 'settings', route: '/settings', icon: '⚙️',
    title: { en: 'Settings', ar: 'الإعدادات' },
    text: { en: "In Settings you change your store details, the language, dark mode, and how alerts reach you.",
            ar: 'من الإعدادات تِغَيَّر بيانات محلّك، واللغة، والوضع الليلي، وإزّاي التنبيهات تِوْصَلَّك.' } },
  { id: 'done', target: 'guide', icon: '✅',
    title: { en: "You're ready", ar: 'كده إنت جاهز' },
    text: { en: "And that's it! You can replay this guide any time from the Guide button. Ready? Let's add your first file.",
            ar: 'خلاص كده! تقدر تشوف الشرح ده تاني في أي وقت من زرار الشرح. يلا نبدأ ونضيف أول ملف.' } },
];

const LOCAL_KEY = 'decisionai.guide_done';
const BASE = (import.meta.env.BASE_URL || '/').replace(/\/?$/, '/');

/** Whether this account has already finished or skipped the guide. The server remembers it for every real account,
 *  so a new account always gets the guide on its first login, even in a browser that saw the guide for another
 *  account (after a database reset a new account can get an old account's id). Only the demo keeps it in the browser. */
export function guideSeen(user: { id: number; email?: string; preferences?: { guide_done?: boolean } } | null): boolean {
  if (!user) return true;
  if (user.preferences?.guide_done) return true;
  try {
    if (localStorage.getItem('decisionai.guide_off') === '1') return true;     // screenshots and tests only
    return DEMO && localStorage.getItem(`${LOCAL_KEY}.${user.id}`) === '1';
  } catch { return false; }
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

interface Spot { top: number; left: number; width: number; height: number }
const CARD_W = 400, GAP = 18, PAD = 6;

/** The first visible element for this step (the side menu on a computer, the bottom bar on a phone). */
function findTarget(name: string | null): HTMLElement | null {
  if (!name) return null;
  const all = Array.from(document.querySelectorAll<HTMLElement>(`[data-guide="${name}"]`));
  return all.find((el) => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && el.offsetParent !== null && r.right > 0 && r.left < window.innerWidth;
  }) ?? null;
}

/** Where the card goes: beside the highlighted part when there is room, else below or above it, else centred. */
function place(spot: Spot | null, rtl: boolean, cardH: number): { style: CSSProperties; where: string } {
  const W = window.innerWidth, H = window.innerHeight;
  if (!spot || W <= 900) return { style: {}, where: 'center' };
  const top = Math.min(Math.max(16, spot.top + spot.height / 2 - cardH / 2), H - cardH - 16);
  const roomEnd = rtl ? spot.left : W - (spot.left + spot.width);
  const roomStart = rtl ? W - (spot.left + spot.width) : spot.left;
  const side = (end: boolean): CSSProperties => {
    const toRight = end !== rtl;            // the card sits to the right of the part
    return toRight ? { top, left: spot.left + spot.width + GAP } : { top, left: spot.left - GAP - CARD_W };
  };
  if (roomEnd >= CARD_W + GAP + 16) return { style: side(true), where: rtl ? 'left' : 'right' };
  if (roomStart >= CARD_W + GAP + 16) return { style: side(false), where: rtl ? 'right' : 'left' };
  const left = Math.min(Math.max(16, spot.left + spot.width / 2 - CARD_W / 2), W - CARD_W - 16);
  if (H - (spot.top + spot.height) >= cardH + GAP + 16) return { style: { top: spot.top + spot.height + GAP, left }, where: 'below' };
  if (spot.top >= cardH + GAP + 16) return { style: { top: spot.top - GAP - cardH, left }, where: 'above' };
  return { style: {}, where: 'center' };
}

function Words({ text, run }: { text: string; run: number }) {
  // each word fades in after the one before, like the guide is speaking it
  return <>{text.split(' ').map((w, n) => <span key={`${run}-${n}`} className="gw" style={{ animationDelay: `${Math.min(n * 28, 1400)}ms` }}>{w} </span>)}</>;
}

function Confetti() {
  const colors = ['var(--brand-gold)', 'var(--accent-default)', 'var(--status-good)', 'var(--status-critical)', 'var(--status-warning)'];
  return (
    <div className="guide-confetti" aria-hidden="true">
      {Array.from({ length: 28 }, (_, n) => (
        <span key={n} style={{ '--x': `${(n * 37) % 100}%`, '--d': `${(n % 7) * 70}ms`, '--r': `${(n * 53) % 360}deg`,
          '--dx': `${((n * 29) % 120) - 60}px`, background: colors[n % colors.length] } as CSSProperties} />
      ))}
    </div>
  );
}

export function Guide({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { lang } = useI18n();
  const L: Lang = lang === 'ar' ? 'ar' : 'en';
  const { user, refresh } = useAuth();
  const [i, setI] = useState(0);
  const [dir, setDir] = useState<'next' | 'back'>('next');
  const [started, setStarted] = useState(false);       // browsers only allow sound after a click
  const [voiceOn, setVoiceOn] = useState(true);
  const [speaking, setSpeaking] = useState(false);
  const [noVoice, setNoVoice] = useState(false);
  const [spot, setSpot] = useState<Spot | null>(null);
  const [cardH, setCardH] = useState(300);
  const [recorded, setRecorded] = useState<{ ar?: (string | number)[]; en?: (string | number)[]; credit?: string }>({});
  const audio = useRef<HTMLAudioElement | null>(null);
  const card = useRef<HTMLDivElement>(null);
  const from = useRef('/overview');
  const step = GUIDE_STEPS[i];
  const last = i === GUIDE_STEPS.length - 1;

  useEffect(() => {
    if (!open) return;
    setI(0); setStarted(false); setDir('next');
    from.current = window.location.hash.replace(/^#/, '') || '/overview';
    fetch(`${BASE}guide/manifest.json`).then((r) => (r.ok ? r.json() : {})).then(setRecorded).catch(() => setRecorded({}));
    if ('speechSynthesis' in window) window.speechSynthesis.getVoices();   // starts loading the voice list
  }, [open]);

  const go = useCallback((n: number) => { setDir(n > i ? 'next' : 'back'); setI(n); }, [i]);

  // Open the page this step talks about, so the tour walks through the app.
  useEffect(() => { if (open && started && step.route) navigate(step.route); }, [open, started, step]);

  const stop = useCallback(() => {
    audio.current?.pause();
    if ('speechSynthesis' in window) window.speechSynthesis.cancel();
    setSpeaking(false);
  }, []);

  const speak = useCallback((n: number) => {
    stop();
    if (!voiceOn) return;
    const s = GUIDE_STEPS[n];
    if (recorded[L]?.includes(s.id)) {                  // the team's own recording
      const a = new Audio(`${BASE}guide/${L}/${s.id}.mp3`);
      a.onplay = () => setSpeaking(true);
      a.onended = a.onpause = () => setSpeaking(false);
      audio.current = a;
      a.play().catch(() => setSpeaking(false));
      return;
    }
    if (!('speechSynthesis' in window)) { setNoVoice(true); return; }
    const u = new SpeechSynthesisUtterance(s.text[L].replace(/Decisionai/g, 'Decision A I'));   // said as "Decision A.I."
    const v = pickVoice(L);
    if (v) u.voice = v;
    u.lang = v?.lang ?? (L === 'ar' ? 'ar-EG' : 'en-GB');
    u.rate = L === 'ar' ? 0.92 : 0.97;
    u.pitch = 1;
    u.onstart = () => setSpeaking(true);
    u.onend = u.onerror = () => setSpeaking(false);
    setNoVoice(!v);
    window.speechSynthesis.speak(u);
  }, [L, recorded, stop, voiceOn]);

  // Speak each step when it appears (after the first click).
  useEffect(() => { if (open && started) speak(i); }, [open, started, i, speak]);
  useEffect(() => () => stop(), [stop]);

  // Spotlight the part of the screen this step is about. The page may still be loading, so keep looking for a moment.
  useLayoutEffect(() => {
    if (!open) return;
    let tries = 0, scrolled = false;
    const measure = () => {
      const el = findTarget(step.target);
      if (el && !scrolled && el.closest('main')) {
        const r = el.getBoundingClientRect();
        if (r.top < 70 || r.top > window.innerHeight * 0.45) { el.scrollIntoView({ block: 'start', behavior: 'auto' }); window.scrollBy(0, -90); }
        scrolled = true;
      }
      const r = el?.getBoundingClientRect();
      setSpot(r ? { top: r.top - PAD, left: r.left - PAD, width: r.width + PAD * 2, height: Math.min(r.height, window.innerHeight - 40) + PAD * 2 } : null);
      return !!el;
    };
    measure();
    const timer = window.setInterval(() => { tries += 1; if (measure() && tries > 4) window.clearInterval(timer); if (tries > 20) window.clearInterval(timer); }, 150);
    window.addEventListener('resize', measure);
    window.addEventListener('scroll', measure, true);
    return () => { window.clearInterval(timer); window.removeEventListener('resize', measure); window.removeEventListener('scroll', measure, true); };
  }, [open, step, started]);

  useLayoutEffect(() => { if (card.current) setCardH(card.current.offsetHeight); }, [i, started, open, noVoice]);
  useEffect(() => { if (open) card.current?.focus({ preventScroll: true }); }, [open, i]);

  const finish = useCallback(async (goUpload: boolean) => {
    stop();
    try { if (user) localStorage.setItem(`${LOCAL_KEY}.${user.id}`, '1'); } catch { /* private mode */ }
    onClose();
    navigate(goUpload ? '/upload' : from.current);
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
      if (started && e.key === fwd && !last) go(i + 1);
      if (started && e.key === back && i > 0) go(i - 1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, finish, L, started, last, i, go]);

  if (!open) return null;
  const t = (en: string, ar: string) => (L === 'ar' ? ar : en);
  const shown = started ? spot : null;                 // the welcome card is centred until the tour starts
  const { style: cardStyle, where } = place(shown, L === 'ar', cardH);
  const n = GUIDE_STEPS.length;

  return (
    <div className="guide" role="dialog" aria-modal="true" aria-labelledby="guide-title" dir={L === 'ar' ? 'rtl' : 'ltr'}>
      {shown ? <div className="guide-spot" style={shown}><span className="guide-ping" /></div> : <div className="guide-dim" />}
      <div ref={card} tabIndex={-1} className={`guide-card at-${where}`} style={cardStyle}>
        <div className="guide-progress" aria-hidden="true"><span style={{ width: `${((started ? i + 1 : 0) / n) * 100}%` }} /></div>
        {last && started && <Confetti />}
        <div key={`${i}-${started}`} className={`guide-step go-${dir}`}>
          <div className="guide-head">
            <span className={`guide-icon${i === 0 ? ' wave' : ''}`} aria-hidden="true">{step.icon}</span>
            <div>
              {started && <span className="guide-count">{t(`Step ${i + 1} of ${n}`, `خطوة ${i + 1} من ${n}`)}</span>}
              <h2 id="guide-title">{step.title[L]}</h2>
            </div>
            {started && voiceOn && <span className={`guide-voice${speaking ? ' on' : ''}`} aria-hidden="true"><i /><i /><i /><i /></span>}
          </div>
          <p className="guide-text" aria-live="polite"><Words text={step.text[L]} run={i} /></p>
        </div>
        {!started ? (
          <div className="guide-actions">
            <Button onClick={() => void finish(false)}>{t('Skip', 'تخطّي')}</Button>
            <Button variant="primary" className="guide-start" onClick={() => setStarted(true)}>🔊 {t('Start the guide', 'ابدأ الشرح')}</Button>
          </div>
        ) : (
          <>
            <div className="guide-dots" role="group" aria-label={t('Go to a step', 'روح لخطوة')}>
              {GUIDE_STEPS.map((g, k) => (
                <button key={g.id} type="button" className={k === i ? 'on' : k < i ? 'done' : ''} onClick={() => go(k)}
                  aria-label={g.title[L]} aria-current={k === i ? 'step' : undefined} />
              ))}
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
                {i > 0 && <Button onClick={() => go(i - 1)}>{t('Back', 'رجوع')}</Button>}
                {last
                  ? <Button variant="primary" onClick={() => void finish(true)}>{t('Add my first file', 'ضيف أول ملف')}</Button>
                  : <Button variant="primary" onClick={() => go(i + 1)}>{t('Next', 'التالي')} {L === 'ar' ? '←' : '→'}</Button>}
              </span>
            </div>
            {recorded.credit && voiceOn && recorded[L]?.includes(step.id) && <p className="guide-credit">{recorded.credit}</p>}
            {!last && <button type="button" className="guide-skip" onClick={() => void finish(false)}>{t('Skip the guide', 'تخطّي الشرح')}</button>}
            {last && <button type="button" className="guide-skip" onClick={() => void finish(false)}>{t('Close', 'إغلاق')}</button>}
          </>
        )}
      </div>
    </div>
  );
}
