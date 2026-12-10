"""Regressão: a série de saldo tem que seguir a MESMA regra do saldo por conta.

O saldo oficial (`_accounts_balance_at`) considera INCOME (+), EXPENSE (−) e
TRANSFER (+/− conforme "recebido"). A série diária do fluxo de caixa precisa
usar a mesma regra, senão o gráfico "Realizado vs projetado" descola do saldo
real antes da data de transição.

Roda em transação externa com rollback e usa um ano isolado (2050).
"""

import datetime
import decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.infra.db.models import (
    Account,
    AccountType,
    Transaction,
    TransactionStatus,
    TransactionType,
    User,
)
from app.infra.db.session import DATABASE_URL
from app.infra.repositories.finance_repository import FinanceRepository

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
