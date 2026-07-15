from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.orm import DeclarativeBase
from pathlib import Path

# Async SQLite connection (stable absolute path under backend/data)
DB_PATH = Path(__file__).resolve().parent / "data" / "gowrox.db"
DATABASE_URL = f"sqlite+aiosqlite:///{DB_PATH}"

# Shared database engine
engine = create_async_engine(
    DATABASE_URL,
    echo=False,  # set True to log SQL
)

if engine.sync_engine.dialect.name == "sqlite":
    @event.listens_for(engine.sync_engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record) -> None:  # type: ignore[no-untyped-def]
        del connection_record
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("PRAGMA foreign_keys=ON")
        finally:
            cursor.close()

# Session factory (one session per request)
SessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

# Base class for ORM models
class Base(DeclarativeBase):
    pass


async def get_session() -> AsyncSession:
    """FastAPI dependency that yields a DB session."""
    async with SessionLocal() as session:
        yield session


async def get_foreign_keys_pragma(session: AsyncSession) -> int:
    result = await session.execute(text("PRAGMA foreign_keys"))
    value = result.scalar_one_or_none()
    if value is None:
        return 0
    return int(value)
