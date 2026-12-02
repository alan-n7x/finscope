"""Testes da confirmação de importação com categoria editada no preview.

O teste roda em transação externa com rollback: o banco real não é alterado.
"""

import datetime
import decimal
import uuid

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

from app.infra.db.models import (
    Account,
    AccountBalanceSnapshot,
    AccountType,
    Category,
    Transaction,
    TransactionStatus,
    User,
)
from app.infra.db.session import DATABASE_URL, get_db_session
from app.main import app

TEMP_ACCOUNT = "Teste-Import-Categoria"
EXTERNAL_ID = "import:teste-categoria-editada"


@pytest.fixture
async def import_client():
    """Cliente HTTP com conta temporária e sessão isolada."""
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

            session.add(
                Account(
                    user_id=user.id,
                    name=TEMP_ACCOUNT,
                    type=AccountType.CHECKING,
                    initial_balance=decimal.Decimal("0.00"),
                    currency="BRL",
                    is_active=True,
                )
            )
            await session.flush()

            async def _get_session():
                yield session

            app.dependency_overrides[get_db_session] = _get_session
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
                yield http, session
        finally:
            app.dependency_overrides.clear()
            await session.close()
            await outer.rollback()
    await local_engine.dispose()


@pytest.mark.anyio
async def test_confirm_import_persiste_categoria_editada(import_client):
    http, session = import_client

    response = await http.post(
        "/api/transactions/import/confirm",
        json={
            "transactions": [
                {
                    "id": "teste-categoria-editada",
                    "date": "2099-01-15",
                    "type": "Despesa",
                    "description": "Compra com categoria ajustada",
                    "amount": 42.50,
                    "status": "NEW",
                    "category": "Transporte",
                    "account": TEMP_ACCOUNT,
                }
            ]
        },
    )

    assert response.status_code == 200, response.text
    assert "1 itens adicionados" in response.json()["message"]

    category_name = await session.scalar(
        select(Category.name)
        .join(Transaction, Transaction.category_id == Category.id)
        .where(Transaction.external_id == EXTERNAL_ID)
    )
    assert category_name == "Transporte"


@pytest.mark.anyio
async def test_confirm_import_deduplica_snapshots_do_mesmo_dia(import_client):
    """O PDF pode repetir a data (saldo do dia + cabeçalho); só o último vale."""
    http, session = import_client
    snap_date = "2099-02-20"

    response = await http.post(
        "/api/transactions/import/confirm",
        json={
            "account": TEMP_ACCOUNT,
            "transactions": [],
            "snapshots": [
                {"date": snap_date, "balance": 123.45},
                {"date": snap_date, "balance": 678.90},
            ],
        },
    )

    assert response.status_code == 200, response.text
    assert "1 saldos atualizados" in response.json()["message"]

    account_id = await session.scalar(
        select(Account.id).where(Account.name == TEMP_ACCOUNT)
    )
    rows = (
        await session.execute(
            select(AccountBalanceSnapshot).where(
                AccountBalanceSnapshot.account_id == account_id,
                AccountBalanceSnapshot.snapshot_date
                == datetime.date.fromisoformat(snap_date),
            )
        )
    ).scalars().all()

    assert len(rows) == 1
    assert float(rows[0].balance) == pytest.approx(678.90)


@pytest.mark.anyio
async def test_confirm_import_liquida_pendente_conciliado(import_client):
    """O extrato comprova o pagamento: o projetado deve virar POSTED."""
    http, session = import_client

    created = await http.post(
        "/api/transactions",
        json={
            "date": "2099-03-10",
            "type": "Despesa",
            "category": "Outros",
            "description": "Conta projetada",
            "payment_method": "Pix",
            "amount": 77.70,
            "essential": False,
            "paid": False,
            "account": TEMP_ACCOUNT,
        },
    )
    assert created.status_code == 200, created.text
    tx_id = created.json()["id"]

    payload = {
        "transactions": [
            {
                "id": "match-pendente",
                "date": "2099-03-10",
                "type": "Despesa",
                "description": "Conta projetada",
                "amount": 77.70,
                "status": "MATCHED",
                "category": "Outros",
                "account": TEMP_ACCOUNT,
                "matched_transaction_id": tx_id,
            }
        ]
    }

    response = await http.post("/api/transactions/import/confirm", json=payload)

    assert response.status_code == 200, response.text
    assert "1 pendente liquidado" in response.json()["message"]

    status = await session.scalar(
        select(Transaction.status).where(Transaction.id == uuid.UUID(tx_id))
    )
    assert status == TransactionStatus.POSTED

    # Reimportar não liquida de novo (idempotente).
    again = await http.post("/api/transactions/import/confirm", json=payload)
    assert again.status_code == 200, again.text
    assert "pendente liquidado" not in again.json()["message"]
