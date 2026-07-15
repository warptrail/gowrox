import { Navigate, Route, Routes } from 'react-router-dom';
import { AppShell } from './components/layout/AppShell';
import { CategorizeTransactionsPage } from './pages/CategorizeTransactionsPage';
import { PlaceholderPage } from './pages/PlaceholderPage';
import { ImportsPage } from './pages/ImportsPage';
import { LedgerImportPage } from './pages/LedgerImportPage';
import { ReportsPage } from './pages/ReportsPage';
import { SettingsPage } from './pages/SettingsPage';
import { SpotlightPage } from './pages/SpotlightPage';
import { TransactionsPage } from './pages/TransactionsPage';
import { PrivacyModeProvider } from './privacy/PrivacyModeContext';

export function App() {
  return (
    <PrivacyModeProvider>
      <AppShell>
        <Routes>
          <Route path="/spotlight" element={<SpotlightPage />} />
          <Route path="/reports" element={<ReportsPage />} />
          <Route path="/transactions" element={<TransactionsPage />} />
          <Route path="/categorize" element={<CategorizeTransactionsPage />} />
          <Route
            path="/analytics"
            element={<PlaceholderPage title="Analytics" description="Coming soon." />}
          />
          <Route
            path="/imports"
            element={<ImportsPage />}
          />
          <Route path="/ledger-import" element={<LedgerImportPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/spotlight" replace />} />
        </Routes>
      </AppShell>
    </PrivacyModeProvider>
  );
}
