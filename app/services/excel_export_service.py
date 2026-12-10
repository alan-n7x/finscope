from __future__ import annotations

import io
import datetime
from decimal import Decimal
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.repositories.finance_repository import FinanceRepository



# Colunas exportáveis do Extrato: chave usada pelo frontend -> (rótulo, largura)
STATEMENT_COLUMNS: dict[str, tuple[str, int]] = {
    "date": ("Data", 12),
    "type": ("Tipo", 14),
    "description": ("Descrição", 46),
    "category": ("Categoria", 18),
    "account": ("Conta", 24),
    "payment": ("Forma", 16),
    "amount": ("Valor", 14),
    "status": ("Status", 12),
}


def _statement_cell(key: str, tx: dict) -> object:
    """Valor de uma célula do extrato, coerente com o que a tabela mostra."""
    from decimal import Decimal as _Decimal

    if key == "date":
        return tx["date"]
    if key == "type":
        return tx["type"]
    if key == "description":
        return tx["description"]
    if key == "category":
        return tx["category"]
    if key == "account":
        return tx["account"]
    if key == "payment":
        return tx["payment_method"]
    if key == "status":
        return "Pago" if tx["paid"] == "Sim" else "Pendente"
    if key == "amount":
        amount = _Decimal(str(tx["amount"]))
        if tx["type"] == "Receita":
            return amount
        if tx["type"] == "Despesa":
            return -amount
        return amount
    return ""

