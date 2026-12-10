export interface YearlyBalanceDayPoint {
  day: number;
  balance: number;
}

export interface YearlyBalancePoint {
  month: string;
  balance: number;
  is_projected: boolean;
  points: YearlyBalanceDayPoint[];
}

export interface YearlyBalanceSeries {
  year: string;
  items: YearlyBalancePoint[];
}
