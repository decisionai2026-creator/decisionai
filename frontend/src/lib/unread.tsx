// Unread notification count for the badge in the menu. Checked when the app opens and every minute.
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';
import { api, getToken } from './api';
import { useAuth } from './auth';

const Ctx = createContext<{ unread: number; setUnread: (n: number) => void }>({ unread: 0, setUnread: () => {} });

export function UnreadProvider({ children }: { children: ReactNode }) {
  const { user } = useAuth();
  const [unread, setUnread] = useState(0);
  useEffect(() => {
    if (!user) { setUnread(0); return; }
    const check = () => { if (getToken()) api.get<{ unread: number }>('/api/notifications/count').then((r) => setUnread(r.unread)).catch(() => {}); };
    check();
    const id = setInterval(check, 60_000);
    return () => clearInterval(id);
  }, [user]);
  return <Ctx.Provider value={{ unread, setUnread }}>{children}</Ctx.Provider>;
}

export const useUnread = () => useContext(Ctx);
