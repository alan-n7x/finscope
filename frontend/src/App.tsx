import { lazy } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { AppShell } from './presentation/components/navigation/AppShell';

// Cada página vira um chunk próprio: o bundle inicial so carrega a rota atual.
// (Recharts, usado em Dashboard/Analytics, so entra quando a rota abre.)
const DashboardPage = lazy(() =>
  import('./presentation/pages/DashboardPage').then((module) => ({ default: module.DashboardPage }))
);
const ExtratoPage = lazy(() =>
  import('./presentation/pages/ExtratoPage').then((module) => ({ default: module.ExtratoPage }))
);
const AnalyticsPage = lazy(() =>
  import('./presentation/pages/AnalyticsPage').then((module) => ({ default: module.AnalyticsPage }))
);
const DiviasPage = lazy(() =>
  import('./presentation/pages/DiviasPage').then((module) => ({ default: module.DiviasPage }))
);
const LancarPage = lazy(() =>
  import('./presentation/pages/LancarPage').then((module) => ({ default: module.LancarPage }))
);
const SettingsPage = lazy(() =>
  import('./presentation/pages/SettingsPage').then((module) => ({ default: module.SettingsPage }))
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      staleTime: 1000 * 60 * 5,
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          <Route element={<AppShell />}>
            <Route index element={<DashboardPage />} />
            <Route path="extrato" element={<ExtratoPage />} />
            <Route path="analytics" element={<AnalyticsPage />} />
            <Route path="dividas" element={<DiviasPage />} />
            <Route path="lancar" element={<LancarPage />} />
            <Route path="configuracoes" element={<SettingsPage />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
