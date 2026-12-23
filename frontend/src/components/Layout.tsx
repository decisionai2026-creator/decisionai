// Figma: Sidebar (with Nav Item instances) + the page area.
import { useEffect, useState, type ReactNode } from 'react';
import { DEMO } from '../lib/api';
import { can, useAuth } from '../lib/auth';
import { useI18n } from '../lib/i18n';
import { Link, useRoute } from '../lib/router';
import { Button } from './ui';
import { Avatar } from './Avatar';
import { useUnread } from '../lib/unread';
import { Guide, guideSeen } from './Guide';

const ICONS: Record<string, ReactNode> = {
  overview: <path d="M3 3h7v9H3zM14 3h7v5h-7zM14 12h7v9h-7zM3 16h7v5H3z" />,
  sales: <path d="M3 3v18h18M7 15l4-4 3 3 5-6" />,
  reports: <path d="M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6" />,
  credit: <path d="M5 4h11a3 3 0 0 1 3 3v13H8a3 3 0 0 1-3-3V4zM5 17a3 3 0 0 1 3-3h11M9 8h6M9 11h4" />,
  leaks: <path d="M12 3C8 8 6 11 6 14a6 6 0 0 0 12 0c0-3-2-6-6-11zM10 15a2 2 0 0 0 2 2" />,
  profit: <path d="M12 3v18M16.5 7.5C15.5 6 14 5.5 12 5.5c-2.5 0-4.5 1.200-4.500 3.200S9.500 11.500 12 12s4.500 1.300 4.500 3.300-2 3.200-4.500 3.200c-2 0-3.500-.5-4.500-2" />,
  sizes: <path d="M8 3L3 6l2 5 2-1v11h10V10l2 1 2-5-5-3a4 4 0 0 1-8 0z" />,
  deliveries: <path d="M2 6h11v10H2zM13 10h4l4 3v3h-8M6 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM17 19a2 2 0 1 0 0-4 2 2 0 0 0 0 4z" />,
  orders: <path d="M9 4h6v3H9zM9 5H5v16h14V5h-4M8 12h8M8 16h5" />,
  connect: <path d="M9 15l6-6M10.500 6.500l2-2a4 4 0 0 1 6 6l-2 2M13.500 17.500l-2 2a4 4 0 0 1-6-6l2-2" />,
  whatif: <path d="M4 6h10M18 6h2M4 12h4M12 12h8M4 18h12M20 18h0M16 4v4M10 10v4M18 16v4" />,
  forecasts: <path d="M3 17l5-5 4 3 8-8M15 7h5v5" />,
  inventory: <path d="M21 8l-9-5-9 5 9 5 9-5zM3 8v8l9 5 9-5V8" />,
  customers: <path d="M9 11.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c.8-3.5 3.4-5.5 6.5-5.5s5.7 2 6.5 5.5M17.5 11.5a2.5 2.5 0 1 0 0-5M17 14.5c2.4.2 4 1.8 4.5 4.5" />,
  assistant: <path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z" />,
  upload: <path d="M12 16V4M7 9l5-5 5 5M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3" />,
  settings: <path d="M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15l1.6 1.3-2 3.4-2-.7a7 7 0 0 1-2.2 1.3L14.4 22h-4l-.4-2.1a7 7 0 0 1-2.2-1.3l-2 .7-2-3.4L5.4 15a7 7 0 0 1 0-2.6L3.8 11l2-3.4 2 .7a7 7 0 0 1 2.2-1.3L10.4 5h4l.4 2a7 7 0 0 1 2.2 1.3l2-.7 2 3.4-1.6 1.4a7 7 0 0 1 0 2.6z" />,
  admin: <path d="M12 3l8 3v6c0 4.5-3.4 8.4-8 9-4.6-.6-8-4.5-8-9V6l8-3z" />,
  notifications: <path d="M18 16v-5a6 6 0 1 0-12 0v5l-2 2h16l-2-2zM10 21h4" />,
};

