import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.db.session import build_engine, build_sessionmaker, init_database


@pytest.fixture
async def db_session() -> AsyncSession:
    engine = build_engine("sqlite+aiosqlite://")
    await init_database(engine)
    maker = build_sessionmaker(engine)
    async with maker() as session:
        yield session
        await session.rollback()
    await engine.dispose()


@pytest.fixture
async def app():
    settings = Settings(database_url="sqlite+aiosqlite://", password_rounds=1_000)
    from app.main import create_app

    application = create_app(settings)
    await init_database(application.state.engine)
    yield application
    await application.state.engine.dispose()
