"""Parser do extrato em PDF do Itaú (conta corrente).

O layout é identificado pelas linhas de lançamento no formato
`DD/MM/YYYY DESCRIÇÃO VALOR`. O saldo de fechamento do dia aparece ora como
`SALDO DO DIA` (layout antigo), ora como uma linha sem descrição
(`DD/MM/YYYY VALOR`, layout novo), e o "saldo em conta" do cabeçalho vira o
snapshot mais recente (data de emissão).

A extração usa `page.extract_text()` porque o PDF do Itaú já entrega uma
linha por lançamento. Este módulo foi movido de `app/import_engine.py` sem
refatorar a extração (ver `docs/PARSERS.md`); a evolução para o modelo de
linhas visuais de `app.parsers.base` fica para quando houver um fixture
anonimizado do Itaú.
"""
from __future__ import annotations

import io
import re
from typing import List

import pdfplumber

from ..import_rules import (
    classify_transfer_type,
    is_self_transfer,
    stable_id,
    suggest_category,
)
from ..schemas import BalanceSnapshot, ImportTransaction
from .base import ParserResult

BANK = "Itaú - Conta corrente"

# Linha de lançamento: DD/MM/YYYY DESCRIÇÃO VALOR
TRANSACTION_RE = re.compile(
    r"^(\d{2}/\d{2}/\d{4})\s+(.+?)\s+(-?\d{1,3}(?:\.\d{3})*,\d{2})"
)

# Linha de saldo de fechamento (layout novo): DD/MM/YYYY VALOR, sem descrição.
BALANCE_LINE_RE = re.compile(
    r"^(\d{2}/\d{2}/\d{4})\s+(-?\d{1,3}(?:\.\d{3})*,\d{2})\s*$"
)

# Apenas estes marcadores indicam saldo; "SALDO DEV" é lançamento.
SALDO_DO_DIA_RE = re.compile(r"\bSALDO DO DIA\b|\bSDO\b")

# Cabeçalho: "Emitido em: DD/MM/YYYY HH:MM:SS" (varia a caixa no PDF).
EMISSION_RE = re.compile(r"emitido em:\s*(\d{2}/\d{2}/\d{4})", re.IGNORECASE)


def _parse_brl(raw: str) -> float:
    """Converte um valor do extrato (`1.234,56`) em float."""
    return float(raw.replace(".", "").replace(",", "."))


def _to_iso(date_str: str) -> str:
    """Converte `DD/MM/YYYY` em `YYYY-MM-DD`."""
    day, month, year = date_str.split("/")
    return f"{year}-{month}-{day}"


def _dedupe_snapshots(snapshots: List[BalanceSnapshot]) -> List[BalanceSnapshot]:
    """Mantém um snapshot por data, com o último valor informado.

    O mesmo dia pode aparecer mais de uma vez (linha de saldo do dia e
    cabeçalho); o último valor é o mais recente e evita violar
    `uq_account_snapshot_date` na confirmação da importação.
    """
    latest: dict[str, float] = {}
    for snapshot in snapshots:
        latest[snapshot.date] = snapshot.balance
    return [
        BalanceSnapshot(date=date, balance=balance)
        for date, balance in latest.items()
    ]


def parse_pdf(file_bytes: bytes) -> ParserResult:
    """Interpreta o extrato em PDF do Itaú (conta corrente).

    Extrai lançamentos por regex de linha, as linhas de saldo do dia como
    snapshots e o "saldo em conta" do cabeçalho como snapshot mais recente.

    Args:
        file_bytes: Conteúdo bruto do arquivo `.pdf` do Itaú.

    Returns:
        Tupla (transações, snapshots de saldo, "Itaú - Conta corrente").
    """
    transactions: List[ImportTransaction] = []
    snapshots: List[BalanceSnapshot] = []
    header_snapshot: BalanceSnapshot | None = None
    balance: float | None = None

    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            text = page.extract_text()
            if not text:
                continue

            lines = text.split("\n")
            for i, line in enumerate(lines):
                # Extract "saldo em conta" from header (first page only)
                if header_snapshot is None and "saldo em conta" in line.lower():
                    # Next line should contain the value: R$ 627,75 R$ 0,00 ...
                    if i + 1 < len(lines):
                        next_line = lines[i + 1]
                        val_match = re.search(r"R\$\s*([\d.]+,\d{2})", next_line)
                        if val_match:
                            try:
                                balance = _parse_brl(val_match.group(1))
                            except ValueError:
                                balance = None

                # Extract emission date from header
                if header_snapshot is None and "emitido em:" in line.lower():
                    date_match = EMISSION_RE.search(line)
                    if date_match and balance is not None:
                        header_snapshot = BalanceSnapshot(
                            date=_to_iso(date_match.group(1)),
                            balance=balance,
                        )

                # Layout novo: linha só com data e saldo de fechamento do dia.
                balance_match = BALANCE_LINE_RE.match(line)
                if balance_match:
                    try:
                        snapshots.append(
                            BalanceSnapshot(
                                date=_to_iso(balance_match.group(1)),
                                balance=_parse_brl(balance_match.group(2)),
                            )
                        )
                    except ValueError:
                        pass
                    continue

                match = TRANSACTION_RE.search(line)
                if not match:
                    continue

                date_str = match.group(1)
                desc = match.group(2).strip()
                val_str = match.group(3)

                # Layout antigo: "SALDO DO DIA" vira snapshot, nunca lançamento.
                if SALDO_DO_DIA_RE.search(desc.upper()):
                    try:
                        snapshots.append(
                            BalanceSnapshot(
                                date=_to_iso(date_str),
                                balance=_parse_brl(val_str),
                            )
                        )
                    except ValueError:
                        pass
                    continue

                try:
                    amount = _parse_brl(val_str)
                except ValueError:
                    continue

                self_transfer = is_self_transfer(desc)
                t_type = classify_transfer_type(desc, amount)
                category = suggest_category(
                    desc, self_transfer, amount=amount, tx_type=t_type
                )
                amount = abs(amount)

                iso_date = _to_iso(date_str)
                tx_id = stable_id("itau", iso_date, f"{amount:.2f}", t_type, desc)

                transactions.append(
                    ImportTransaction(
                        id=tx_id,
                        date=iso_date,
                        type=t_type,
                        description=desc,
                        amount=amount,
                        status="NEW",
                        category=category,
                        account=BANK,
                    )
                )

    # Add header snapshot (saldo em conta) - this is the most recent and accurate
    if header_snapshot:
        snapshots.append(header_snapshot)

    return transactions, _dedupe_snapshots(snapshots), BANK
