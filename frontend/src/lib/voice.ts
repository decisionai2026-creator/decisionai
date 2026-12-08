// Voice in the browser: speech-to-text for questions and text-to-speech for answers (Web Speech API).
// Nothing is installed: Chrome, Edge and Safari have it built in. Firefox has no speech-to-text, so the mic is hidden there.
export type VoiceLang = 'en' | 'ar';

/** The best voice the device has for a language: natural/online voices first, Egyptian Arabic first. */
export function pickVoice(lang: VoiceLang): SpeechSynthesisVoice | null {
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

/** Arabic if the text is mostly Arabic letters. */
export function textLang(text: string): VoiceLang {
  const ar = (text.match(/[؀-ۿ]/g) ?? []).length;
  const en = (text.match(/[A-Za-z]/g) ?? []).length;
  return ar >= en ? 'ar' : 'en';
}

export function canSpeak(): boolean { return typeof window !== 'undefined' && 'speechSynthesis' in window; }

/** Read text aloud in its own language. Returns a function that stops it. */
export function speak(text: string, opts: { onStart?: () => void; onEnd?: () => void } = {}): () => void {
  if (!canSpeak()) { opts.onEnd?.(); return () => {}; }
  window.speechSynthesis.cancel();
  const lang = textLang(text);
  const u = new SpeechSynthesisUtterance(text.replace(/Decisionai/g, 'Decision A I').replace(/EGP/g, lang === 'ar' ? 'جنيه' : 'pounds'));
  const v = pickVoice(lang);
  if (v) u.voice = v;
  u.lang = v?.lang ?? (lang === 'ar' ? 'ar-EG' : 'en-US');
  u.rate = lang === 'ar' ? 0.95 : 1;
  u.onstart = () => opts.onStart?.();
  u.onend = u.onerror = () => opts.onEnd?.();
  window.speechSynthesis.speak(u);
  return () => { window.speechSynthesis.cancel(); opts.onEnd?.(); };
}

// The recogniser's types are not in every TypeScript DOM library, so the few parts used are declared here.
interface RecResult { isFinal: boolean; 0: { transcript: string } }
interface RecEvent { resultIndex: number; results: { length: number; [i: number]: RecResult } }
interface Recognizer {
  lang: string; interimResults: boolean; continuous: boolean; maxAlternatives: number;
  onresult: ((e: RecEvent) => void) | null; onerror: ((e: { error: string }) => void) | null; onend: (() => void) | null;
  start(): void; stop(): void; abort(): void;
}
type RecognizerClass = new () => Recognizer;

function recognizerClass(): RecognizerClass | null {
  if (typeof window === 'undefined') return null;
  const w = window as unknown as { SpeechRecognition?: RecognizerClass; webkitSpeechRecognition?: RecognizerClass };
  return w.SpeechRecognition ?? w.webkitSpeechRecognition ?? null;
}

/** Speech-to-text needs a supporting browser and a secure page (https, or localhost). */
export function canListen(): boolean { return !!recognizerClass() && (window.isSecureContext ?? true); }

export type ListenError = 'denied' | 'no-speech' | 'no-mic' | 'network' | 'other';

/** Listen for one question. Calls onText with the words so far, then onDone with the final words (may be empty). */
export function listen(lang: VoiceLang, h: { onText: (t: string) => void; onDone: (t: string) => void; onError: (e: ListenError) => void }): () => void {
  const Rec = recognizerClass();
  if (!Rec) { h.onError('other'); return () => {}; }
  const r = new Rec();
  r.lang = lang === 'ar' ? 'ar-EG' : 'en-US';
  r.interimResults = true;
  r.continuous = false;          // stops by itself when the person stops talking
  r.maxAlternatives = 1;
  let finalText = '', failed = false;
  r.onresult = (e) => {
    let interim = '';
    for (let i = e.resultIndex; i < e.results.length; i++) {
      const res = e.results[i];
      if (res.isFinal) finalText += res[0].transcript; else interim += res[0].transcript;
    }
    h.onText((finalText + interim).trim());
  };
  r.onerror = (e) => {
    failed = true;
    h.onError(e.error === 'not-allowed' || e.error === 'service-not-allowed' ? 'denied'
      : e.error === 'no-speech' ? 'no-speech' : e.error === 'audio-capture' ? 'no-mic' : e.error === 'network' ? 'network' : 'other');
  };
  r.onend = () => { if (!failed) h.onDone(finalText.trim()); };
  try { r.start(); } catch { h.onError('other'); }
  return () => { try { r.stop(); } catch { /* already stopped */ } };
}
