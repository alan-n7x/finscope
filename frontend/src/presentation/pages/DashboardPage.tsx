import React, { lazy, useState } from 'react';
import { useDashboard } from '../../application/hooks/useDashboard';
import { useCashFlow } from '../../application/hooks/useCashFlow';
import { useUpdateAccountBalance } from '../../application/hooks/useUpdateAccountBalance';
import { KpiCardsGrid } from '../features/dashboard/KpiCardsGrid';
import { AccountsGrid } from '../features/dashboard/AccountsGrid';
import { PeriodSelector } from '../features/dashboard/PeriodSelector';
import { currentPeriod } from '../shared/period';
import { DeferredMount } from '../shared/DeferredMount';
import { DailyLimitCard } from '../features/dashboard/DailyLimitCard';

// Recharts pesa ~346 kB: só é importado quando o gráfico se aproxima da tela.
const CashFlowChart = lazy(() =>
  import('../features/dashboard/CashFlowChart').then((module) => ({ default: module.CashFlowChart }))
);

export const DashboardPage: React.FC = () => {
  const [selectedPeriod, setSelectedPeriod] = useState(currentPeriod());
  const { data: dashboardData, isLoading, isFetching } = useDashboard(selectedPeriod);
  const { data: cashFlow, isLoading: cashFlowLoading } = useCashFlow(selectedPeriod);
  const updateBalance = useUpdateAccountBalance();

  const loading = isLoading || isFetching;
  const summary = dashboardData?.summary;
  const isEmpty =
    !loading &&
    summary !== undefined &&
    (summary.income_month ?? 0) === 0 &&
    (summary.expense_month ?? 0) === 0;

  return (
    <div className="page-content">
      <div className="page-header">
        <div className="page-title-group">
          <h1 className="page-title">Visão Geral</h1>
          <p className="page-subtitle">Resumo financeiro do mês</p>
        </div>
        <PeriodSelector value={selectedPeriod} onChange={setSelectedPeriod} />
      </div>

      <KpiCardsGrid summary={summary} selectedPeriod={selectedPeriod} loading={loading} />

      {!isEmpty && <DailyLimitCard summary={summary} loading={loading} />}

      {(!isEmpty || (cashFlow?.has_projection ?? false) || cashFlowLoading) && (
        <DeferredMount>
          <CashFlowChart data={cashFlow} loading={cashFlowLoading} />
        </DeferredMount>
      )}

      {isEmpty ? (
        <div className="empty-state">Nenhum lançamento neste mês.</div>
      ) : (
        <AccountsGrid
          accounts={summary?.accounts}
          loading={loading}
          onUpdateBalance={async (account, balance, date) => {
            await updateBalance.mutateAsync({ account, balance, date });
          }}
        />
      )}
    </div>
  );
};
