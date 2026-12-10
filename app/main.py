from pathlib import Path
from typing import Any
import datetime
import hashlib
from decimal import Decimal, InvalidOperation
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, File, UploadFile, Depends, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text, func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.db.session import engine, get_db_session
from app.infra.repositories.finance_repository import FinanceRepository
from app.services.debt_service import DebtNotFoundError, DebtService
from app.services.excel_export_service import ExcelExportService
from app.services.transaction_service import (
    TransactionConflictError,
    TransactionNotFoundError,
    TransactionService,
)
from app.services.debt_service import DebtNotFoundError, DebtService
from app.schemas import (
    AnalyticsSummaryResponse,
    BalanceUpdateRequest,
    BalanceUpdateResponse,
    CashFlowResponse,
    DashboardSummaryResponse,
    DebtDeleteResponse,
    DebtItem,
    FilterOptionsResponse,
    TransactionCreate,
    TransactionItem,
    TransactionUpdate,
    ImportPreviewResponse,
    ImportConfirmRequest,
    YearlyBalanceResponse,
)
from app import import_rules, parsers
from contextlib import asynccontextmanager

try:
    from app.bot.main_bot import start_bot, stop_bot
except ImportError:
    start_bot, stop_bot = None, None

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Gerencia bot do Telegram e pool do banco durante o ciclo de vida do app.

    Args:
        app: Instância FastAPI (não utilizada diretamente).
    """
    if start_bot:
        await start_bot()
    try:
        yield
    finally:
        if stop_bot:
            await stop_bot()
        await engine.dispose()

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"

app = FastAPI(title="Finscope — Controle Financeiro", version="0.3.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ============================================================================
# HEALTH & STATUS
# ============================================================================
@app.get("/health")
async def health(session: AsyncSession = Depends(get_db_session)) -> dict[str, str]:
    """Verifica disponibilidade do PostgreSQL.

    Raises:
        HTTPException: 503 quando o banco não responde.

    Returns:
        Status, engine e versão da aplicação.
    """
    try:
        await session.execute(text("SELECT 1"))
    except SQLAlchemyError as exc:
        raise HTTPException(status_code=503, detail="PostgreSQL indisponível") from exc
    return {
        "status": "ok",
        "engine": "postgresql",
        "version": "0.3.0"
    }


# ============================================================================
# FINANCIAL API ROUTES
# ============================================================================
@app.get("/api/dashboard", response_model=DashboardSummaryResponse)
async def get_dashboard(
    month: str | None = Query(default=None, description="Mes no formato YYYY-MM"),
    date: str | None = Query(default=None, description="Data de referencia no formato YYYY-MM-DD"),
    session: AsyncSession = Depends(get_db_session)
) -> DashboardSummaryResponse:
    """Retorna saldos, agregados do mês e limite diário na referência dada.

    Args:
        month: Mês no formato YYYY-MM.
        date: Data de referência no formato YYYY-MM-DD.
        session: Sessão injetada pelo FastAPI.

    Returns:
        Resumo do dashboard conforme `DashboardSummaryResponse`.
    """
    repo = FinanceRepository(session)
    summary = await repo.get_dashboard_summary(month=month, date=date)
    return DashboardSummaryResponse(**summary)


@app.get("/api/analytics/summary", response_model=AnalyticsSummaryResponse)
async def get_analytics_summary(
    month: str | None = Query(default=None, description="Mes no formato YYYY-MM"),
    session: AsyncSession = Depends(get_db_session),
) -> AnalyticsSummaryResponse:
    """Agrega as despesas confirmadas do mês por categoria.

    Args:
        month: Mês no formato YYYY-MM (padrão: mês corrente).
        session: Sessão injetada pelo FastAPI.

    Raises:
        HTTPException: 422 quando o mês não está no formato YYYY-MM.

    Returns:
        Total de despesas e distribuição por categoria, sem transferências
        internas, conforme `AnalyticsSummaryResponse`.
    """
    try:
        summary = await FinanceRepository(session).get_analytics_summary(month=month)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return AnalyticsSummaryResponse(**summary)


@app.get("/api/analytics/yearly", response_model=YearlyBalanceResponse)
async def get_yearly_balance(
    year: str | None = Query(default=None, description="Ano no formato YYYY"),
    session: AsyncSession = Depends(get_db_session),
) -> YearlyBalanceResponse:
    """Retorna o saldo total ao fim de cada mês do ano.

    Meses fechados e o mês corrente vêm do saldo realizado (snapshot bancário
    + ledger); meses futuros são projetados a partir do último saldo realizado
    somando o líquido dos lançamentos pendentes de cada mês. Sempre devolve os
    12 meses, com ``is_projected`` marcando os pontos projetados.

    Args:
        year: Ano no formato YYYY (padrão: ano corrente).
        session: Sessão injetada pelo FastAPI.

    Raises:
        HTTPException: 422 quando o ano não está no formato YYYY.

    Returns:
        Série anual de saldos, conforme `YearlyBalanceResponse`.
    """
    try:
        yearly = await FinanceRepository(session).get_yearly_balance(year=year)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return YearlyBalanceResponse(**yearly)


@app.post("/api/accounts/{account_name}/balance", response_model=BalanceUpdateResponse)
async def update_account_balance(
    account_name: str,
    payload: BalanceUpdateRequest,
    session: AsyncSession = Depends(get_db_session)
) -> BalanceUpdateResponse:
    """Registra o saldo bancário real de uma conta (fecha o saldo na data informada).

    Equivalente ao "Saldo bancário atual" da planilha: grava um snapshot que
    ancora o dashboard, útil para contas sem extrato importável (Mercado
    Livre/Pay, cartões). Repetir na mesma data sobrescreve o valor.

    Args:
        account_name: Nome da conta (ex.: "Mercado Pago").
        payload: Saldo e data de referência.
        session: Sessão injetada pelo FastAPI.

    Raises:
        HTTPException: 404 quando a conta não existe; 422 quando saldo ou
            data são inválidos.

    Returns:
        Conta, saldo registrado, data e novo saldo total do dashboard.
    """
    try:
        snapshot_date = (
            datetime.date.fromisoformat(payload.date)
            if payload.date
            else datetime.date.today()
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="Data inválida (use YYYY-MM-DD)") from exc

    try:
        balance = Decimal(str(payload.balance)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError) as exc:
        raise HTTPException(status_code=422, detail="Saldo inválido") from exc
    if not balance.is_finite():
        raise HTTPException(status_code=422, detail="Saldo inválido")

    repo = FinanceRepository(session)
    try:
        result = await repo.update_account_balance(account_name, balance, snapshot_date)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    summary = await repo.get_dashboard_summary()
    return BalanceUpdateResponse(**result, total_balance=summary["total_balance"])


@app.get("/api/options", response_model=FilterOptionsResponse)
async def get_options(
    session: AsyncSession = Depends(get_db_session)
) -> FilterOptionsResponse:
    """Retorna opções distintas para os filtros da interface.

    Args:
        session: Sessão injetada pelo FastAPI.

    Returns:
        Categorias, formas de pagamento, contas, meses e tipos.
    """
    repo = FinanceRepository(session)
    options = await repo.get_filter_options()
    return FilterOptionsResponse(**options)


@app.get("/api/transactions", response_model=list[TransactionItem])
async def list_transactions(
    month: str | None = Query(default=None),
    category: str | None = Query(default=None),
    search: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=200, le=500),
    session: AsyncSession = Depends(get_db_session)
) -> list[TransactionItem]:
    """Lista lançamentos com filtros opcionais (mês, categoria, busca, status).

    Args:
        month: Mês no formato YYYY-MM.
        category: Substring da categoria.
        search: Substring da descrição/observações.
        status: "Sim" (pago) ou "Não" (pendente).
        limit: Máximo de itens (até 500).
        session: Sessão injetada pelo FastAPI.

    Returns:
        Lançamentos serializados, mais recentes primeiro.
    """
    repo = FinanceRepository(session)
    txs = await repo.list_transactions(
        month=month,
        category=category,
        search=search,
        status=status,
        limit=limit,
    )
    return [TransactionItem(**t) for t in txs]


@app.get("/api/transactions/{transaction_id}", response_model=TransactionItem)
async def get_transaction(
    transaction_id: str,
    session: AsyncSession = Depends(get_db_session)
) -> TransactionItem:
    """Retorna um lançamento pelo id.

    Args:
        transaction_id: UUID do lançamento.
        session: Sessão injetada pelo FastAPI.

    Raises:
        HTTPException: 404 quando o lançamento não existe.

    Returns:
        Lançamento serializado com conta e categoria resolvidas.
    """
    repo = FinanceRepository(session)
    transaction = await repo.get_transaction(transaction_id)
    if transaction is None:
        raise HTTPException(status_code=404, detail="Lançamento não encontrado.")
    return TransactionItem(**transaction)


@app.post("/api/transactions", response_model=dict[str, Any])
async def create_transaction(
    payload: TransactionCreate,
    session: AsyncSession = Depends(get_db_session)
) -> dict[str, Any]:
    """Cria um lançamento manual no ledger (conta e categoria auto-resolvidas).

    Args:
        payload: Dados do lançamento (`TransactionCreate`).
        session: Sessão injetada pelo FastAPI.

    Raises:
        HTTPException: 422 quando conta/tipo/data são inválidos.

    Returns:
        Lançamento criado, serializado.
    """
    try:
        transaction, _ = await TransactionService(session).create(payload)
        await session.commit()
        await session.refresh(transaction, attribute_names=["account", "category"])
        return TransactionService.serialize(transaction)
    except ValueError as exc:
        await session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.patch("/api/transactions/{transaction_id}", response_model=dict[str, Any])
async def update_transaction(
    transaction_id: str,
    payload: TransactionUpdate,
    session: AsyncSession = Depends(get_db_session)
) -> dict[str, Any]:
    """Atualiza parcialmente um lançamento existente.

    Campos omitidos permanecem inalterados. O `external_id` da importação é
    imutável e lançamentos vinculados a transferências contábeis não podem ser
    editados por este endpoint.

    Args:
        transaction_id: UUID do lançamento.
        payload: Campos a alterar.
        session: Sessão injetada pelo FastAPI.

    Raises:
        HTTPException: 404 quando não existe, 409 quando é transferência
            vinculada e 422 quando algum campo é inválido.

    Returns:
        Lançamento atualizado, serializado.
    """
    try:
        transaction, _ = await TransactionService(session).update(transaction_id, payload)
        await session.commit()
        await session.refresh(transaction, attribute_names=["account", "category"])
        return TransactionService.serialize(transaction)
    except TransactionNotFoundError as exc:
        await session.rollback()
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except TransactionConflictError as exc:
        await session.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        await session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@app.get("/api/debts", response_model=list[DebtItem])
async def list_debts(
    session: AsyncSession = Depends(get_db_session)
) -> list[DebtItem]:
    """Lista dívidas ordenadas pelo maior saldo devedor.

    Args:
        session: Sessão injetada pelo FastAPI.

    Returns:
        Dívidas serializadas.
    """
    repo = FinanceRepository(session)
    debts = await repo.list_debts()
    return [DebtItem(**d) for d in debts]


@app.delete("/api/debts/{debt_id}", response_model=DebtDeleteResponse)
async def delete_debt(
    debt_id: UUID,
    session: AsyncSession = Depends(get_db_session),
) -> DebtDeleteResponse:
    """Exclui uma dívida, preservando lançamentos vinculados no histórico."""
    try:
        await DebtService(session).delete(debt_id)
        await session.commit()
        return DebtDeleteResponse(id=str(debt_id))
    except DebtNotFoundError as exc:
        await session.rollback()
        raise HTTPException(status_code=404, detail="Dívida não encontrada.") from exc
    except SQLAlchemyError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=500,
            detail="Não foi possível excluir a dívida.",
        ) from exc


@app.get("/api/dashboard/cash-flow", response_model=CashFlowResponse)
async def get_cash_flow(
    month: str | None = Query(default=None, description="Mes no formato YYYY-MM"),
    date: str | None = Query(default=None, description="Data de referencia no formato YYYY-MM-DD"),
    session: AsyncSession = Depends(get_db_session)
) -> CashFlowResponse:
    """Retorna o fluxo de caixa diário (realizado + projetado) do mês alvo.

    Args:
        month: Mês no formato YYYY-MM.
        date: Data de referência no formato YYYY-MM-DD.
        session: Sessão injetada pelo FastAPI.

    Returns:
        Série diária com transição realizado/projetado.
    """
    repo = FinanceRepository(session)
    cash_flow = await repo.get_cash_flow(month=month, date=date)
    return CashFlowResponse(**cash_flow)


# ============================================================================
# EXPORT & REPORTING (Excel sob Demanda)
# ============================================================================
@app.get("/api/reports/export-excel")
async def export_excel_report(
    month: str | None = Query(default=None),
    category: str | None = Query(default=None),
    status: str | None = Query(default=None),
    search: str | None = Query(default=None),
    description: str | None = Query(default=None),
    account: str | None = Query(default=None),
    payment: str | None = Query(default=None),
    tx_type: str | None = Query(default=None, alias="type"),
    amount_min: float | None = Query(default=None),
    amount_max: float | None = Query(default=None),
    category_column: str | None = Query(
        default=None, description="Filtro de coluna de categoria"
    ),
    columns: str | None = Query(
        default=None, description="Colunas do extrato, separadas por virgula"
    ),
    session: AsyncSession = Depends(get_db_session),
):
    """Gera e baixa um .xlsx: relatório mensal ou o Extrato como está na tela.

    Quando `columns` vem preenchido, exporta apenas a visão atual do Extrato
    (colunas escolhidas + filtros ativos). Sem `columns`, gera o relatório
    mensal completo, comportamento anterior.

    Args:
        month: Mês no formato YYYY-MM.
        category: Substring da categoria.
        status: "Sim" (pago) ou "Não" (pendente).
        search: Substring da descrição ou observações.
        description: Substring apenas da descrição.
        account: Substring do nome da conta.
        payment: Substring da forma de pagamento.
        tx_type: Despesa, Receita ou Transferência.
        amount_min: Valor mínimo.
        amount_max: Valor máximo.
        columns: Colunas do Extrato, separadas por vírgula.
        session: Sessão injetada pelo FastAPI.

    Raises:
        HTTPException: 500 quando a geração do relatório falha.

    Returns:
        Stream do arquivo Excel para download.
    """
    try:
        if columns:
            selected = [item.strip() for item in columns.split(",") if item.strip()]
            report_stream = await ExcelExportService.generate_statement_report(
                session,
                columns=selected,
                month=month,
                category=category,
                status=status,
                search=search,
                description=description,
                account=account,
                payment_method=payment,
                tx_type=tx_type,
                amount_min=amount_min,
                amount_max=amount_max,
                category_column=category_column,
            )
            filename = f"finscope_extrato_{month or datetime.date.today().strftime('%Y-%m')}.xlsx"
        else:
            report_stream = await ExcelExportService.generate_financial_report(
                session, month=month
            )
            filename = f"finscope_relatorio_{month or datetime.date.today().strftime('%Y-%m')}.xlsx"

        return StreamingResponse(
            report_stream,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f"attachment; filename={filename}"}
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Erro ao gerar relatório Excel: {e}")


# ============================================================================
# IMPORT & CONCILIAÇÃO BANCÁRIA
# ============================================================================
@app.post("/api/transactions/import/upload", response_model=ImportPreviewResponse)
async def upload_extrato(
    file: UploadFile = File(...),
    session: AsyncSession = Depends(get_db_session),
) -> ImportPreviewResponse:
    """Processa OFX, PDF do Itaú ou PDF do Mercado Pago e devolve o preview.

    Args:
        file: Arquivo enviado (.ofx ou .pdf).
        session: Sessão injetada pelo FastAPI.

    Raises:
        HTTPException: 400 para extensão não suportada; 422 quando o PDF não é
            reconhecido ou o layout não fecha com os totais do extrato.

    Returns:
        Transações (NEW/MATCHED), palpite de conta e snapshots de saldo.
    """
    content = await file.read()

    try:
        txs, snapshots, account_guess = parsers.parse_statement(file.filename, content)
    except parsers.UnsupportedFileFormatError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except parsers.StatementFormatError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    db_txs = await FinanceRepository(session).list_transactions(limit=500)
    reconciled_txs = import_rules.reconcile_transactions(txs, db_txs)

    return ImportPreviewResponse(transactions=reconciled_txs, account_guess=account_guess, snapshots=snapshots)


@app.post("/api/transactions/import/confirm")
async def confirm_import(
    payload: ImportConfirmRequest,
    session: AsyncSession = Depends(get_db_session),
):
    """Confirma a importação: grava itens NEW (idempotente) e saldos da conta.

    Args:
        payload: Transações revisadas, snapshots e conta do import.
        session: Sessão injetada pelo FastAPI.

    Raises:
        HTTPException: 422 quando conta/tipo/data são inválidos.

    Returns:
        Mensagem com quantidades de itens e saldos atualizados.
    """
    success_count = 0
    settled_count = 0
    snapshots_count = 0
    try:
        service = TransactionService(session)
        fallback_account = import_rules.resolve_import_account(
            payload.account, list(payload.transactions)
        )
        for t in payload.transactions:
            if t.status == "NEW":
                transaction, created = await service.create(
                    TransactionCreate(
                        date=t.date,
                        type=t.type,
                        category=t.category or "Outros",
                        description=t.description,
                        payment_method="Pix",
                        amount=t.amount,
                        essential=False,
                        paid=True,
                        obs="Importado via Extrato",
                        account=t.account or fallback_account,
                    ),
                    external_id=f"import:{t.id}",
                )
                if created:
                    success_count += 1
            elif t.status == "MATCHED" and t.matched_transaction_id:
                # O extrato comprova o pagamento: liquida o projetado.
                if await service.settle_pending(t.matched_transaction_id):
                    settled_count += 1

        # Create or update balance snapshots na conta correta (Itaú ou Inter)
        account_name = fallback_account
        if payload.snapshots:
            from decimal import Decimal
            from sqlalchemy import select
            from app.infra.db.models import Account, AccountBalanceSnapshot

            account = await session.scalar(
                select(Account).where(func.lower(Account.name) == account_name.strip().lower())
            )
            if account is None:
                raise ValueError(
                    f"Conta não cadastrada para atualizar saldos: {account_name}"
                )

            # O mesmo dia pode vir repetido no PDF (linha de saldo + cabeçalho).
            # O último valor é o mais recente; um único snapshot por data evita
            # violar `uq_account_snapshot_date`.
            latest_by_date: dict[str, float] = {}
            for snap in payload.snapshots:
                latest_by_date[snap.date] = snap.balance

            for date_str, balance_value in sorted(latest_by_date.items()):
                snap_date = datetime.date.fromisoformat(date_str)
                existing = await session.scalar(
                    select(AccountBalanceSnapshot).where(
                        AccountBalanceSnapshot.account_id == account.id,
                        AccountBalanceSnapshot.snapshot_date == snap_date,
                    )
                )
                if existing:
                    existing.balance = Decimal(str(balance_value))
                else:
                    session.add(AccountBalanceSnapshot(
                        account_id=account.id,
                        snapshot_date=snap_date,
                        balance=Decimal(str(balance_value)),
                    ))
                snapshots_count += 1

        await session.commit()
    except ValueError as exc:
        await session.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except SQLAlchemyError as exc:
        await session.rollback()
        raise HTTPException(
            status_code=500,
            detail=f"Erro ao salvar a importação: {exc.orig or exc}",
        ) from exc
            
    msg = f"Importação concluída. {success_count} itens adicionados."
    if settled_count:
        label = "pendente liquidado" if settled_count == 1 else "pendentes liquidados"
        msg += f" {settled_count} {label}."
    if snapshots_count:
        msg += f" {snapshots_count} saldos atualizados."
    return {"message": msg}


# ============================================================================
# FRONTEND SERVING
# ============================================================================
# Os assets do Vite têm hash no nome (index-DW-xOgHF.css), então o conteúdo
# daquele arquivo nunca muda: pode ficar em cache para sempre.
ASSETS_CACHE_CONTROL = "public, max-age=31536000, immutable"

# Já o index.html aponta para os hashes atuais. Ele precisa ser revalidado a
# cada deploy; com ETag o browser recebe 304 e não baixa o HTML de novo.
INDEX_CACHE_CONTROL = "no-cache"


def _index_etag(path: Path) -> str:
    """ETag forte do index, derivado de mtime e tamanho do arquivo.

    Args:
        path: Caminho do `index.html`.

    Returns:
        O ETag entre aspas, pronto para o cabeçalho `ETag`.
    """
    stat = path.stat()
    base = f"{stat.st_mtime_ns}-{stat.st_size}"
    return f'"{hashlib.md5(base.encode(), usedforsecurity=False).hexdigest()}"'


def _etag_matches(if_none_match: str | None, etag: str) -> bool:
    """Compara o `If-None-Match` da requisição com o ETag atual.

    Args:
        if_none_match: Valor cru do cabeçalho, que pode listar vários ETags.
        etag: ETag atual do recurso.

    Returns:
        `True` quando o cliente já tem a versão atual e merece um 304.
    """
    if not if_none_match:
        return False
    if if_none_match.strip() == "*":
        return True
    candidates = {
        candidate.strip().removeprefix("W/")
        for candidate in if_none_match.split(",")
    }
    return etag in candidates


class ImmutableStaticFiles(StaticFiles):
    """Serve arquivos estáticos versionados por hash com cache de longo prazo."""

    async def get_response(self, path: str, scope: Any) -> Response:
        """Adiciona o `Cache-Control` imutável às respostas bem-sucedidas.

        Args:
            path: Caminho relativo do arquivo dentro do diretório montado.
            scope: Escopo ASGI da requisição.

        Returns:
            A resposta do arquivo, com o cabeçalho de cache aplicado.
        """
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = ASSETS_CACHE_CONTROL
        return response


if FRONTEND_DIST.exists():
    app.mount(
        "/assets",
        ImmutableStaticFiles(directory=FRONTEND_DIST / "assets"),
        name="assets",
    )

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_react_app(full_path: str, request: Request) -> Response:
        """Serve o SPA para qualquer rota não-API (fallback do frontend).

        Args:
            full_path: Caminho requisitado (ignorado, sempre devolve o index).
            request: Requisição, usada para checar o `If-None-Match`.

        Returns:
            O `index.html` do build do frontend, ou `304` quando o cliente já
            tem a versão atual. Sempre com `Cache-Control: no-cache`.
        """
        index_path = FRONTEND_DIST / "index.html"
        etag = _index_etag(index_path)
        headers = {"Cache-Control": INDEX_CACHE_CONTROL, "ETag": etag}

        if _etag_matches(request.headers.get("if-none-match"), etag):
            return Response(status_code=304, headers=headers)

        return FileResponse(index_path, headers=headers)
else:
    app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

    @app.get("/", include_in_schema=False)
    async def home() -> FileResponse:
        """Serve a página inicial legada quando o build do frontend não existe.

        Returns:
            A página estática de `app/static/index.html`.
        """
        return FileResponse(BASE_DIR / "static" / "index.html")
