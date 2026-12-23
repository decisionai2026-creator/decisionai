import { useEffect, type ComponentType } from 'react';
import { Layout, LoadingState } from './components/Layout';
import { AdminPage } from './pages/Admin';
import { AssistantPage } from './pages/Assistant';
import { ForgotPasswordPage, ResetPasswordPage } from './pages/Account';
import { LoginPage, SignupPage } from './pages/Auth';
import { BillingPage } from './pages/Billing';
import { NotificationsPage } from './pages/Notifications';
import { ProfilePage } from './pages/Profile';
import { CustomersPage } from './pages/Customers';
import { ForecastsPage } from './pages/Forecasts';
import { InventoryPage } from './pages/Inventory';
import { OverviewPage } from './pages/Overview';
import { SalesPage } from './pages/Sales';
import { ReportsPage } from './pages/Reports';
import { WelcomePage } from './pages/Welcome';
import { WhatIfPage } from './pages/WhatIf';
import { LeaksPage } from './pages/Leaks';
import { ConnectPage } from './pages/Connect';
import { DeliveriesPage } from './pages/Deliveries';
import { ProofPage } from './pages/Proof';
import { ProfitPage } from './pages/Profit';
import { SizesPage } from './pages/Sizes';
import { SupplierOrdersPage } from './pages/SupplierOrders';
import { CreditPage } from './pages/Credit';
import { SettingsPage } from './pages/Settings';
import { UploadPage } from './pages/Upload';
import { can, useAuth } from './lib/auth';
import { useI18n } from './lib/i18n';
import { navigate, useRoute } from './lib/router';
import { useTheme } from './lib/theme';

const PAGES: Record<string, ComponentType> = {
  '/overview': OverviewPage, '/sales': SalesPage, '/reports': ReportsPage, '/whatif': WhatIfPage, '/leaks': LeaksPage, '/credit': CreditPage, '/profit': ProfitPage, '/proof': ProofPage, '/sizes': SizesPage, '/deliveries': DeliveriesPage, '/orders': SupplierOrdersPage, '/connect': ConnectPage, '/forecasts': ForecastsPage, '/inventory': InventoryPage,
  '/customers': CustomersPage, '/assistant': AssistantPage, '/upload': UploadPage, '/settings': SettingsPage, '/admin': AdminPage,
  '/profile': ProfilePage, '/notifications': NotificationsPage, '/billing': BillingPage,
};
const PUBLIC: Record<string, ComponentType> = {
  '/welcome': WelcomePage, '/login': LoginPage, '/signup': SignupPage, '/forgot-password': ForgotPasswordPage, '/reset-password': ResetPasswordPage,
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

  const isAuthPage = path in PUBLIC;
  useEffect(() => {
    if (!ready) return;
    if (!user && !isAuthPage) navigate('/welcome');
    else if (user && path === '/reset-password') return;   // a reset link opened while logged in still works
    else if (user && (isAuthPage || !PAGES[path] || (path === '/admin' && !can.admin(user)) || (path === '/billing' && !can.billing(user)) || (path === '/connect' && user.role === 'staff')))
      navigate('/overview');
  }, [ready, user, path, isAuthPage]);

  if (!ready) return <LoadingState />;
  if (!user || path === '/reset-password') {
    const Public = PUBLIC[path] ?? WelcomePage;
    return <Public />;
  }
  const Page = PAGES[path] ?? OverviewPage;
  return <Layout><Page /></Layout>;
}
