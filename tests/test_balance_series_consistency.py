"""Regressão: a série de saldo tem que seguir a MESMA regra do saldo por conta.

O saldo oficial (`_accounts_balance_at`) considera INCOME (+), EXPENSE (−) e
TRANSFER (+/− conforme "recebido"). A série diária do fluxo de caixa precisa
usar a mesma regra, senão o gráfico "Realizado vs projetado" descola do saldo
real antes da data de transição.

Roda em transação externa com rollback e usa um ano isolado (2050).
"""

import datetime
import decimal

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.infra.db.models import (
    Account,
    AccountBalanceSnapshot,
    AccountType,
    Transaction,
    TransactionStatus,
    TransactionType,
    User,
)
from app.infra.db.session import DATABASE_URL, get_db_session
from app.infra.repositories.finance_repository import FinanceRepository
from app.main import app

TEST_YEAR = 2050
TODAY = datetime.date(2050, 3, 15)
TEMP_ACCOUNT = "Teste-Serie-Saldo"


@pytest.fixture
async def balance_session():
    local_engine = create_async_engine(DATABASE_URL)
    async with local_engine.connect() as conn:
        outer = await conn.begin()
        session = AsyncSession(
            bind=conn,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        try:
            user = (await session.execute(select(User).limit(1))).scalars().first()
            if user is None:
                user = User(name="Teste", email="teste@finscope.local")
                session.add(user)
                await session.flush()

            account = Account(
                user_id=user.id,
                name=TEMP_ACCOUNT,
                type=AccountType.CHECKING,
                initial_balance=decimal.Decimal("0.00"),
                currency="BRL",
                is_active=True,
            )
            session.add(account)
            await session.flush()
            yield session, account
        finally:
            await session.close()
            await outer.rollback()
    await local_engine.dispose()


def _tx(account_id, tx_date, amount, *, tx_type, description="Lançamento",
        status=TransactionStatus.POSTED):
    return Transaction(
        account_id=account_id,
        date=tx_date,
        amount=decimal.Decimal(amount),
        type=tx_type,
        description=description,
        payment_method="Pix",
        status=status,
    )


def _points_by_day(result, month: str) -> dict[int, float]:
    item = next(i for i in result["items"] if i["month"] == month)
    return {point["day"]: point["balance"] for point in item["points"]}


@pytest.mark.anyio
async def test_transferencia_enviada_aparece_na_serie_de_saldo(balance_session):
    session, account = balance_session

    session.add(
        _tx(
            account.id,
            datetime.date(TEST_YEAR, 2, 10),
            "300.00",
            tx_type=TransactionType.TRANSFER,
            description="Transferência enviada",
        )
    )
    await session.flush()

    result = await FinanceRepository(session).get_yearly_balance(
        year=str(TEST_YEAR), today=TODAY
    )
    fev = _points_by_day(result, "2050-02")

    # O saldo por conta cai 300 no dia da transferência; a série precisa cair
    # junto, senão o gráfico mente antes da data de transição.
    assert fev[10] - fev[9] == pytest.approx(-300.0, abs=0.01)


@pytest.mark.anyio
async def test_transferencia_recebida_aparece_na_serie_de_saldo(balance_session):
    session, account = balance_session

    session.add(
        _tx(
            account.id,
            datetime.date(TEST_YEAR, 2, 10),
            "250.00",
            tx_type=TransactionType.TRANSFER,
            description="Transferência recebida",
        )
    )
    await session.flush()

    result = await FinanceRepository(session).get_yearly_balance(
        year=str(TEST_YEAR), today=TODAY
    )
    fev = _points_by_day(result, "2050-02")

    assert fev[10] - fev[9] == pytest.approx(250.0, abs=0.01)


@pytest.mark.anyio
async def test_despesa_pendente_nao_entra_no_realizado(balance_session):
    session, account = balance_session

    session.add(
        _tx(
            account.id,
            datetime.date(TEST_YEAR, 2, 10),
            "80.00",
            tx_type=TransactionType.EXPENSE,
            status=TransactionStatus.PENDING,
        )
    )
    await session.flush()

    result = await FinanceRepository(session).get_yearly_balance(
        year=str(TEST_YEAR), today=TODAY
    )
    fev = _points_by_day(result, "2050-02")

    assert fev[10] - fev[9] == pytest.approx(0.0, abs=0.01)


@pytest.fixture
async def api_client():
    """Cliente HTTP na mesma sessão/loop (evita conexão presa a outro loop)."""
    local_engine = create_async_engine(DATABASE_URL)
    async with local_engine.connect() as conn:
        outer = await conn.begin()
        session = AsyncSession(
            bind=conn,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        )
        try:
            async def _get_session():
                yield session

            app.dependency_overrides[get_db_session] = _get_session
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
                yield http
        finally:
            app.dependency_overrides.clear()
            await session.close()
            await outer.rollback()
    await local_engine.dispose()


@pytest.mark.anyio
async def test_serie_bate_com_saldo_oficial_em_todos_os_dias(api_client):
    """Julho/2026 tem snapshots no meio do mês: a série precisa segui-los."""
    flow = (await api_client.get("/api/dashboard/cash-flow?month=2026-07")).json()

    dias_com_snapshot = 0
    for day in flow["days"]:
        if day["realized_balance"] is None:
            continue
        dashboard = (
            await api_client.get(f"/api/dashboard?date={day['date']}")
        ).json()["total_balance"]
        assert day["realized_balance"] == pytest.approx(dashboard, abs=0.01), (
            f"dia {day['day']}: série {day['realized_balance']} != oficial {dashboard}"
        )
        dias_com_snapshot += 1

    assert dias_com_snapshot == 31


@pytest.mark.anyio
async def test_snapshot_no_meio_do_mes_redefine_a_serie(balance_session):
    """O snapshot manda no dia: a série pula para o saldo bancário real."""
    session, account = balance_session

    session.add_all(
        [
            _tx(
                account.id,
                datetime.date(TEST_YEAR, 2, 5),
                "100.00",
                tx_type=TransactionType.EXPENSE,
            ),
            _tx(
                account.id,
                datetime.date(TEST_YEAR, 2, 15),
                "50.00",
                tx_type=TransactionType.INCOME,
            ),
            AccountBalanceSnapshot(
                account_id=account.id,
                snapshot_date=datetime.date(TEST_YEAR, 2, 10),
                balance=decimal.Decimal("500.00"),
            ),
        ]
    )
    await session.flush()

    result = await FinanceRepository(session).get_yearly_balance(
        year=str(TEST_YEAR), today=TODAY
    )
    fev = _points_by_day(result, "2050-02")

    # Ledger levaria a -100; no dia 10 o snapshot (500) redefine a base.
    assert fev[10] - fev[9] == pytest.approx(600.0, abs=0.01)
    # Depois do snapshot, o ledger volta a mandar (crédito entra no dia 15).
    assert fev[15] - fev[14] == pytest.approx(50.0, abs=0.01)
