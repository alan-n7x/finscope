import { useQuery } from '@tanstack/react-query';
import { ApiAnalyticsRepository } from '../../infrastructure/repositories/ApiAnalyticsRepository';

const repository = new ApiAnalyticsRepository();

/** Série anual de saldo (realizado + projetado) para o ano informado. */
export function useYearlyBalance(year?: string) {
  return useQuery({
    queryKey: ['yearly-balance', year],
    queryFn: () => repository.getYearlyBalance(year),
  });
}
