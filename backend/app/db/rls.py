"""Bind the Postgres row-level policy to the signed-in user.

SQLite tests skip this. On Postgres the setting is transaction-local.
If it is missing, the policies match no rows.
"""

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession


async def bind_actor(session: AsyncSession, user_id: str) -> None:
    bind = session.bind
    if bind is None or bind.dialect.name != "postgresql":
        return
    await session.execute(
        text("SELECT set_config('seva.user_id', :user_id, true)"),
        {"user_id": user_id},
    )
