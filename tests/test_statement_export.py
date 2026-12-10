"""Testes do export do Extrato (visão ativa: colunas + filtros).

Roda em transação externa com rollback e usa um mês isolado (2051-01).
"""

import datetime
import decimal
import io

import httpx
import openpyxl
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
from app.infra.db.session import DATABASE_URL, get_db_session
from app.infra.repositories.finance_repository import FinanceRepository
from app.main import app

MONTH = "2051-01"
ACCOUNT_A = "Teste-Export-A"
ACCOUNT_B = "Teste-Export-B"


@pytest.fixture
async def export_session():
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

            acc_a = Account(
                user_id=user.id,
                name=ACCOUNT_A,
                type=AccountType.CHECKING,
                initial_balance=decimal.Decimal("0.00"),
                currency="BRL",
                is_active=True,
            )
            acc_b = Account(
                user_id=user.id,
                name=ACCOUNT_B,
                type=AccountType.INVESTMENT,
                initial_balance=decimal.Decimal("0.00"),
                currency="BRL",
                is_active=True,
            )
            session.add_all([acc_a, acc_b])
            await session.flush()

            session.add_all(
                [
                    Transaction(
                        account_id=acc_a.id,
                        date=datetime.date(2051, 1, 5),
                        amount=decimal.Decimal("120.00"),
                        type=TransactionType.EXPENSE,
                        description="Mercado do bairro",
                        payment_method="Pix",
                        status=TransactionStatus.POSTED,
                    ),
                    Transaction(
                        account_id=acc_a.id,
                        date=datetime.date(2051, 1, 6),
                        amount=decimal.Decimal("800.00"),
                        type=TransactionType.INCOME,
                        description="Salário",
                        payment_method="Transferência",
                        status=TransactionStatus.POSTED,
                    ),
                    Transaction(
                        account_id=acc_b.id,
                        date=datetime.date(2051, 1, 7),
                        amount=decimal.Decimal("60.00"),
                        type=TransactionType.EXPENSE,
                        description="Farmácia",
                        payment_method="Débito",
                        status=TransactionStatus.PENDING,
                    ),
                ]
            )
            await session.flush()
            yield session
        finally:
            await session.close()
            await outer.rollback()
    await local_engine.dispose()


@pytest.fixture
async def export_client(export_session):
    async def _get_session():
        yield export_session

    app.dependency_overrides[get_db_session] = _get_session
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            yield http
    finally:
        app.dependency_overrides.clear()


def _rows(sheet) -> list[list]:
    return [[cell.value for cell in row] for row in sheet.iter_rows()]


@pytest.mark.anyio
async def test_filtros_do_repositorio(export_session):
    repo = FinanceRepository(export_session)

    por_conta = await repo.list_transactions(month=MONTH, account="Export-B")
    assert [row["description"] for row in por_conta] == ["Farmácia"]

    por_forma = await repo.list_transactions(month=MONTH, payment_method="pix")
    assert [row["description"] for row in por_forma] == ["Mercado do bairro"]

    por_tipo = await repo.list_transactions(month=MONTH, tx_type="Receita")
    assert [row["description"] for row in por_tipo] == ["Salário"]

    por_faixa = await repo.list_transactions(month=MONTH, amount_min=100)
    assert {row["description"] for row in por_faixa} == {"Mercado do bairro", "Salário"}

    por_descricao = await repo.list_transactions(month=MONTH, description="farmac")
    assert [row["description"] for row in por_descricao] == ["Farmácia"]


@pytest.mark.anyio
async def test_export_respeita_colunas_e_ordem(export_client):
    response = await export_client.get(
        f"/api/reports/export-excel?month={MONTH}&columns=description,amount,date"
    )
    assert response.status_code == 200

    workbook = openpyxl.load_workbook(io.BytesIO(response.content))
    sheet = workbook.active
    rows = _rows(sheet)

    assert rows[0] == ["Descrição", "Valor", "Data"]
    # Ordem do backend: data desc (07, 06, 05)
    assert rows[1][0] == "Farmácia"
    assert rows[2][0] == "Salário"
    assert rows[3][0] == "Mercado do bairro"


@pytest.mark.anyio
async def test_export_respeita_filtros(export_client):
    response = await export_client.get(
        f"/api/reports/export-excel?month={MONTH}&columns=description,status&status=não"
    )
    assert response.status_code == 200

    sheet = openpyxl.load_workbook(io.BytesIO(response.content)).active
    rows = _rows(sheet)

    assert rows[0] == ["Descrição", "Status"]
    assert len(rows) == 2  # cabeçalho + 1 pendente
    assert rows[1] == ["Farmácia", "Pendente"]


@pytest.mark.anyio
async def test_export_sinal_do_valor(export_client):
    response = await export_client.get(
        f"/api/reports/export-excel?month={MONTH}&columns=description,amount"
    )
    sheet = openpyxl.load_workbook(io.BytesIO(response.content)).active
    valores = {
        row[0]: row[1]
        for row in _rows(sheet)[1:]
    }

    assert valores["Salário"] == 800
    assert valores["Mercado do bairro"] == -120
    # Transferência não tem sinal definido: mantém o valor original.
    assert valores["Farmácia"] == -60
