import { HttpClient } from '../http/httpClient';

export interface StatementExportParams {
  month?: string;
  category?: string;
  categoryColumn?: string;
  status?: string;
  search?: string;
  description?: string;
  account?: string;
  payment?: string;
  type?: string;
  amountMin?: string;
  amountMax?: string;
  /** Colunas visíveis, na ordem atual (sem a coluna de ações). */
  columns: string[];
}

export class ApiReportRepository {
  /** Baixa o Extrato como está na tela (colunas + filtros ativos). */
  async downloadStatement(params: StatementExportParams): Promise<Blob> {
    const query = new URLSearchParams();
    if (params.month) query.set('month', params.month);
    if (params.category) query.set('category', params.category);
    if (params.categoryColumn) query.set('category_column', params.categoryColumn);
    if (params.status) query.set('status', params.status);
    if (params.search) query.set('search', params.search);
    if (params.description) query.set('description', params.description);
    if (params.account) query.set('account', params.account);
    if (params.payment) query.set('payment', params.payment);
    if (params.type) query.set('type', params.type);
    if (params.amountMin) query.set('amount_min', params.amountMin);
    if (params.amountMax) query.set('amount_max', params.amountMax);
    query.set('columns', params.columns.join(','));

    return HttpClient.download(`/api/reports/export-excel?${query.toString()}`);
  }
}
