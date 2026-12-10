from pydantic import BaseModel, Field


class AccountSummary(BaseModel):
    name: str
    type: str
    balance: float
    balance_source: str = "ledger"


class DashboardSummaryResponse(BaseModel):
    month: str
    ref_date: str | None = None
    total_balance: float
    year_income: float = 0
    year_expense: float = 0
    year_net: float = 0
    savings_rate: float = 0
    income_month: float
    expense_month: float
    net_month: float
    projected_final: float
    reserve_min: float
    free_after_reserve: float
    accounts: list[AccountSummary]
    recommended_per_day: float = 0
    spent_today: float = 0
    remaining_today: float = 0
    days_remaining: int = 0
    free_balance: float = 0
    status: str = "NORMAL"


class AnalyticsCategoryItem(BaseModel):
    name: str
    value: float
    percentage: float


class AnalyticsSummaryResponse(BaseModel):
    month: str
    total_expenses: float
    categories: list[AnalyticsCategoryItem]


class YearlyBalancePoint(BaseModel):
    day: int
    balance: float


class YearlyBalanceItem(BaseModel):
    month: str
    balance: float
    is_projected: bool
    points: list[YearlyBalancePoint]


class YearlyBalanceResponse(BaseModel):
    year: str
    items: list[YearlyBalanceItem]


class TransactionItem(BaseModel):
    id: str
    date: str
    month: str
    type: str
    category: str
    description: str
    payment_method: str
    amount: float
    essential: str
    paid: str
    obs: str | None = None
    account: str


class TransactionCreate(BaseModel):
    date: str = Field(description="Data no formato YYYY-MM-DD")
    type: str = Field(default="Despesa", description="Despesa, Receita ou Transferência")
    category: str = Field(default="Outros")
    description: str = Field(default="")
    payment_method: str = Field(default="Pix")
    amount: float = Field(gt=0, description="Valor da transação")
    essential: bool = Field(default=False)
    paid: bool = Field(default=True)
    obs: str | None = None
    account: str = Field(default="Itaú - Conta corrente")


class TransactionUpdate(BaseModel):
    """Atualização parcial de um lançamento; campos omitidos ficam inalterados."""

    date: str | None = Field(default=None, description="Data no formato YYYY-MM-DD")
    type: str | None = Field(default=None, description="Despesa, Receita ou Transferência")
    category: str | None = Field(default=None)
    description: str | None = Field(default=None)
    payment_method: str | None = Field(default=None)
    amount: float | None = Field(default=None, gt=0, description="Valor da transação")
    essential: bool | None = Field(default=None)
    paid: bool | None = Field(default=None)
    obs: str | None = Field(default=None)
    account: str | None = Field(default=None)


class BalanceUpdateRequest(BaseModel):
    balance: float = Field(description="Saldo bancário real da conta (R$)")
    date: str | None = Field(default=None, description="Data do saldo (YYYY-MM-DD); padrão: hoje")


class BalanceUpdateResponse(BaseModel):
    account: str
    balance: float
    date: str
    total_balance: float


class DebtItem(BaseModel):
    id: str
    creditor: str
    type: str
    balance: float
    installment: float
    due_date: str
    priority: str
    status: str


class DebtDeleteResponse(BaseModel):
    id: str
    deleted: bool = True


class CashFlowDay(BaseModel):
    day: int
    date: str
    income: float
    expense: float
    cumulative_income: float
    cumulative_expense: float
    net: float
    realized_balance: float | None = None
    projected_balance: float | None = None


class CashFlowResponse(BaseModel):
    month: str
    days: list[CashFlowDay]
    transition_date: str | None = None
    start_balance: float = 0
    final_projected_balance: float = 0
    has_projection: bool = False


class FilterOptionsResponse(BaseModel):
    categories: list[str]
    payment_methods: list[str]
    accounts: list[str]
    months: list[str]
    types: list[str]


class ImportTransaction(BaseModel):
    id: str
    date: str
    type: str
    description: str
    amount: float
    status: str
    category: str | None = None
    account: str | None = None
    similarity_score: float | None = None
    matched_transaction_id: str | None = None


class BalanceSnapshot(BaseModel):
    date: str
    balance: float


class ImportPreviewResponse(BaseModel):
    transactions: list[ImportTransaction]
    account_guess: str | None = None
    snapshots: list[BalanceSnapshot] = []


class ImportConfirmRequest(BaseModel):
    transactions: list[ImportTransaction]
    snapshots: list[BalanceSnapshot] = []
    account: str | None = None
