from collections.abc import AsyncIterator

from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from aco_api.config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()
engine_options: dict = {"pool_pre_ping": True}
# SQLite's async dialect uses StaticPool for in-memory/test databases and does
# not accept queue-pool sizing arguments. Production PostgreSQL uses a bounded pool.
if settings.database_url.startswith("sqlite+"):
    engine_options.update({"connect_args": {"timeout": 30}})
else:
    engine_options.update({"pool_size": 5, "max_overflow": 10})
engine = create_async_engine(settings.database_url, **engine_options)

if settings.database_url.startswith("sqlite+"):
    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_wal(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()

SessionLocal = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionLocal() as session:
        yield session


async def create_schema_for_tests_or_local() -> None:
    from aco_api import models  # noqa: F401
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
