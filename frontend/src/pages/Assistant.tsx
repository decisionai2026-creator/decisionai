// Figma: AI assistant (7:457)
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Button, PageHeader } from '../components/ui';
import { api, ApiError } from '../lib/api';
import { useI18n } from '../lib/i18n';
import type { ChatMessage } from '../lib/types';
import { canListen, canSpeak, listen, speak, type ListenError, type VoiceLang } from '../lib/voice';

const SUGGESTIONS = ['What should I order this week?', 'Which products need a discount?', 'Who should I call today?', 'Which categories grow before Ramadan?'];

const LISTEN_ERRORS: Record<ListenError, string> = {
  denied: 'Allow the microphone for this site in your browser, then try again.',
  'no-speech': "I didn't hear anything. Tap the mic and speak.",
  'no-mic': 'No microphone was found on this device.',
  network: 'Voice needs an internet connection.',
  other: 'Voice input did not work. You can type your question instead.',
};

function MicIcon() {
  return <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <rect x="9" y="3" width="6" height="11" rx="3" /><path d="M5 11a7 7 0 0 0 14 0M12 18v3" /></svg>;
}

export function AssistantPage() {
  const { t, lang } = useI18n();
  const [voiceLang, setVoiceLang] = useState<VoiceLang>(lang === 'ar' ? 'ar' : 'en');
  const [listening, setListening] = useState(false);
  const [voiceError, setVoiceError] = useState('');
  const [speakingAt, setSpeakingAt] = useState<number | null>(null);
  const stopListening = useRef<() => void>(() => {});
  const stopSpeaking = useRef<() => void>(() => {});
  const micOk = canListen();
  useEffect(() => () => { stopListening.current(); stopSpeaking.current(); }, []);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { api.get<{ messages: ChatMessage[] }>('/api/assistant/history').then((d) => setMessages(d.messages)).catch(() => {}); }, []);
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [messages, busy]);

  function readAloud(i: number, content: string) {
    stopSpeaking.current();
    if (speakingAt === i) { setSpeakingAt(null); return; }      // a second tap stops it
    stopSpeaking.current = speak(content, { onStart: () => setSpeakingAt(i), onEnd: () => setSpeakingAt((n) => (n === i ? null : n)) });
  }

  async function ask(question: string, viaVoice = false) {
    const q = question.trim();
    if (q.length < 2 || busy) return;
    stopSpeaking.current();
    const at = messages.length + 1;                            // where the answer will be
    setMessages((m) => [...m, { role: 'user', content: q }]);
    setText('');
    setBusy(true);
    try {
      const r = await api.post<{ answer: string; sources: string }>('/api/assistant/ask', { question: q });
      setMessages((m) => [...m, { role: 'assistant', content: r.answer, sources: r.sources }]);
      if (viaVoice) readAloud(at, r.answer);                     // asked by voice: answer by voice too
    } catch (e) {
      setMessages((m) => [...m, { role: 'assistant', content: e instanceof ApiError ? e.message : t('Something went wrong.') }]);
    } finally {
      setBusy(false);
    }
  }
  const submit = (e: FormEvent) => { e.preventDefault(); void ask(text); };

  function toggleMic() {
    setVoiceError('');
    if (listening) { stopListening.current(); return; }
    stopSpeaking.current();
    setListening(true);
    setText('');
    stopListening.current = listen(voiceLang, {
      onText: setText,
      onDone: (words) => { setListening(false); if (words.length >= 2) void ask(words, true); },
      onError: (err) => { setListening(false); setVoiceError(t(LISTEN_ERRORS[err])); },
    });
  }
  const reset = () => { api.del('/api/assistant/history').catch(() => {}); setMessages([]); };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16, minHeight: 'calc(100vh - 64px)' }}>
      <PageHeader title={t('AI assistant')} subtitle={t('Ask about your sales, stock and customers in Arabic or English')}
        actions={<Button onClick={reset}>{t('New chat')}</Button>} />
      <div className="chat" aria-live="polite">
        {messages.length === 0 && (
          <div className="grid grid-2" style={{ gridTemplateColumns: 'repeat(auto-fill, minmax(220px, 1fr))' }}>
            {SUGGESTIONS.map((s) => (
              <button key={s} type="button" className="card" style={{ cursor: 'pointer', textAlign: 'start', font: 'inherit', color: 'inherit' }} onClick={() => ask(t(s))}>
                {t(s)}
              </button>
            ))}
          </div>
        )}
        {messages.map((m, i) => (
          <div key={i} className={`msg ${m.role === 'user' ? 'msg-user' : 'msg-ai'}`} dir="auto">
            {m.content}
            {m.sources && <span className="src">{t('Source: {s}', { s: m.sources })}</span>}
            {m.role === 'assistant' && canSpeak() && (
              <button type="button" className={`msg-listen${speakingAt === i ? ' on' : ''}`} onClick={() => readAloud(i, m.content)}
                aria-label={speakingAt === i ? t('Stop reading') : t('Read aloud')} title={speakingAt === i ? t('Stop reading') : t('Read aloud')}>
                {speakingAt === i ? <span className="eq" aria-hidden="true"><i /><i /><i /><i /></span> : '🔊'}
              </button>
            )}
          </div>
        ))}
        {busy && <div className="msg msg-ai muted" aria-label={t('Thinking…')}><span className="typing" aria-hidden="true"><i /><i /><i /></span></div>}
        <div ref={end} />
      </div>
      {voiceError && <p className="voice-error" role="alert">{voiceError}</p>}
      <form className={`composer${listening ? ' is-listening' : ''}`} onSubmit={submit}>
        {micOk && (
          <>
            <button type="button" className="voice-lang" onClick={() => setVoiceLang((v) => (v === 'ar' ? 'en' : 'ar'))}
              aria-label={t('Voice language: {l}. Tap to switch.', { l: voiceLang === 'ar' ? 'العربية' : 'English' })}
              title={t('Voice language: {l}. Tap to switch.', { l: voiceLang === 'ar' ? 'العربية' : 'English' })}>
              {voiceLang === 'ar' ? 'ع' : 'EN'}
            </button>
            <button type="button" className={`mic${listening ? ' on' : ''}`} onClick={toggleMic} disabled={busy}
              aria-pressed={listening} aria-label={listening ? t('Stop listening') : t('Ask by voice')} title={listening ? t('Stop listening') : t('Ask by voice')}>
              <MicIcon />
            </button>
          </>
        )}
        <input className="input" dir="auto" placeholder={listening ? t('Listening… speak your question') : t('Ask in English or Arabic…')} aria-label={t('Ask in English or Arabic…')}
          value={text} onChange={(e) => setText(e.target.value)} maxLength={1000} readOnly={listening} />
        <Button type="submit" variant="primary" disabled={busy || listening || text.trim().length < 2}>{t('Send')}</Button>
      </form>
    </div>
  );
}
