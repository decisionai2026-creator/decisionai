import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api, getToken, setToken, setUnauthorizedHandler } from './api';
import type { Session, User } from './types';

interface Auth {
  user: User | null;
  ready: boolean;
  login: (email: string, password: string) => Promise<void>;
  signup: (body: Record<string, string>) => Promise<void>;
  logout: () => void;
}

const Ctx = createContext<Auth>({ user: null, ready: false, login: async () => {}, signup: async () => {}, logout: () => {} });

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [ready, setReady] = useState(false);
  const logout = useCallback(() => { setToken(null); setUser(null); }, []);
  useEffect(() => {
    setUnauthorizedHandler(logout);
    if (!getToken()) { setReady(true); return; }
    api.get<User>('/api/auth/me').then(setUser).catch(() => setToken(null)).finally(() => setReady(true));
  }, [logout]);
  const login = useCallback(async (email: string, password: string) => {
    const s = await api.post<Session>('/api/auth/login', { email, password });
    setToken(s.token);
    setUser(s.user);
  }, []);
  const signup = useCallback(async (body: Record<string, string>) => {
    const s = await api.post<Session>('/api/auth/signup', body);
    setToken(s.token);
    setUser(s.user);
  }, []);
  const value = useMemo(() => ({ user, ready, login, signup, logout }), [user, ready, login, signup, logout]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export const useAuth = () => useContext(Ctx);

export const can = {
  admin: (u: User | null) => !!u && (u.role === 'owner' || u.role === 'admin'),
  upload: (u: User | null) => !!u,
  editStore: (u: User | null) => !!u && (u.role === 'owner' || u.role === 'admin'),
};
