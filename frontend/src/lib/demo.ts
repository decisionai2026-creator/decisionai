// Demo mode (npm run build:demo): answers API calls from JSON made by backend/scripts/export_demo.py,
// so the site runs with no server — for presentations or GitHub Pages. Changes are kept in memory only.
import type { ChatMessage } from './types';

const BASE = `${import.meta.env.BASE_URL ?? '/'}demo/`;
const cache = new Map<string, Promise<unknown>>();
const chat: ChatMessage[] = [];
const readIds = new Set<number>();
let allRead = false;
const lang = () => (document.documentElement.lang === 'ar' ? 'ar' : 'en');
type Notes = { unread: number; items: { id: number; read: boolean }[] };
async function notes<T>(unreadOnly = false): Promise<T> {
  const d = await file<Notes>(`notifications_${lang()}`);
  const items = d.items.map((n) => ({ ...n, read: n.read || allRead || readIds.has(n.id) }));
  return { ...d, unread: items.filter((n) => !n.read).length, items: unreadOnly ? items.filter((n) => !n.read) : items } as T;
}

function file<T>(name: string): Promise<T> {
  if (!cache.has(name)) {
    cache.set(name, fetch(BASE + name.split('/').map(encodeURIComponent).join('/') + '.json').then((r) => {
      if (!r.ok) throw new Error(`Demo data missing: ${name}`);
      return r.json();
    }));
  }
  return cache.get(name) as Promise<T>;
}

type Rows = { items: { description: string; product_id: string; category: string }[]; page_size: number; total: number };

export async function demoRequest<T>(method: string, path: string, body?: unknown): Promise<T> {
  const [route, qs] = path.split('?');
  const q = new URLSearchParams(qs ?? '');
  if (method === 'GET') {
    const credit = route.match(/^\/api\/credit\/accounts\/(\d+)$/);
    if (credit) return file<T>(`credit/account/${credit[1]}`);
    switch (route) {
      case '/api/auth/me': return file<T>('me');
      case '/api/profile': return file<T>('me');
      case '/api/notifications': return notes<T>(q.get('unread_only') === 'true');
      case '/api/notifications/count': return { unread: (await notes<Notes>()).unread } as T;
      case '/api/billing': return file<T>('billing');
      case '/api/overview': return file<T>('overview');
      case '/api/sales': return file<T>('sales');
      case '/api/whatif/data': return file<T>('whatif');
      case '/api/credit': return file<T>('credit');
      case '/api/health-score': return file<T>('health-score');
      case '/api/profit': return file<T>(`profit/${q.get('days') || '90'}`);
      case '/api/deliveries': return file<T>('deliveries');
      case '/api/purchase-orders': return file<T>('purchase-orders');
      case '/api/connections': return { connections: [], every_hours: 6, can_edit: true } as T;
      case '/api/sizes': {
        const d = await file<{ styles: { style: string; category: string }[]; page_size: number; total: number }>('sizes');
        const term = (q.get('q') ?? '').toLowerCase(), page = Number(q.get('page') || 1);
        const all = d.styles.filter((s) => `${s.style} ${s.category}`.toLowerCase().includes(term));
        return { ...d, page, total: all.length, styles: all.slice((page - 1) * d.page_size, page * d.page_size) } as T;
      }
      case '/api/leakage': return file<T>(`leakage/${q.get('days') || '90'}`);
      case '/api/reports': return file<T>(`reports/${q.get('period') || 'month'}/${q.get('start') || 'latest'}`);
      case '/api/forecasts/proof': return file<T>('proof');
      case '/api/forecasts': return file<T>(`forecasts/${q.get('series') || 'Store total'}`);
      case '/api/inventory/purchase-plan': return file<T>('purchase-plan');
      case '/api/customers': return file<T>(`customers/${q.get('segment') || 'all'}`);
      case '/api/settings': return file<T>('settings');
      case '/api/admin/overview': return file<T>('admin');
      case '/api/market': return file<T>('market');
      case '/api/market/impact': return file<T>('market_impact');
      case '/api/uploads': return file<T>('uploads');
      case '/api/uploads/mappings': return { mappings: [] } as T;
      case '/api/assistant/history': return { messages: chat } as T;
      case '/api/inventory/actions': {
        const data = await file<Rows>(`inventory/${q.get('action') || 'urgent'}`);
        const term = (q.get('q') ?? '').toLowerCase();
        const page = Number(q.get('page') || 1);
        const all = term ? data.items.filter((r) => `${r.description} ${r.product_id} ${r.category}`.toLowerCase().includes(term)) : data.items;
        const start = (page - 1) * data.page_size;
        return { ...data, page, total: term ? all.length : Math.min(data.total, data.items.length),
                 items: all.slice(start, start + data.page_size) } as T;
      }
    }
  }
  if (route === '/api/auth/login' || route === '/api/auth/signup') return { token: 'demo', user: await file('me') } as T;
  if (route === '/api/assistant/ask') {
    const question = (body as { question: string }).question;
    const answers = await file<Record<string, { answer: string; sources: string }>>('assistant');
    const hit = answers[question] ?? {
      answer: /[؀-ۿ]/.test(question)
        ? 'في النسخة التجريبية أقدر أجاوب على الأسئلة المقترحة فقط. شغّل الموقع مع الخادم للإجابة على أي سؤال.'
        : 'In the demo I can answer the suggested questions. Run the site with the server to ask anything.',
      sources: 'Demo',
    };
    chat.push({ role: 'user', content: question }, { role: 'assistant', content: hit.answer, sources: hit.sources });
    return hit as T;
  }
  if (route === '/api/assistant/history' && method === 'DELETE') { chat.length = 0; return undefined as T; }
  if (route === '/api/notifications/read-all') { allRead = true; return { unread: 0 } as T; }
  const read = route.match(/^\/api\/notifications\/(\d+)\/read$/);
  if (read) { readIds.add(Number(read[1])); return { unread: (await notes<Notes>()).unread } as T; }
  if (route === '/api/auth/forgot-password') return { message: 'Demo: no email is sent.' } as T;
  if (method !== 'GET') throw new Error('This action needs the server. The demo shows saved results only.');
  throw new Error(`Not available in the demo: ${route}`);
}
