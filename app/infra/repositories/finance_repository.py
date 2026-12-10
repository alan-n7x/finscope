from __future__ import annotations

import datetime
import unicodedata
from decimal import Decimal
from typing import Any, List, Optional
import uuid

from sqlalchemy import select, func, desc, or_, case, and_, not_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.infra.db.models import (
    Account,
    AccountBalanceSnapshot,
    Category,
    Debt,
    DebtPriority,
    DebtStatus,
    Transaction,
    TransactionType,
    TransactionStatus,
)
from app.services.daily_limit import compute_daily_limit
from app.services.cash_balance import compute_cash_balance

# Categoria que marca movimentação entre contas do próprio titular. Ela não
# representa consumo, receita nem obrigação nova, então fica fora dos agregados
# de receita/despesa, do gasto do dia e das pendências do limite diário.
INTERNAL_TRANSFER_CATEGORY = "Transferência interna"
FALLBACK_CATEGORY = "Outros"
# Cobre "recebido" e "recebida" (concordância com "transferência"/"pix").
RECEIVED_TRANSFER_PATTERN = "%recebid%"


def _balance_delta_case():
    """Variação de saldo por lançamento — regra única para todo o repositório.

    Receita soma, despesa subtrai e transferência soma/subtrai conforme a
    descrição indicar entrada ("recebido/recebida"). Usada tanto no saldo por
    conta quanto na série diária, para que gráfico e saldo real nunca divirjam.
    """
    incoming = Transaction.description.ilike(RECEIVED_TRANSFER_PATTERN)
    return case(
        (Transaction.type == TransactionType.INCOME, Transaction.amount),
        (Transaction.type == TransactionType.EXPENSE, -Transaction.amount),
        (
            and_(Transaction.type == TransactionType.TRANSFER, incoming),
            Transaction.amount,
        ),
        (
            and_(Transaction.type == TransactionType.TRANSFER, not_(incoming)),
            -Transaction.amount,
        ),
        else_=Decimal("0.00"),
    )


def _resolve_month_range(month: Optional[str]) -> tuple[str, datetime.date, datetime.date]:
    """Resolve um mês ``YYYY-MM`` no intervalo [primeiro dia, mês seguinte).

    Args:
        month: Mês alvo; quando omitido, usa o mês corrente.

    Raises:
        ValueError: Quando o formato não é ``YYYY-MM`` ou o mês é inválido.

    Returns:
        Tupla com o mês normalizado, data inicial (inclusiva) e final (exclusiva).
    """
    if month is None:
        start = datetime.date.today().replace(day=1)
    else:
        try:
            year_str, month_str = month.split("-")
            if len(year_str) != 4 or len(month_str) != 2:
                raise ValueError
            start = datetime.date(int(year_str), int(month_str), 1)
        except (ValueError, AttributeError) as exc:
            raise ValueError("Use o mês no formato YYYY-MM (ex.: 2026-11).") from exc

    if start.month == 12:
        end = datetime.date(start.year + 1, 1, 1)
    else:
        end = datetime.date(start.year, start.month + 1, 1)
    return start.strftime("%Y-%m"), start, end



# Busca textual sem acento: o frontend normaliza (NFD) os filtros de coluna,
# então o backend precisa da mesma semântica — senão "farmac" não acha
# "Farmácia" e o export diverge da tabela.
_ACCENT_CHARS = (
    "áàâãäéèêëíìîïóòôõöúùûüçÁÀÂÃÄÉÈÊËÍÌÎÏÓÒÔÕÖÚÙÛÜÇ"
)
_PLAIN_CHARS = "aaaaaeeeeiiiiooooouuuucAAAAAEEEEIIIIOOOOOUUUUC"


def _unaccented(column):
    """Expressão SQL que remove acentos de uma coluna (via translate)."""
    return func.translate(column, _ACCENT_CHARS, _PLAIN_CHARS)


def _like_pattern(value: str) -> str:
    """Padrão ILIKE sem acento, espelhando a normalização feita no frontend."""
    normalized = unicodedata.normalize("NFD", value)
    normalized = "".join(
        char for char in normalized if unicodedata.category(char) != "Mn"
    )
    return f"%{normalized}%"


def _exclude_internal_transfers():
    """Monta a condição SQL que ignora transferências entre contas próprias.

    Returns:
        Expressão SQLAlchemy verdadeira para lançamentos sem categoria ou com
        categoria diferente de `INTERNAL_TRANSFER_CATEGORY`.
    """
    return or_(
        Category.name.is_(None),
        Category.name != INTERNAL_TRANSFER_CATEGORY,
    )


