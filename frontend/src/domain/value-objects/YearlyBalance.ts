export interface YearlyBalancePoint {
  month: string;
  balance: number;
  is_projected: boolean;
}

export interface YearlyBalanceSeries {
  year: string;
  items: YearlyBalancePoint[];
}
