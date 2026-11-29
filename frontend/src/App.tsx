import { useEffect, type ComponentType } from 'react';
import { Layout, LoadingState } from './components/Layout';
import { AdminPage } from './pages/Admin';
import { AssistantPage } from './pages/Assistant';
import { LoginPage, SignupPage } from './pages/Auth';
import { CustomersPage } from './pages/Customers';
import { ForecastsPage } from './pages/Forecasts';
import { InventoryPage } from './pages/Inventory';
import { OverviewPage } from './pages/Overview';
import { SalesPage } from './pages/Sales';
import { SettingsPage } from './pages/Settings';
import { UploadPage } from './pages/Upload';
import { can, useAuth } from './lib/auth';
import { useI18n } from './lib/i18n';
import { navigate, useRoute } from './lib/router';
import { useTheme } from './lib/theme';

const PAGES: Record<string, ComponentType> = {
  '/overview': OverviewPage, '/sales': SalesPage, '/forecasts': ForecastsPage, '/inventory': InventoryPage,
  '/customers': CustomersPage, '/assistant': AssistantPage, '/upload': UploadPage, '/settings': SettingsPage, '/admin': AdminPage,
};

export function App() {
  const { user, ready } = useAuth();
  const { path } = useRoute();
  const { setLang } = useI18n();
  const { setTheme } = useTheme();

  // Saved preferences follow the user to any device.
  useEffect(() => {
    if (user?.preferences.language) setLang(user.preferences.language);
    if (user?.preferences.theme) setTheme(user.preferences.theme);
  }, [user, setLang, setTheme]);

  const isAuthPage = path === '/login' || path === '/signup';
  useEffect(() => {
    if (!ready) return;
    if (!user && !isAuthPage) navigate('/login');
    else if (user && (isAuthPage || !PAGES[path] || (path === '/admin' && !can.admin(user)))) navigate('/overview');
  }, [ready, user, path, isAuthPage]);

  if (!ready) return <LoadingState />;
  if (!user) return path === '/signup' ? <SignupPage /> : <LoginPage />;
  const Page = PAGES[path] ?? OverviewPage;
  return <Layout><Page /></Layout>;
}
