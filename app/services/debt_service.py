from __future__ import annotations

import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.infra.db.models import Debt


class DebtNotFoundError(Exception):
    """A dívida solicitada para exclusão não existe."""


class DebtService:
    """Executa alterações de domínio sobre dívidas."""

    def __init__(self, session: AsyncSession) -> None:
        """Cria o serviço com a sessão da operação atual."""
        self.session = session

    async def delete(self, debt_id: uuid.UUID) -> None:
        """Exclui uma dívida ou falha se o identificador não existir.

        O banco desvincula lançamentos relacionados por meio da FK `SET NULL`,
        mantendo o histórico financeiro intacto.
        """
        debt = await self.session.get(Debt, debt_id)
        if debt is None:
            raise DebtNotFoundError(str(debt_id))

        await self.session.delete(debt)
        await self.session.flush()
