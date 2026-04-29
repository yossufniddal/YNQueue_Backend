from sqlalchemy import create_engine, URL
from sqlalchemy.engine import Connection, Engine

from .config import get_settings


def _build_engine() -> Engine:
    s = get_settings()
    url = URL.create(
        "mssql+pymssql",
        username=s.db_user,
        password=s.db_password,
        host=s.db_host,
        port=s.db_port,
        database=s.db_name,
    )
    return create_engine(
        url,
        pool_size=5,
        max_overflow=10,
        pool_pre_ping=True,
        pool_recycle=3600,
        future=True,
    )


_engine: Engine | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = _build_engine()
    return _engine


def get_db() -> Connection:
    """FastAPI dependency: yields a connection inside a transaction.

    Auto-commits on success, rolls back on exception.
    """
    with get_engine().begin() as conn:
        yield conn


def get_db_autocommit() -> Connection:
    """FastAPI dependency: yields an autocommit connection.

    Use for endpoints that call stored procedures which manage their own
    BEGIN TRAN/COMMIT — autocommit at the connection level prevents nested
    transactions and lets the proc's transactional logic work as designed.
    """
    eng = get_engine()
    with eng.connect().execution_options(isolation_level="AUTOCOMMIT") as conn:
        yield conn
