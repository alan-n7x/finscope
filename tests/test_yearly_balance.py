"""Testes da série anual de saldo (gráfico anual do Analytics).

Os testes de agregação rodam em uma transação externa com rollback no final e
usam um ano futuro isolado (2050) para não depender dos dados reais. Como o
saldo total soma todas as contas ativas, as asserções olham para as **diferenças
entre meses**, que cancelam o saldo das contas reais do ambiente.
"""

import datetime
import decimal

import httpx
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

TEST_YEAR = 2050
TODAY = datetime.date(2050, 3, 15)
TEMP_ACCOUNT = "Teste-Anual-Temporaria"


@pytest.fixture
async def yearly_session():
    """Sessão isolada em transação externa (rollback no final)."""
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


def _tx(account_id, tx_date, amount, *, tx_type, status) -> Transaction:
    """Cria um lançamento de teste com os campos obrigatórios."""
    return Transaction(
        account_id=account_id,
        date=tx_date,
        amount=decimal.Decimal(amount),
        type=tx_type,
        description="Lançamento de teste",
        payment_method="Pix",
        status=status,
    )


@pytest.mark.anyio
async def test_ano_devolve_sempre_os_doze_meses(yearly_session):
    session, _ = yearly_session

    result = await FinanceRepository(session).get_yearly_balance(
        year=str(TEST_YEAR), today=TODAY
    )

    assert result["year"] == "2050"
    assert [item["month"] for item in result["items"]] == [
        f"2050-{month:02d}" for month in range(1, 13)
    ]


@pytest.mark.anyio
async def test_meses_fechados_sao_realizados_e_futuros_sao_projetados(yearly_session):
    session, _ = yearly_session

    result = await FinanceRepository(session).get_yearly_balance(
        year=str(TEST_YEAR), today=TODAY
    )

    projected = [item["is_projected"] for item in result["items"]]
    # Jan e fev fechados, março é o mês corrente, abril em diante projetado.
    assert projected == [False, False, False] + [True] * 9


@pytest.mark.anyio
async def test_projecao_soma_apenas_pendentes_do_proprio_mes(yearly_session):
    session, account = yearly_session

    session.add_all(
        [
            # Pendentes de maio: líquido +300 (500 receita − 200 despesa).
            _tx(
                account.id,
                datetime.date(TEST_YEAR, 5, 10),
                "500.00",
                tx_type=TransactionType.INCOME,
                status=TransactionStatus.PENDING,
            ),
            _tx(
                account.id,
                datetime.date(TEST_YEAR, 5, 20),
                "200.00",
                tx_type=TransactionType.EXPENSE,
                status=TransactionStatus.PENDING,
            ),
            # Pendente de julho: despesa isolada de 100.
            _tx(
                account.id,
                datetime.date(TEST_YEAR, 7, 3),
                "100.00",
                tx_type=TransactionType.EXPENSE,
                status=TransactionStatus.PENDING,
            ),
        ]
    )
    await session.flush()

    result = await FinanceRepository(session).get_yearly_balance(
        year=str(TEST_YEAR), today=TODAY
    )
    balances = {item["month"]: item["balance"] for item in result["items"]}

    # Deltas cancelam o saldo das contas reais do ambiente.
    assert balances["2050-05"] - balances["2050-04"] == pytest.approx(300.0, abs=0.01)
    assert balances["2050-06"] - balances["2050-05"] == pytest.approx(0.0, abs=0.01)
    assert balances["2050-07"] - balances["2050-06"] == pytest.approx(-100.0, abs=0.01)
    assert balances["2050-12"] - balances["2050-07"] == pytest.approx(0.0, abs=0.01)


@pytest.mark.anyio
async def test_realizado_ignora_pendentes_e_inclui_posted(yearly_session):
    session, account = yearly_session

    session.add_all(
        [
            _tx(
                account.id,
                datetime.date(TEST_YEAR, 2, 5),
                "40.00",
                tx_type=TransactionType.EXPENSE,
                status=TransactionStatus.POSTED,
            ),
            _tx(
                account.id,
                datetime.date(TEST_YEAR, 1, 6),
                "999.00",
                tx_type=TransactionType.EXPENSE,
                status=TransactionStatus.PENDING,
            ),
        ]
    )
    await session.flush()

    result = await FinanceRepository(session).get_yearly_balance(
        year=str(TEST_YEAR), today=TODAY
    )
    balances = {item["month"]: item["balance"] for item in result["items"]}

    # Só a despesa POSTED de fevereiro derruba o saldo; a PENDING de janeiro
    # (999) não pode aparecer em nenhum mês realizado.
    assert balances["2050-02"] - balances["2050-01"] == pytest.approx(-40.0, abs=0.01)
    assert balances["2050-03"] - balances["2050-02"] == pytest.approx(0.0, abs=0.01)


@pytest.mark.anyio
async def test_pontos_diarios_respeitam_o_recorte_do_mes(yearly_session):
    session, _ = yearly_session

    result = await FinanceRepository(session).get_yearly_balance(
        year=str(TEST_YEAR), today=TODAY
    )
    months = {item["month"]: item for item in result["items"]}

    # Meses fechados vêm inteiros; o mês corrente para em hoje; futuros vêm
    # com a projeção completa do mês.
    assert len(months["2050-01"]["points"]) == 31
    assert len(months["2050-02"]["points"]) == 28
    assert len(months["2050-03"]["points"]) == 15
    assert months["2050-03"]["points"][-1]["day"] == 15
    assert len(months["2050-04"]["points"]) == 30
    assert months["2050-02"]["is_projected"] is False
    assert months["2050-04"]["is_projected"] is True
    # O saldo do mês é sempre o último ponto da série.
    assert months["2050-02"]["balance"] == months["2050-02"]["points"][-1]["balance"]


@pytest.mark.anyio
async def test_ano_invalido_e_rejeitado(yearly_session):
    session, _ = yearly_session

    with pytest.raises(ValueError, match="YYYY"):
        await FinanceRepository(session).get_yearly_balance(year="26", today=TODAY)


@pytest.mark.anyio
async def test_endpoint_devolve_serie_do_ano_corrente(yearly_session):
    session, _ = yearly_session

    async def _get_session():
        yield session

    app.dependency_overrides[get_db_session] = _get_session
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            response = await http.get("/api/analytics/yearly")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    data = response.json()
    assert data["year"] == str(datetime.date.today().year)
    assert len(data["items"]) == 12
    assert all({"month", "balance", "is_projected"} <= set(item) for item in data["items"])


@pytest.mark.anyio
async def test_endpoint_rejeita_ano_invalido(yearly_session):
    session, _ = yearly_session

    async def _get_session():
        yield session

    app.dependency_overrides[get_db_session] = _get_session
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            response = await http.get("/api/analytics/yearly?year=26")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert "YYYY" in response.json()["detail"]


@pytest.mark.anyio
async def test_endpoint_com_sessao_isolada_usa_ano_solicitado(yearly_session):
    session, _ = yearly_session

    async def _get_session():
        yield session

    app.dependency_overrides[get_db_session] = _get_session
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
            response = await http.get(f"/api/analytics/yearly?year={TEST_YEAR}")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["year"] == "2050"
