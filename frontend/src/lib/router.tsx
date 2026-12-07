// A small hash router (#/overview, #/inventory?action=urgent). No server configuration is needed to host the site.
import { createContext, useContext, useEffect, useState, type ReactNode } from 'react';

interface Route { path: string; query: URLSearchParams }
const RouterContext = createContext<Route>({ path: '/', query: new URLSearchParams() });

function read(): Route {
  const raw = window.location.hash.replace(/^#/, '') || '/';
  const [path, qs] = raw.split('?');
  return { path: path || '/', query: new URLSearchParams(qs ?? '') };
}

export function navigate(to: string): void {
  window.location.hash = to.startsWith('#') ? to : `#${to}`;
}

export function RouterProvider({ children }: { children: ReactNode }) {
  const [route, setRoute] = useState<Route>(read);
  useEffect(() => {
    const on = () => { setRoute(read()); window.scrollTo(0, 0); };
    window.addEventListener('hashchange', on);
    return () => window.removeEventListener('hashchange', on);
  }, []);
  return <RouterContext.Provider value={route}>{children}</RouterContext.Provider>;
}

export const useRoute = () => useContext(RouterContext);

export function Link({ to, className, children, onClick, ariaCurrent, guide }: {
  to: string; className?: string; children: ReactNode; onClick?: () => void; ariaCurrent?: boolean; guide?: string;
}) {
  return (
    <a href={`#${to}`} className={className} onClick={onClick} aria-current={ariaCurrent ? 'page' : undefined} data-guide={guide}>
      {children}
    </a>
  );
}
