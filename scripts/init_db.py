"""Cria o schema a partir dos modelos ORM em um banco vazio.

Uso pensado para ambientes descartáveis (CI, banco novo local), nunca para
produção: `create_all` só cria o que falta, mas não versiona mudanças como as
migrações do Alembic.

    DATABASE_URL=postgresql+asyncpg://... uv run python scripts/init_db.py
"""

import asyncio

from app.infra.db.models import Base
from app.infra.db.session import engine


async def main() -> None:
    """Cria as tabelas, enums e constraints declarados em `Base.metadata`."""
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
