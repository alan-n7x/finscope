import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ApiDashboardRepository } from '../../infrastructure/repositories/ApiDashboardRepository';
import { GetDashboardSummaryUseCase } from '../use-cases/GetDashboardSummaryUseCase';
import { DeleteDebtUseCase } from '../use-cases/DeleteDebtUseCase';

const repository = new ApiDashboardRepository();
const getDashboardUseCase = new GetDashboardSummaryUseCase(repository);
const deleteDebtUseCase = new DeleteDebtUseCase(repository);

export function useDashboard(month?: string, date?: string) {
  return useQuery({
    queryKey: ['dashboard', month, date],
    queryFn: () => getDashboardUseCase.execute(month, date),
  });
}

export function useDeleteDebt() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (id: string) => deleteDebtUseCase.execute(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
  });
}