class FinanceRepository:
    """Consultas agregadas do ledger; única porta de leitura financeira da API."""

    def __init__(self, session: AsyncSession) -> None:
        """Vincula o repositório a uma sessão assíncrona existente.

        Args:
            session: Sessão SQLAlchemy da requisição atual.
        """
        self.session = session

    async def update_account_balance(
        self,
        account_name: str,
        balance: Decimal,
        snapshot_date: datetime.date,
    ) -> dict[str, Any]:
        """Registra o saldo bancário real da conta como snapshot (upsert).

        O snapshot ancora o saldo do dashboard: a partir dele, o repositório
        soma apenas os lançamentos posteriores. É o equivalente ao "Saldo
        bancário atual" da planilha e serve para contas sem extrato
        importável (ex.: Mercado Livre/Pay).

        Args:
            account_name: Nome da conta (ex.: "Mercado Pago").
            balance: Saldo real informado pelo usuário.
            snapshot_date: Data do saldo (YYYY-MM-DD).

        Raises:
            ValueError: Quando a conta não existe ou está inativa.

        Returns:
            Dicionário com conta, saldo registrado e data do snapshot.
        """
        acc_stmt = select(Account).where(
            Account.name == account_name,
            Account.is_active.is_(True),
        )
        acc_res = await self.session.execute(acc_stmt)
        account = acc_res.scalar_one_or_none()
        if account is None:
            raise ValueError(f"Conta não encontrada ou inativa: {account_name}")

        snap_stmt = select(AccountBalanceSnapshot).where(
            AccountBalanceSnapshot.account_id == account.id,
            AccountBalanceSnapshot.snapshot_date == snapshot_date,
        )
        snap_res = await self.session.execute(snap_stmt)
        snapshot = snap_res.scalar_one_or_none()

        if snapshot is None:
            snapshot = AccountBalanceSnapshot(
                account_id=account.id,
                snapshot_date=snapshot_date,
                balance=balance,
            )
            self.session.add(snapshot)
        else:
            snapshot.balance = balance

        await self.session.commit()
        return {
            "account": account.name,
            "balance": float(balance),
            "date": snapshot_date.isoformat(),
        }

    async def _sum_posted_amount(
        self,
        tx_type: TransactionType,
        start: datetime.date,
        end_inclusive: datetime.date,
    ) -> Decimal:
        """Soma lançamentos POSTED de um tipo no intervalo (sem transferências internas).

        Args:
            tx_type: Tipo do lançamento (INCOME ou EXPENSE).
            start: Primeiro dia do intervalo (inclusive).
            end_inclusive: Último dia do intervalo (inclusive).

        Returns:
            Total em reais, com zero quando não há lançamentos.
        """
        stmt = (
            select(func.coalesce(func.sum(Transaction.amount), Decimal("0.00")))
            .select_from(Transaction)
            .outerjoin(Category, Transaction.category_id == Category.id)
            .where(
                Transaction.type == tx_type,
                Transaction.status == TransactionStatus.POSTED,
                Transaction.date >= start,
                Transaction.date <= end_inclusive,
                _exclude_internal_transfers(),
            )
        )
        return (await self.session.execute(stmt)).scalar_one()

    async def _accounts_balance_series(
        self, start: datetime.date, end: datetime.date
    ) -> dict[datetime.date, Decimal]:
        """Saldo total por dia no intervalo, respeitando snapshots bancários.

        Mesma regra de `_accounts_balance_at`, mas calculada em uma passada:
        cada snapshot redefine o saldo da conta naquele dia (lançamentos do
        próprio dia já estão nele); entre snapshots o saldo anda com o ledger.
        Sem isso, reconstruir "de trás para frente" a partir do saldo final
        ignora os snapshots do meio do mês e desloca a curva.

        Args:
            start: Primeiro dia do intervalo (inclusive).
            end: Último dia do intervalo (inclusive).

        Returns:
            Mapa data -> saldo total consolidado.
        """
        accounts = (
            await self.session.execute(
                select(Account).where(Account.is_active == True)
            )
        ).scalars().all()
        if not accounts:
            return {}

        account_ids = [account.id for account in accounts]
        snapshots = (
            await self.session.execute(
                select(
                    AccountBalanceSnapshot.account_id,
                    AccountBalanceSnapshot.snapshot_date,
                    AccountBalanceSnapshot.balance,
                )
                .where(
                    AccountBalanceSnapshot.account_id.in_(account_ids),
                    AccountBalanceSnapshot.snapshot_date <= end,
                )
                .order_by(AccountBalanceSnapshot.snapshot_date)
            )
        ).all()
        net_rows = (
            await self.session.execute(
                select(
                    Transaction.account_id,
                    Transaction.date,
                    func.coalesce(func.sum(_balance_delta_case()), Decimal("0.00")),
                )
                .where(
                    Transaction.status == TransactionStatus.POSTED,
                    Transaction.account_id.in_(account_ids),
                    Transaction.date <= end,
                )
                .group_by(Transaction.account_id, Transaction.date)
            )
        ).all()

        snapshots_by_account: dict[uuid.UUID, dict[datetime.date, Decimal]] = {}
        for account_id, snapshot_date, balance in snapshots:
            snapshots_by_account.setdefault(account_id, {})[snapshot_date] = balance

        nets: dict[tuple[uuid.UUID, datetime.date], Decimal] = {
            (account_id, tx_date): total for account_id, tx_date, total in net_rows
        }

        # Saldo de cada conta no dia anterior ao intervalo: último snapshot
        # anterior + ledger posterior, ou saldo inicial + ledger.
        day_before = start - datetime.timedelta(days=1)
        current: dict[uuid.UUID, Decimal] = {}
        for account in accounts:
            account_snaps = snapshots_by_account.get(account.id, {})
            prior = [day for day in account_snaps if day <= day_before]
            ledger_before = sum(
                (
                    total
                    for (acc_id, tx_date), total in nets.items()
                    if acc_id == account.id
                    and tx_date <= day_before
                    and (not prior or tx_date > max(prior))
                ),
                Decimal("0.00"),
            )
            base = account_snaps[max(prior)] if prior else account.initial_balance
            current[account.id] = base + ledger_before

        series: dict[datetime.date, Decimal] = {}
        day = start
        while day <= end:
            for account in accounts:
                snapshot_balance = snapshots_by_account.get(account.id, {}).get(day)
                if snapshot_balance is not None:
                    # Snapshot manda: já inclui o movimento do próprio dia.
                    current[account.id] = snapshot_balance
                else:
                    current[account.id] += nets.get((account.id, day), Decimal("0.00"))
            series[day] = sum(current.values(), Decimal("0.00"))
            day += datetime.timedelta(days=1)

        return series

    async def get_dashboard_summary(self, month: Optional[str] = None, date: Optional[str] = None) -> dict[str, Any]:
        """Calcula o resumo do dashboard na data de referência.

        Saldo por conta prefere o snapshot bancário mais recente + ledger
        posterior; receitas/despesas consideram POSTED até a data de referência.
        Os agregados de receita/despesa do mês, o gasto do dia e as pendências
        do limite diário ignoram lançamentos na categoria `Transferência
        interna`, pois movimentação entre contas do próprio titular não é
        consumo nem obrigação nova.

        Args:
            month: Mês alvo no formato YYYY-MM (usa o último dia ou hoje).
            date: Data de referência no formato YYYY-MM-DD (precede `month`).

        Returns:
            Dicionário com saldos, agregados do mês, limite diário e contas.
        """
        # Resolve a data de referencia: usa 'date' se fornecido, senao extrai do 'month', senao hoje
        today = datetime.date.today()
        if date:
            try:
                ref_date = datetime.date.fromisoformat(date)
            except ValueError:
                ref_date = today
        elif month:
            try:
                year_m, month_m = month.split("-")
                y, m = int(year_m), int(month_m)
                # Ultimo dia do mes solicitado; se for o mes corrente usa hoje
                if m == 12:
                    last_day_of_month = datetime.date(y, 12, 31)
                else:
                    last_day_of_month = datetime.date(y, m + 1, 1) - datetime.timedelta(days=1)
                ref_date = min(last_day_of_month, today)
            except (ValueError, AttributeError):
                ref_date = today
        else:
            ref_date = today

        target_month = ref_date.strftime("%Y-%m")

        # 1. Contas e Saldos Calculados via Ledger
        accounts_list, total_balance = await self._accounts_balance_at(ref_date)

        # 2. Receitas e Despesas do mes da data de referencia
        year_str, month_str = target_month.split("-")
        start_date = datetime.date(int(year_str), int(month_str), 1)
        if int(month_str) == 12:
            end_date = datetime.date(int(year_str) + 1, 1, 1)
        else:
            end_date = datetime.date(int(year_str), int(month_str) + 1, 1)
        # Receitas/despesas consideram apenas ate a data de referencia dentro do mes
        cutoff_date = min(ref_date, end_date - datetime.timedelta(days=1))

        income_month = await self._sum_posted_amount(
            TransactionType.INCOME, start_date, cutoff_date
        )
        expense_month = await self._sum_posted_amount(
            TransactionType.EXPENSE, start_date, cutoff_date
        )

        # Agregados do ano até a data de referência: base da taxa de poupança.
        year_start_date = datetime.date(ref_date.year, 1, 1)
        year_income = await self._sum_posted_amount(
            TransactionType.INCOME, year_start_date, ref_date
        )
        year_expense = await self._sum_posted_amount(
            TransactionType.EXPENSE, year_start_date, ref_date
        )
        year_net = year_income - year_expense
        savings_rate = (
            round(float(year_net / year_income * 100), 1) if year_income > 0 else 0.0
        )

        reserve_min = Decimal("310.00")
        projected_final = total_balance + income_month - expense_month
        free_after_reserve = projected_final - reserve_min

        # 3. Limite diario recomendado (compromissos pendentes do mes alvo)
        pending_stmt = (
            select(func.coalesce(func.sum(Transaction.amount), Decimal("0.00")))
            .select_from(Transaction)
            .outerjoin(Category, Transaction.category_id == Category.id)
            .where(
                Transaction.type == TransactionType.EXPENSE,
                Transaction.status == TransactionStatus.PENDING,
                Transaction.date >= start_date,
                Transaction.date < end_date,
                _exclude_internal_transfers(),
            )
        )
        pending_res = await self.session.execute(pending_stmt)
        pending_month = pending_res.scalar_one()

        spent_day_stmt = (
            select(func.coalesce(func.sum(Transaction.amount), Decimal("0.00")))
            .select_from(Transaction)
            .outerjoin(Category, Transaction.category_id == Category.id)
            .where(
                Transaction.type == TransactionType.EXPENSE,
                Transaction.status == TransactionStatus.POSTED,
                Transaction.date == ref_date,
                _exclude_internal_transfers(),
            )
        )
        spent_day_res = await self.session.execute(spent_day_stmt)
        spent_ref_day = spent_day_res.scalar_one()

        daily_limit = compute_daily_limit(
            total_balance=float(total_balance),
            pending_month=float(pending_month),
            spent_ref_day=float(spent_ref_day),
            ref_date=ref_date,
            target_month=target_month,
        )

        return {
            "month": target_month,
            "ref_date": ref_date.isoformat(),
            "total_balance": round(float(total_balance), 2),
            "year_income": round(float(year_income), 2),
            "year_expense": round(float(year_expense), 2),
            "year_net": round(float(year_net), 2),
            "savings_rate": savings_rate,
            "income_month": round(float(income_month), 2),
            "expense_month": round(float(expense_month), 2),
            "net_month": round(float(income_month - expense_month), 2),
            "projected_final": round(float(projected_final), 2),
            "reserve_min": round(float(reserve_min), 2),
            "free_after_reserve": round(float(free_after_reserve), 2),
            "accounts": accounts_list,
            **daily_limit,
        }

    async def _accounts_balance_at(
        self, ref_date: datetime.date
    ) -> tuple[list[dict[str, Any]], Decimal]:
        """Saldos por conta e total na data de referência (snapshot + ledger).

        Prefere o snapshot bancário mais recente (<= ref_date) e soma o ledger
        posterior; sem snapshot, parte do saldo inicial + ledger até a data.
        Extraído do dashboard para que o gráfico anual use a mesma fórmula.

        Returns:
            Tupla com a lista de contas (dicts) e o saldo total consolidado.
        """
        acc_stmt = select(Account).where(Account.is_active == True).order_by(Account.name)
        acc_res = await self.session.execute(acc_stmt)
        accounts = acc_res.scalars().all()

        accounts_list = []
        total_balance = Decimal("0.00")

        for acc in accounts:
            # Preferencia 1: snapshot mais recente (saldo bancario real confirmado)
            snap_stmt = (
                select(AccountBalanceSnapshot)
                .where(
                    AccountBalanceSnapshot.account_id == acc.id,
                    AccountBalanceSnapshot.snapshot_date <= ref_date,
                )
                .order_by(desc(AccountBalanceSnapshot.snapshot_date))
                .limit(1)
            )
            snap_res = await self.session.execute(snap_stmt)
            latest_snapshot = snap_res.scalar_one_or_none()

            if latest_snapshot is not None:
                # Usa o saldo real do banco + lancamentos POSTERIORES ao snapshot e ATE ref_date
                post_snap_stmt = select(
                    func.coalesce(
                        func.sum(_balance_delta_case()),
                        Decimal("0.00"),
                    )
                ).where(
                    Transaction.account_id == acc.id,
                    Transaction.status == TransactionStatus.POSTED,
                    Transaction.date > latest_snapshot.snapshot_date,
                    Transaction.date <= ref_date,
                )
                post_snap_res = await self.session.execute(post_snap_stmt)
                acc_balance = latest_snapshot.balance + post_snap_res.scalar_one()
                balance_source = "snapshot"
            else:
                # Fallback: initial_balance + lancamentos POSTED ate ref_date
                bal_stmt = select(
                    func.coalesce(
                        func.sum(_balance_delta_case()),
                        Decimal("0.00"),
                    )
                ).where(
                    Transaction.account_id == acc.id,
                    Transaction.status == TransactionStatus.POSTED,
                    Transaction.date <= ref_date,
                )
                bal_res = await self.session.execute(bal_stmt)
                acc_balance = bal_res.scalar_one() + acc.initial_balance
                balance_source = "ledger"

            accounts_list.append({
                "name": acc.name,
                "type": acc.type.value if hasattr(acc.type, "value") else str(acc.type),
                "balance": float(acc_balance),
                "balance_source": balance_source,
            })
            total_balance += acc_balance

        return accounts_list, total_balance

    async def get_yearly_balance(
        self, year: Optional[str] = None, today: Optional[datetime.date] = None
    ) -> dict[str, Any]:
        """Saldo total ao fechamento de cada mês do ano (realizado + projetado).

        Meses já fechados e o mês corrente usam o saldo realizado (snapshot +
        ledger). Meses futuros são projetados a partir do último saldo
        realizado, somando o líquido dos lançamentos PENDING do próprio mês —
        a mesma semântica da projeção do fluxo de caixa. Sempre devolve os 12
        meses, mesmo com ano vazio (a linha fica reta no saldo inicial).

        Args:
            year: Ano no formato ``YYYY``; quando omitido, usa o corrente.
            today: Data que define "hoje" (injetável em testes).

        Raises:
            ValueError: Quando o ano não está no formato esperado.

        Returns:
            Dicionário com ``year`` e 12 itens (mês, saldo, flag de projeção).
        """
        ref_today = today or datetime.date.today()
        if year is None:
            target_year = ref_today.year
        else:
            try:
                target_year = int(str(year))
                if not 1900 <= target_year <= 9999:
                    raise ValueError
            except (ValueError, TypeError) as exc:
                raise ValueError("Use o ano no formato YYYY (ex.: 2026).") from exc

        items = []
        # Encadeia a projeção: cada mês futuro parte do fechamento do anterior.
        running_balance: Optional[float] = None

        for month in range(1, 13):
            month_key = f"{target_year:04d}-{month:02d}"
            month_first = datetime.date(target_year, month, 1)

            if month_first > ref_today.replace(day=1):
                # Mês futuro: projeta a partir do fechamento do mês anterior.
                if running_balance is None:
                    _, total = await self._accounts_balance_at(ref_today)
                    running_balance = float(total)
                flow = await self._month_cash_flow(
                    month_key, ref_today, anchor_override=running_balance
                )
                points = [
                    {"day": day["day"], "balance": round(day["projected_balance"], 2)}
                    for day in flow["days"]
                ]
                is_projected = True
            elif (target_year, month) == (ref_today.year, ref_today.month):
                # Mês corrente: realizado até hoje.
                flow = await self._month_cash_flow(month_key, ref_today)
                points = [
                    {"day": day["day"], "balance": round(day["realized_balance"], 2)}
                    for day in flow["days"]
                    if day["day"] <= ref_today.day
                ]
                is_projected = False
            else:
                # Mês fechado: realizado no mês inteiro.
                flow = await self._month_cash_flow(month_key, ref_today)
                points = [
                    {"day": day["day"], "balance": round(day["realized_balance"], 2)}
                    for day in flow["days"]
                ]
                is_projected = False

            balance = points[-1]["balance"] if points else 0.0
            running_balance = balance
            items.append({
                "month": month_key,
                "balance": balance,
                "is_projected": is_projected,
                "points": points,
            })

        return {"year": str(target_year), "items": items}

    async def get_analytics_summary(self, month: Optional[str] = None) -> dict[str, Any]:
        """Agrega as despesas confirmadas do mês por categoria.

        Considera apenas lançamentos `EXPENSE` com status `POSTED` dentro do
        mês alvo e ignora `Transferência interna`, que é movimentação entre
        contas do próprio titular. Lançamentos sem categoria entram em `Outros`.

        Args:
            month: Mês no formato ``YYYY-MM``; quando omitido, usa o corrente.

        Raises:
            ValueError: Quando o mês não está no formato esperado.

        Returns:
            Dicionário com mês, total de despesas e categorias ordenadas por
            valor decrescente (nome, valor e percentual).
        """
        target_month, start_date, end_date = _resolve_month_range(month)

        total_expr = func.coalesce(func.sum(Transaction.amount), Decimal("0.00"))
        stmt = (
            select(Category.name, total_expr)
            .select_from(Transaction)
            .outerjoin(Category, Transaction.category_id == Category.id)
            .where(
                Transaction.type == TransactionType.EXPENSE,
                Transaction.status == TransactionStatus.POSTED,
                Transaction.date >= start_date,
                Transaction.date < end_date,
                _exclude_internal_transfers(),
            )
            .group_by(Category.name)
        )
        rows = (await self.session.execute(stmt)).all()

        # Categoria nula e a categoria "Outros" representam o mesmo grupo.
        totals: dict[str, Decimal] = {}
        for name, value in rows:
            key = name or FALLBACK_CATEGORY
            totals[key] = totals.get(key, Decimal("0.00")) + value

        total_expenses = sum(totals.values(), Decimal("0.00"))
        categories = []
        for name, value in sorted(
            totals.items(), key=lambda item: (-item[1], item[0])
        ):
            percentage = (
                (value / total_expenses) * 100
                if total_expenses > 0
                else Decimal("0.00")
            )
            categories.append(
                {
                    "name": name,
                    "value": round(float(value), 2),
                    "percentage": round(float(percentage), 1),
                }
            )

        return {
            "month": target_month,
            "total_expenses": round(float(total_expenses), 2),
            "categories": categories,
        }

    async def get_filter_options(self) -> dict[str, Any]:
        """Lista valores distintos para os filtros da UI (categorias, contas, meses...).

        Returns:
            Dicionário com categorias, formas de pagamento, contas, meses e tipos.
        """
        cat_stmt = select(Category.name).order_by(Category.name)
        cat_res = await self.session.execute(cat_stmt)
        categories = cat_res.scalars().all()

        acc_stmt = select(Account.name).order_by(Account.name)
        acc_res = await self.session.execute(acc_stmt)
        accounts = acc_res.scalars().all()

        pay_stmt = select(Transaction.payment_method).distinct()
        pay_res = await self.session.execute(pay_stmt)
        payment_methods = [p for p in pay_res.scalars().all() if p]

        # Extrai meses únicos existentes nas transações
        months_stmt = select(
            func.to_char(Transaction.date, "YYYY-MM").label("month_str")
        ).distinct().order_by(desc("month_str"))
        months_res = await self.session.execute(months_stmt)
        months = months_res.scalars().all()

        return {
            "categories": sorted(list(categories)),
            "payment_methods": sorted(list(set(payment_methods))),
            "accounts": sorted(list(accounts)),
            "months": list(months) if months else [datetime.date.today().strftime("%Y-%m")],
            "types": ["Despesa", "Receita", "Transferência"],
        }

    async def list_transactions(
        self,
        month: Optional[str] = None,
        category: Optional[str] = None,
        search: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 200,
        description: Optional[str] = None,
        account: Optional[str] = None,
        payment_method: Optional[str] = None,
        tx_type: Optional[str] = None,
        amount_min: Optional[float] = None,
        amount_max: Optional[float] = None,
        category_column: Optional[str] = None,
    ) -> List[dict[str, Any]]:
        """Lista lançamentos com filtros opcionais, mais recentes primeiro.

        Args:
            month: Filtra pelo mês no formato YYYY-MM.
            category: Substring da categoria (case-insensitive).
            search: Substring da descrição ou observações.
            status: "Sim" (POSTED) ou "Não"/"Nao" (PENDING).
            limit: Máximo de itens (o endpoint limita a 500).
            description: Substring apenas da descrição (filtro de coluna).
            account: Substring do nome da conta.
            payment_method: Substring da forma de pagamento.
            tx_type: Despesa, Receita ou Transferência (aceita sem acento).
            amount_min: Valor mínimo (inclusive).
            amount_max: Valor máximo (inclusive).
            category_column: Filtro de coluna de categoria, combinado em E com
                `category` (a UI tem os dois controles).

        Returns:
            Lançamentos serializados para exibição, com conta e categoria resolvidas.
        """
        stmt = (
            select(Transaction)
            .options(selectinload(Transaction.account), selectinload(Transaction.category))
            .order_by(desc(Transaction.date), desc(Transaction.created_at))
        )

        if month:
            year_str, month_str = month.split("-")
            start_date = datetime.date(int(year_str), int(month_str), 1)
            if int(month_str) == 12:
                end_date = datetime.date(int(year_str) + 1, 1, 1)
            else:
                end_date = datetime.date(int(year_str), int(month_str) + 1, 1)
            stmt = stmt.where(Transaction.date >= start_date, Transaction.date < end_date)

        if category:
            stmt = stmt.join(Transaction.category).where(
                _unaccented(Category.name).ilike(_like_pattern(category))
            )

        if status:
            if status.lower() == "sim":
                stmt = stmt.where(Transaction.status == TransactionStatus.POSTED)
            elif status.lower() == "não" or status.lower() == "nao":
                stmt = stmt.where(Transaction.status == TransactionStatus.PENDING)

        if search:
            q = f"%{search}%"
            stmt = stmt.where(
                or_(
                    Transaction.description.ilike(q),
                    Transaction.notes.ilike(q),
                )
            )

        if category_column:
            stmt = stmt.join(Transaction.category).where(
                _unaccented(Category.name).ilike(_like_pattern(category_column))
            )

        if description:
            stmt = stmt.where(
                _unaccented(Transaction.description).ilike(_like_pattern(description))
            )

        if account:
            stmt = stmt.join(Transaction.account).where(
                _unaccented(Account.name).ilike(_like_pattern(account))
            )

        if payment_method:
            stmt = stmt.where(
                _unaccented(Transaction.payment_method).ilike(
                    _like_pattern(payment_method)
                )
            )

        if tx_type:
            type_map = {
                "despesa": TransactionType.EXPENSE,
                "receita": TransactionType.INCOME,
                "transferencia": TransactionType.TRANSFER,
                "transferência": TransactionType.TRANSFER,
            }
            mapped = type_map.get(tx_type.strip().lower())
            if mapped is not None:
                stmt = stmt.where(Transaction.type == mapped)

        if amount_min is not None:
            stmt = stmt.where(Transaction.amount >= Decimal(str(amount_min)))
        if amount_max is not None:
            stmt = stmt.where(Transaction.amount <= Decimal(str(amount_max)))

        stmt = stmt.limit(limit)
        res = await self.session.execute(stmt)
        txs = res.scalars().all()

        return [self._serialize_transaction(t) for t in txs]

    async def get_transaction(self, transaction_id: str) -> Optional[dict[str, Any]]:
        """Busca um lançamento pelo id, com conta e categoria resolvidas.

        Args:
            transaction_id: UUID do lançamento em formato string.

        Returns:
            Lançamento serializado ou None quando o id é inválido/inexistente.
        """
        try:
            tx_uuid = uuid.UUID(transaction_id)
        except (ValueError, AttributeError, TypeError):
            return None

        stmt = (
            select(Transaction)
            .options(selectinload(Transaction.account), selectinload(Transaction.category))
            .where(Transaction.id == tx_uuid)
        )
        res = await self.session.execute(stmt)
        transaction = res.scalar_one_or_none()
        if transaction is None:
            return None
        return self._serialize_transaction(transaction)

    @staticmethod
    def _serialize_transaction(transaction: Transaction) -> dict[str, Any]:
        """Converte a entidade para o formato de exibição da API.

        Args:
            transaction: Lançamento com conta/categoria carregadas.

        Returns:
            Dicionário com datas ISO, tipo em português e valores float.
        """
        type_display = "Despesa"
        if transaction.type == TransactionType.INCOME:
            type_display = "Receita"
        elif transaction.type == TransactionType.TRANSFER:
            type_display = "Transferência"

        return {
            "id": str(transaction.id),
            "date": transaction.date.strftime("%Y-%m-%d"),
            "month": transaction.date.strftime("%Y-%m"),
            "type": type_display,
            "category": transaction.category.name if transaction.category else "Outros",
            "description": transaction.description,
            "payment_method": transaction.payment_method,
            "amount": float(transaction.amount),
            "essential": "Sim" if transaction.is_essential else "Não",
            "paid": "Sim" if transaction.status == TransactionStatus.POSTED else "Não",
            "obs": transaction.notes or "",
            "account": transaction.account.name if transaction.account else "Itaú - Conta corrente",
        }

    async def list_debts(self) -> List[dict[str, Any]]:
        """Lista dívidas ordenadas pelo maior saldo devedor.

        Returns:
            Dívidas serializadas com prioridade em português e vencimento.
        """
        stmt = select(Debt).order_by(desc(Debt.current_balance))
        res = await self.session.execute(stmt)
        debts = res.scalars().all()

        results = []
        for d in debts:
            priority_str = "Média"
            if d.priority == DebtPriority.HIGH:
                priority_str = "Alta"
            elif d.priority == DebtPriority.CRITICAL:
                priority_str = "Crítica"
            elif d.priority == DebtPriority.LOW:
                priority_str = "Baixa"

            results.append({
                "id": str(d.id),
                "creditor": d.creditor,
                "type": d.debt_type,
                "balance": float(d.current_balance),
                "installment": float(d.installment_amount),
                "due_date": f"Dia {d.due_day}" if d.due_day else "",
                "priority": priority_str,
                "status": d.status.value if hasattr(d.status, "value") else str(d.status),
            })
        return results

    async def get_cash_flow(
        self, month: Optional[str] = None, date: Optional[str] = None
    ) -> dict[str, Any]:
        """Agrega lancamentos por dia do mes alvo com saldo realizado/projetado.

        Mantem os campos historicos (entradas/saidas confirmadas por dia e
        acumulados) e adiciona a serie de saldos: realized usa apenas
        POSTED ate o dia de transicao; projected parte desse ponto e
        incorpora PENDING pela data do lancamento. Transferencias nao entram
        nos agregados de receita/despesa (nao sao consumo), mas movimentam
        saldo e por isso entram na serie, conforme a direcao da descricao.

        Args:
            month: Mês alvo no formato YYYY-MM.
            date: Data de referência no formato YYYY-MM-DD (define o mês alvo).

        Returns:
            Dicionário com dias, data de transição, saldo inicial, projeção
            final e flag de projeção existente.
        """
        today = datetime.date.today()
        if date:
            try:
                ref = datetime.date.fromisoformat(date)
            except ValueError:
                ref = today
            target_month = ref.strftime("%Y-%m")
        elif month:
            try:
                datetime.date(int(month.split("-")[0]), int(month.split("-")[1]), 1)
                target_month = month
            except (ValueError, IndexError, AttributeError):
                target_month = today.strftime("%Y-%m")
        else:
            target_month = today.strftime("%Y-%m")

        return await self._month_cash_flow(target_month, today)

    async def _month_cash_flow(
        self,
        target_month: str,
        today: datetime.date,
        anchor_override: Optional[float] = None,
    ) -> dict[str, Any]:
        """Fluxo de caixa de um mês com "hoje" injetável.

        Extraído de `get_cash_flow` para que a série anual reutilize exatamente
        a mesma conta (e receba uma data de referência controlada nos testes).

        Args:
            target_month: Mês normalizado no formato YYYY-MM.
            today: Data que define realizado x projetado.
            anchor_override: Saldo âncora já calculado (encadeia a projeção de
                meses futuros a partir do fechamento do mês anterior).

        Returns:
            Mesmo dicionário devolvido por `get_cash_flow`.
        """
        year, mon = int(target_month.split("-")[0]), int(target_month.split("-")[1])
        start_date = datetime.date(year, mon, 1)
        if mon == 12:
            end_date = datetime.date(year + 1, 1, 1)
        else:
            end_date = datetime.date(year, mon + 1, 1)
        last_day = (end_date - datetime.timedelta(days=1)).day

        async def _net_by_day(status: TransactionStatus) -> dict[int, float]:
            """Variação líquida do saldo total por dia do mês, para um status.

            Usa a MESMA regra do saldo por conta: receita soma, despesa
            subtrai e transferência soma/subtrai conforme "recebido" na
            descrição. Transferência não é consumo (fica fora dos agregados de
            receita/despesa), mas movimenta saldo — e a série precisa refletir
            isso, senão o gráfico descola do saldo real antes da transição.

            Args:
                status: POSTED (realizado) ou PENDING (projetado).

            Returns:
                Mapa dia do mês -> variação líquida do saldo em reais.
            """
            stmt = (
                select(
                    Transaction.date,
                    func.coalesce(func.sum(_balance_delta_case()), Decimal("0.00")),
                )
                .where(
                    Transaction.status == status,
                    Transaction.type.in_(
                        [
                            TransactionType.INCOME,
                            TransactionType.EXPENSE,
                            TransactionType.TRANSFER,
                        ]
                    ),
                    Transaction.date >= start_date,
                    Transaction.date < end_date,
                )
                .group_by(Transaction.date)
            )
            res = await self.session.execute(stmt)
            return {tx_date.day: float(total) for tx_date, total in res.all()}

        stmt = (
            select(
                Transaction.date,
                Transaction.type,
                func.coalesce(func.sum(Transaction.amount), Decimal("0.00")),
            )
            .select_from(Transaction)
            .outerjoin(Category, Transaction.category_id == Category.id)
            .where(
                Transaction.status == TransactionStatus.POSTED,
                Transaction.type.in_([TransactionType.INCOME, TransactionType.EXPENSE]),
                Transaction.date >= start_date,
                Transaction.date < end_date,
                _exclude_internal_transfers(),
            )
            .group_by(Transaction.date, Transaction.type)
        )
        res = await self.session.execute(stmt)

        per_day: dict[str, dict[str, float]] = {}
        for tx_date, tx_type, total in res.all():
            key = tx_date.isoformat()
            bucket = per_day.setdefault(key, {"income": 0.0, "expense": 0.0})
            bucket["income" if tx_type == TransactionType.INCOME else "expense"] = float(total)

        # Serie realizada reconstruida PARA FRENTE: cada snapshot redefine a
        # base no seu dia, e entre snapshots o saldo anda com o ledger. Mes
        # futuro nao tem dia confirmado: ancora no saldo de hoje e toda a
        # serie vira projecao.
        transition_date: str | None
        realized_by_day: dict[int, float] | None = None
        if target_month > today.strftime("%Y-%m"):
            transition_day = 0
            transition_date = None
            anchor_date = today
        else:
            transition_day = min(today.day, last_day) if target_month == today.strftime("%Y-%m") else last_day
            anchor_date = datetime.date(year, mon, transition_day)
            transition_date = anchor_date.isoformat()

        pending_net = await _net_by_day(TransactionStatus.PENDING)

        if transition_day == 0:
            if anchor_override is not None:
                start_balance = round(float(anchor_override), 2)
            else:
                _, anchor_total = await self._accounts_balance_at(anchor_date)
                start_balance = round(float(anchor_total), 2)
        else:
            series = await self._accounts_balance_series(
                datetime.date(year, mon, 1), anchor_date
            )
            start_balance = round(float(series.get(datetime.date(year, mon, 1), Decimal("0.00"))), 2)
            realized_by_day = {
                day.day: float(balance) for day, balance in series.items()
            }
            if anchor_override is not None:
                # Encadeia projecao de meses futuros a partir do fechamento anterior.
                shift = float(anchor_override) - start_balance
                realized_by_day = {day: value + shift for day, value in realized_by_day.items()}
                start_balance = round(float(anchor_override), 2)

        balance_series = compute_cash_balance(
            start_balance=start_balance,
            posted_net_by_day={},
            pending_net_by_day=pending_net,
            year=year,
            month=mon,
            transition_day=transition_day,
            realized_by_day=realized_by_day,
        )
        balance_by_day = {item["day"]: item for item in balance_series}
        has_projection = any(
            day > transition_day and net != 0.0 for day, net in pending_net.items()
        )

        days = []
        acc_income = 0.0
        acc_expense = 0.0
        for day in range(1, last_day + 1):
            d = datetime.date(year, mon, day)
            bucket = per_day.get(d.isoformat(), {"income": 0.0, "expense": 0.0})
            acc_income = round(acc_income + bucket["income"], 2)
            acc_expense = round(acc_expense + bucket["expense"], 2)
            balance = balance_by_day[day]
            days.append({
                "day": day,
                "date": d.isoformat(),
                "income": round(bucket["income"], 2),
                "expense": round(bucket["expense"], 2),
                "cumulative_income": acc_income,
                "cumulative_expense": acc_expense,
                "net": round(acc_income - acc_expense, 2),
                "realized_balance": balance["realized_balance"],
                "projected_balance": balance["projected_balance"],
            })

        return {
            "month": target_month,
            "days": days,
            "transition_date": transition_date,
            "start_balance": start_balance,
            "final_projected_balance": balance_series[-1]["projected_balance"],
            "has_projection": has_projection,
        }