// Logo: the Arabic letter د (Dal, for Decisionai) with a gold growth arrow, on navy.
export function Logo({ size = 32 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden="true">
      <rect width="32" height="32" rx="8" fill="#13213D" />
      <rect x="0.5" y="0.5" width="31" height="31" rx="7.5" fill="none" stroke="#fff" strokeOpacity="0.18" />
      <path d="M9 11 C14 11 19 13 19 17.5 C19 21 16 22.5 9 22.5" fill="none" stroke="#fff" strokeWidth="3" strokeLinecap="round" />
      <path d="M21 15 L25 10 M25 10 V14 M25 10 H21" fill="none" stroke="#F0A33A" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Layout({ children, badge }: { children: ReactNode; badge?: number }) {
  const { t } = useI18n();
  const { user, logout } = useAuth();
  const { path } = useRoute();
  const [open, setOpen] = useState(false);
  const { unread } = useUnread();
  const [guide, setGuide] = useState(false);
  useEffect(() => { if (user && !guideSeen(user)) setGuide(true); }, [user]);   // first login: start the voice guide
  const openGuide = () => { setOpen(false); setGuide(true); };
  const items = [
    ['overview', '/overview', 'Overview'], ['sales', '/sales', 'Sales'], ['reports', '/reports', 'Reports'], ['whatif', '/whatif', 'What if'], ['leaks', '/leaks', 'Money leaks'], ['profit', '/profit', 'Real profit'], ['forecasts', '/forecasts', 'Forecasts'],
    ['inventory', '/inventory', 'Inventory actions'], ['sizes', '/sizes', 'Sizes and colours'], ['orders', '/orders', 'Supplier orders'], ['deliveries', '/deliveries', 'Deliveries'], ['customers', '/customers', 'Customers'], ['credit', '/credit', 'Credit book'], ['assistant', '/assistant', 'AI assistant'],
    ['upload', '/upload', 'Upload data'], ...(user?.role === 'staff' ? [] : [['connect', '/connect', 'Connections']]), ['notifications', '/notifications', 'Notifications'], ['settings', '/settings', 'Settings'],
    ...(can.admin(user) ? [['admin', '/admin', 'Admin']] : []),
  ];
  return (
    <div className="shell">
      <div className="topbar">
        <span className="brand"><Logo size={28} /><b>Decisionai</b></span>
        <span style={{ display: 'flex', gap: 8 }}>
          <button type="button" onClick={openGuide} aria-label={t('Guide')} data-guide="guide">?</button>
          <button type="button" onClick={() => setOpen((o) => !o)} aria-expanded={open}>{open ? t('Close') : '☰'}</button>
        </span>
      </div>
      <nav className={`sidebar${open ? ' open' : ''}`} aria-label="Main">
        <div className="brand">
          <Logo />
          <div><b>Decisionai</b><small>{t('From data to decisions')}</small></div>
        </div>
        <div className="nav">
          {items.map(([key, to, label]) => (
            <Link key={key} to={to} className="nav-item" ariaCurrent={path.startsWith(to)} onClick={() => setOpen(false)} guide={key}>
              <span className="label">
                <svg className="icon" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2"
                  strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{ICONS[key]}</svg>
                {t(label)}
              </span>
              {key === 'inventory' && badge ? <span className="badge">{badge}</span> : null}
              {key === 'notifications' && unread ? <span className="badge" aria-label={t('{n} unread', { n: unread })}>{unread > 99 ? '99+' : unread}</span> : null}
            </Link>
          ))}
        </div>
        <div className="store-panel">
          {user?.store_name ?? 'Decisionai'}{DEMO && <b className="pill tone-info" style={{ marginInlineStart: 8 }}>Demo</b>}
          <Link to="/profile" className="me" ariaCurrent={path === '/profile'} onClick={() => setOpen(false)}>
            <Avatar name={user?.name ?? ''} src={user?.avatar} size={30} />
            <span><b>{user?.name}</b><small>{t(user?.role ?? '')} · {t('Profile')}</small></span>
          </Link>
          <button type="button" className="guide-btn" onClick={openGuide} data-guide="guide">
            <span aria-hidden="true">?</span> {t('Guide')}
          </button>
          <button type="button" onClick={logout}>{t('Log out')}</button>
        </div>
      </nav>
      <main className="main" id="main" key={path}>{children}</main>
      <nav className="bottom-nav" aria-label={t('Quick menu')}>
        {([['overview', '/overview', 'Home'], ['reports', '/reports', 'Reports'], ['upload', '/upload', 'Upload'], ['assistant', '/assistant', 'Ask']] as const).map(([key, to, label]) => (
          <Link key={key} to={to} className="bottom-item" ariaCurrent={path.startsWith(to)} guide={key}>
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{ICONS[key]}</svg>
            <span>{t(label)}</span>
          </Link>
        ))}
        <button type="button" className="bottom-item" onClick={() => setOpen(true)} aria-expanded={open}>
          <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><path d="M4 6h16M4 12h16M4 18h16" /></svg>
          <span>{t('More')}</span>
        </button>
      </nav>
      <Guide open={guide} onClose={() => setGuide(false)} />
    </div>
  );
}

export function LoadingState() {
  const { t } = useI18n();
  return <div className="state" aria-busy="true"><div className="skeleton" style={{ width: '100%' }} />{t('Loading…')}</div>;
}

export function ErrorState({ status, message, onRetry }: { status: number; message: string; onRetry: () => void }) {
  const { t } = useI18n();
  if (status === 409) {
    return (
      <div className="card state">
        <h2>{t('No analysis yet')}</h2>
        <p>{t('Upload your sales data to get recommendations.')}</p>
        <a className="btn btn-primary" href="#/upload">{t('Go to Upload data')}</a>
      </div>
    );
  }
  return (
    <div className="card state" role="alert">
      <h2>{t('Something went wrong.')}</h2>
      <p>{message}</p>
      <Button onClick={onRetry}>{t('Try again')}</Button>
    </div>
  );
}
