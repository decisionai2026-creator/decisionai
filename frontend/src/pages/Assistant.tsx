// Figma: AI assistant (7:457)
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Button, PageHeader } from '../components/ui';
import { api, ApiError } from '../lib/api';
import { useI18n } from '../lib/i18n';
import type { ChatMessage } from '../lib/types';

const SUGGESTIONS = ['What should I order this week?', 'Which products need a discount?', 'Who should I call today?', 'Which categories grow before Ramadan?'];

export function AssistantPage() {
  const { t } = useI18n();
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { api.get<{ messages: ChatMessage[] }>('/api/assistant/history').then((d) => setMessages(d.messages)).catch(() => {}); }, []);
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth', block: 'end' }); }, [messages, busy]);

  async function ask(question: string) {
    const q = question.trim();
    if (q.length < 2 || busy) return;
    setMessages((m) => [...m, { role: 'user', content: q }]);
    setText('');
    setBusy(true);
    try {
      const r = await api.post<{ answer: string; sources: string }>('/api/assistant/ask', { question: q });
      setMessages((m) => [...m, { role: 'assistant', content: r.answer, sources: r.sources }]);
    } catch (e) {
      setMessages((m) => [...m, { role: 'assistant', content: e instanceof ApiError ? e.message : t('Something went wrong.') }]);
    } finally {
      setBusy(false);
    }
  }
  const submit = (e: FormEvent) => { e.preventDefault(); void ask(text); };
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
          </div>
        ))}
        {busy && <div className="msg msg-ai muted" aria-label={t('Thinking…')}><span className="typing" aria-hidden="true"><i /><i /><i /></span></div>}
        <div ref={end} />
      </div>
      <form className="composer" onSubmit={submit}>
        <input className="input" dir="auto" placeholder={t('Ask in English or Arabic…')} aria-label={t('Ask in English or Arabic…')}
          value={text} onChange={(e) => setText(e.target.value)} maxLength={1000} />
        <Button type="submit" variant="primary" disabled={busy || text.trim().length < 2}>{t('Send')}</Button>
      </form>
    </div>
  );
}
