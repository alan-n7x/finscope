"""Testes da taxa de poupanca do ano (card do Dashboard).

Rodam em transacao externa com rollback e usam um ano isolado (2050), onde nao
existem dados reais: assim os totais do ano sao exatamente os do teste.
"""

import datetime
import decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.infra.db.models import (
    Account,
    AccountType,
    Category,
    Transaction,
    TransactionStatus,
    TransactionType,
    User,
)
from app.infra.db.session import DATABASE_URL
from app.infra.repositories.finance_repository import FinanceRepository

REF_DATE = datetime.date(2050, 3, 15)
TEMP_ACCOUNT = "Teste-Poupanca-Anual"
INTERNAL_CATEGORY = "Transferência interna"


@pytest.fixture
async def savings_session():
    """Sessao isolada em transacao externa (rollback no final)."""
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
            yield session, account, user
        finally:
            await session.close()
            await outer.rollback()
    await local_engine.dispose()


def _tx(account_id, tx_date, amount, *, tx_type, category_id=None,
        status=TransactionStatus.POSTED):
    return Transaction(
        account_id=account_id,
        category_id=category_id,
        date=tx_date,
        amount=decimal.Decimal(amount),
        type=tx_type,
        description="Lançamento de teste",
        payment_method="Pix",
        status=status,
    )


@pytest.mark.anyio
async def test_taxa_de_poupanca_usa_receitas_e_despesas_do_ano(savings_session):
    session, account, _ = savings_session

    session.add_all(
        [
            _tx(account.id, datetime.date(2050, 1, 10), "400.00",
                tx_type=TransactionType.INCOME),
            _tx(account.id, datetime.date(2050, 2, 5), "100.00",
                tx_type=TransactionType.EXPENSE),
        ]
    )
    await session.flush()

    summary = await FinanceRepository(session).get_dashboard_summary(
        date=REF_DATE.isoformat()
    )

    assert summary["year_income"] == pytest.approx(400.0, abs=0.01)
    assert summary["year_expense"] == pytest.approx(100.0, abs=0.01)
    assert summary["year_net"] == pytest.approx(300.0, abs=0.01)
    assert summary["savings_rate"] == pytest.approx(75.0, abs=0.1)


@pytest.mark.anyio
async def test_taxa_fica_negativa_quando_gasta_mais_do_que_entra(savings_session):
    session, account, _ = savings_session

    session.add_all(
        [
            _tx(account.id, datetime.date(2050, 1, 10), "1000.00",
                tx_type=TransactionType.INCOME),
            _tx(account.id, datetime.date(2050, 2, 5), "1250.00",
                tx_type=TransactionType.EXPENSE),
        ]
    )
    await session.flush()

    summary = await FinanceRepository(session).get_dashboard_summary(
        date=REF_DATE.isoformat()
    )

    assert summary["year_net"] == pytest.approx(-250.0, abs=0.01)
    assert summary["savings_rate"] == pytest.approx(-25.0, abs=0.1)


@pytest.mark.anyio
async def test_taxa_ignora_pendentes_e_ano_anterior(savings_session):
    session, account, _ = savings_session

    session.add_all(
        [
            _tx(account.id, datetime.date(2049, 12, 20), "900.00",
                tx_type=TransactionType.INCOME),
            _tx(account.id, datetime.date(2050, 1, 10), "500.00",
                tx_type=TransactionType.INCOME),
            _tx(account.id, datetime.date(2050, 2, 5), "800.00",
                tx_type=TransactionType.EXPENSE,
                status=TransactionStatus.PENDING),
        ]
    )
    await session.flush()

    summary = await FinanceRepository(session).get_dashboard_summary(
        date=REF_DATE.isoformat()
    )

    assert summary["year_income"] == pytest.approx(500.0, abs=0.01)
    assert summary["year_expense"] == pytest.approx(0.0, abs=0.01)
    assert summary["savings_rate"] == pytest.approx(100.0, abs=0.1)


@pytest.mark.anyio
async def test_taxa_ignora_transferencia_interna(savings_session):
    session, account, user = savings_session

    internal = await session.scalar(
        select(Category).where(
            Category.user_id == user.id, Category.name == INTERNAL_CATEGORY
        )
    )
    if internal is None:
        internal = Category(user_id=user.id, name=INTERNAL_CATEGORY)
        session.add(internal)
        await session.flush()

    session.add_all(
        [
            _tx(account.id, datetime.date(2050, 1, 10), "200.00",
                tx_type=TransactionType.INCOME),
            _tx(account.id, datetime.date(2050, 2, 5), "50.00",
                tx_type=TransactionType.EXPENSE),
            # Transferencia interna: nao e consumo, fica fora da taxa.
            _tx(account.id, datetime.date(2050, 2, 6), "500.00",
                tx_type=TransactionType.EXPENSE, category_id=internal.id),
        ]
    )
    await session.flush()

    summary = await FinanceRepository(session).get_dashboard_summary(
        date=REF_DATE.isoformat()
    )

    assert summary["year_expense"] == pytest.approx(50.0, abs=0.01)
    assert summary["savings_rate"] == pytest.approx(75.0, abs=0.1)


@pytest.mark.anyio
async def test_sem_receitas_nao_divide_por_zero(savings_session):
    session, account, _ = savings_session

    session.add(
        _tx(account.id, datetime.date(2050, 1, 10), "80.00",
            tx_type=TransactionType.EXPENSE)
    )
    await session.flush()

    summary = await FinanceRepository(session).get_dashboard_summary(
        date=REF_DATE.isoformat()
    )

    assert summary["year_income"] == pytest.approx(0.0, abs=0.01)
    assert summary["savings_rate"] == 0.0
