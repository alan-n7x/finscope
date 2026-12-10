import { Account } from '../entities/Account';

export interface FinancialSummaryProps {
  month: string;
  ref_date?: string;
  total_balance: number;
  year_income?: number;
  year_expense?: number;
  year_net?: number;
  savings_rate?: number;
  income_month: number;
  expense_month: number;
  net_month: number;
  projected_final: number;
  reserve_min: number;
  free_after_reserve: number;
  accounts: Account[];
  recommended_per_day: number;
  spent_today: number;
  remaining_today: number;
  days_remaining: number;
  free_balance: number;
  status: 'NORMAL' | 'WARNING' | 'EXCEEDED';
}

export class FinancialSummary {
  private props: FinancialSummaryProps;

  constructor(props: FinancialSummaryProps) {
    this.props = props;
  }

  get month(): string { return this.props.month; }
  get ref_date(): string | undefined { return this.props.ref_date; }
  get total_balance(): number { return this.props.total_balance; }
  get year_income(): number { return this.props.year_income ?? 0; }
  get year_expense(): number { return this.props.year_expense ?? 0; }
  get year_net(): number { return this.props.year_net ?? 0; }
  get savings_rate(): number { return this.props.savings_rate ?? 0; }
  get income_month(): number { return this.props.income_month; }
  get expense_month(): number { return this.props.expense_month; }
  get net_month(): number { return this.props.net_month; }
  get projected_final(): number { return this.props.projected_final; }
  get reserve_min(): number { return this.props.reserve_min; }
  get free_after_reserve(): number { return this.props.free_after_reserve; }
  get accounts(): Account[] { return this.props.accounts; }
  get recommended_per_day(): number { return this.props.recommended_per_day ?? 0; }
  get spent_today(): number { return this.props.spent_today ?? 0; }
  get remaining_today(): number { return this.props.remaining_today ?? 0; }
  get days_remaining(): number { return this.props.days_remaining ?? 0; }
  get free_balance(): number { return this.props.free_balance ?? 0; }
  get status(): 'NORMAL' | 'WARNING' | 'EXCEEDED' { return this.props.status ?? 'NORMAL'; }
}
