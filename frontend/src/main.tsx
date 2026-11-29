import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { App } from './App';
import { AuthProvider } from './lib/auth';
import { I18nProvider } from './lib/i18n';
import { RouterProvider } from './lib/router';
import { ThemeProvider } from './lib/theme';
import { UnreadProvider } from './lib/unread';
import './styles/tokens.css';
import './styles/base.css';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ThemeProvider>
      <I18nProvider>
        <RouterProvider>
          <AuthProvider>
            <UnreadProvider>
              <App />
            </UnreadProvider>
          </AuthProvider>
        </RouterProvider>
      </I18nProvider>
    </ThemeProvider>
  </StrictMode>,
);