class ExcelExportService:
    """Gera o relatório .xlsx sob demanda (Excel é saída, nunca fonte)."""

    @staticmethod
    async def generate_financial_report(session: AsyncSession, month: str | None = None) -> io.BytesIO:
        """Monta o relatório com abas de resumo mensal e lançamentos.

        Args:
            session: Sessão assíncrona para leitura do ledger.
            month: Mês no formato YYYY-MM; omitido usa o mês corrente.

        Returns:
            Buffer posicionado no início, pronto para streaming/download.
        """
        repo = FinanceRepository(session)
        summary = await repo.get_dashboard_summary(month=month)
        transactions = await repo.list_transactions(month=month, limit=1000)
        debts = await repo.list_debts()

        wb = openpyxl.Workbook()

        # ====================================================================
        # ABA 1: Visão Geral / Resumo
        # ====================================================================
        ws_resumo = wb.active
        ws_resumo.title = "Resumo Mensal"
        ws_resumo.views.sheetView[0].showGridLines = True

        header_font = Font(name="Segoe UI", size=14, bold=True, color="FFFFFF")
        header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        
        ws_resumo.merge_cells("A1:D1")
        title_cell = ws_resumo["A1"]
        title_cell.value = f"Finscope — Relatório Financeiro ({summary['month']})"
        title_cell.font = header_font
        title_cell.fill = header_fill
        title_cell.alignment = Alignment(horizontal="center", vertical="center")
        ws_resumo.row_dimensions[1].height = 35

        # KPIs
        kpi_labels = [
            ("Saldo Total em Conta", summary["total_balance"]),
            ("Receitas do Mês", summary["income_month"]),
            ("Despesas do Mês", summary["expense_month"]),
            ("Resultado Líquido", summary["net_month"]),
        ]

        bold_font = Font(name="Segoe UI", size=11, bold=True)
        for i, (label, val) in enumerate(kpi_labels, start=3):
            ws_resumo.cell(row=i, column=1, value=label).font = bold_font
            val_cell = ws_resumo.cell(row=i, column=2, value=val)
            val_cell.number_format = 'R$ #,##0.00'
            val_cell.font = bold_font

        # Contas
        ws_resumo.cell(row=8, column=1, value="Conta Bancária").font = header_font
        ws_resumo.cell(row=8, column=1).fill = header_fill
        ws_resumo.cell(row=8, column=2, value="Saldo Atual").font = header_font
        ws_resumo.cell(row=8, column=2).fill = header_fill

        for idx, acc in enumerate(summary["accounts"], start=9):
            ws_resumo.cell(row=idx, column=1, value=acc["name"])
            c = ws_resumo.cell(row=idx, column=2, value=acc["balance"])
            c.number_format = 'R$ #,##0.00'

        # ====================================================================
        # ABA 2: Lançamentos / Extrato
        # ====================================================================
        ws_txs = wb.create_sheet(title="Lancamentos")
        ws_txs.views.sheetView[0].showGridLines = True

        headers = ["Data", "Tipo", "Categoria", "Descrição", "Forma Pagamento", "Valor", "Essencial", "Pago", "Conta", "Obs"]
        for col_idx, h in enumerate(headers, start=1):
            cell = ws_txs.cell(row=1, column=col_idx, value=h)
            cell.font = Font(name="Segoe UI", size=11, bold=True, color="FFFFFF")
            cell.fill = PatternFill(start_color="334155", end_color="334155", fill_type="solid")
            cell.alignment = Alignment(horizontal="center")

        for row_idx, t in enumerate(transactions, start=2):
            ws_txs.cell(row=row_idx, column=1, value=t["date"])
            ws_txs.cell(row=row_idx, column=2, value=t["type"])
            ws_txs.cell(row=row_idx, column=3, value=t["category"])
            ws_txs.cell(row=row_idx, column=4, value=t["description"])
            ws_txs.cell(row=row_idx, column=5, value=t["payment_method"])
            v_cell = ws_txs.cell(row=row_idx, column=6, value=t["amount"])
            v_cell.number_format = 'R$ #,##0.00'
            ws_txs.cell(row=row_idx, column=7, value=t["essential"])
            ws_txs.cell(row=row_idx, column=8, value=t["paid"])
            ws_txs.cell(row=row_idx, column=9, value=t["account"])
            ws_txs.cell(row=row_idx, column=10, value=t["obs"])

        # Ajuste de largura das colunas
        for ws in [ws_resumo, ws_txs]:
            for col in ws.columns:
                max_len = max(len(str(cell.value or '')) for cell in col)
                col_letter = openpyxl.utils.get_column_letter(col[0].column)
                ws.column_dimensions[col_letter].width = max(max_len + 3, 12)

        output = io.BytesIO()
        wb.save(output)
        output.seek(0)
        return output

    @staticmethod
    async def generate_statement_report(
        session: AsyncSession,
        columns: list[str],
        month: str | None = None,
        category: str | None = None,
        status: str | None = None,
        search: str | None = None,
        description: str | None = None,
        account: str | None = None,
        payment_method: str | None = None,
        tx_type: str | None = None,
        amount_min: float | None = None,
        amount_max: float | None = None,
        category_column: str | None = None,
    ) -> io.BytesIO:
        """Exporta o Extrato exatamente como a pessoa está vendo.

        Uma aba só, com as colunas escolhidas (na ordem escolhida) e os filtros
        ativos. Não é o relatório mensal: aqui a intenção é levar a tela atual.

        Args:
            session: Sessão assíncrona para leitura do ledger.
            columns: Chaves de coluna na ordem desejada (ver STATEMENT_COLUMNS).
            month: Mês no formato YYYY-MM.
            category: Substring da categoria.
            status: "Sim" (pago) ou "Não" (pendente).
            search: Substring da descrição ou observações.
            description: Substring apenas da descrição.
            account: Substring do nome da conta.
            payment_method: Substring da forma de pagamento.
            tx_type: Despesa, Receita ou Transferência.
            amount_min: Valor mínimo.
            amount_max: Valor máximo.

        Returns:
            Buffer posicionado no início, pronto para download.
        """
        valid_columns = [column for column in columns if column in STATEMENT_COLUMNS]
        if not valid_columns:
            valid_columns = list(STATEMENT_COLUMNS)

        repo = FinanceRepository(session)
        transactions = await repo.list_transactions(
            month=month,
            category=category,
            status=status,
            search=search,
            limit=10000,
            description=description,
            account=account,
            payment_method=payment_method,
            tx_type=tx_type,
            amount_min=amount_min,
            amount_max=amount_max,
            category_column=category_column,
        )

        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Extrato"

        header_fill = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
        header_font = Font(bold=True, color="F8FAFC")
        border = Border(bottom=Side(style="thin", color="334155"))

        for index, key in enumerate(valid_columns, start=1):
            label, width = STATEMENT_COLUMNS[key]
            cell = ws.cell(row=1, column=index, value=label)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="left")
            ws.column_dimensions[cell.column_letter].width = width

        for row_index, tx in enumerate(transactions, start=2):
            for col_index, key in enumerate(valid_columns, start=1):
                cell = ws.cell(row=row_index, column=col_index, value=_statement_cell(key, tx))
                cell.border = border
                if key == "amount":
                    cell.number_format = 'R$ #,##0.00'
                if key == "date":
                    cell.alignment = Alignment(horizontal="left")

        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

        stream = io.BytesIO()
        wb.save(stream)
        stream.seek(0)
        return stream

