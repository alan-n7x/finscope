import type {
  AnalyticsSummaryDTO,
  IAnalyticsRepository,
} from '../../domain/repositories/IAnalyticsRepository';
import type { YearlyBalanceSeries } from '../../domain/value-objects/YearlyBalance';
import { HttpClient } from '../http/httpClient';

export class ApiAnalyticsRepository implements IAnalyticsRepository {
  async getSummary(month?: string): Promise<AnalyticsSummaryDTO> {
    const query = month ? `?month=${encodeURIComponent(month)}` : '';
    return HttpClient.get<AnalyticsSummaryDTO>(`/api/analytics/summary${query}`);
  }

  async getYearlyBalance(year?: string): Promise<YearlyBalanceSeries> {
    const query = year ? `?year=${encodeURIComponent(year)}` : '';
    return HttpClient.get<YearlyBalanceSeries>(`/api/analytics/yearly${query}`);
  }
}
