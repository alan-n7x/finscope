import React from 'react';
import { CategoryDonutChart } from './CategoryDonutChart';
import { MonthlyTrendChart } from './MonthlyTrendChart';
import { AnnualBalanceCarousel } from './AnnualBalanceCarousel';
import { useAnalytics } from '../../../application/hooks/useAnalytics';
import { currentPeriod } from '../../shared/period';
import { FinancialSummary } from '../../../domain/value-objects/FinancialSummary';

interface AnalyticsSectionProps {
  month: string;
  summary?: FinancialSummary;
}

export const AnalyticsSection: React.FC<AnalyticsSectionProps> = ({ month, summary }) => {
  const { categoryData, totalExpenses } = useAnalytics(month);
  // O card anual é sempre do ano vigente: misturar o ano do seletor com a
  // série anual confundiria leitura e comparação.
  const currentYear = currentPeriod().slice(0, 4);

  return (
    <section className="analytics-section">
      <CategoryDonutChart data={categoryData} totalExpenses={totalExpenses} />
      <MonthlyTrendChart summary={summary} />
      <AnnualBalanceCarousel year={currentYear} />
    </section>
  );
};
