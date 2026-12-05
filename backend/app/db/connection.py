"""Cloud SQL connection lifecycle and SQLAlchemy session helpers."""
import os
from pathlib import Path
from threading import RLock
from typing import Generator

from dotenv import load_dotenv
from google.cloud.sql.connector import Connector, IPTypes
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker


_PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(_PROJECT_ROOT / ".env", override=False)

_lock = RLock()
_connector: Connector | None = None
_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


class DatabaseUnavailableError(RuntimeError):
    """Raised when a request cannot obtain or use a database session."""


def _connection_settings() -> tuple[str, str, str, str, IPTypes]:
    required = ("INSTANCE_CONNECTION_NAME", "DB_NAME", "DB_USER", "DB_PASSWORD")
    values = {name: os.getenv(name) for name in required}
    missing = [name for name, value in values.items() if value is None or value == ""]
    if missing:
        raise RuntimeError("Missing required database configuration: " + ", ".join(missing))

    ip_type_name = os.getenv("DB_IP_TYPE", "PUBLIC").upper()
    try:
        ip_type = {"PUBLIC": IPTypes.PUBLIC, "PRIVATE": IPTypes.PRIVATE}[ip_type_name]
    except KeyError as exc:
        raise RuntimeError("DB_IP_TYPE must be PUBLIC or PRIVATE") from exc

    return (
        values["INSTANCE_CONNECTION_NAME"],
        values["DB_NAME"],
        values["DB_USER"],
        values["DB_PASSWORD"],
        ip_type,
    )


def get_engine() -> Engine:
    """Return the process-wide SQLAlchemy engine, creating its connector once."""
    global _connector, _engine
    with _lock:
        if _engine is None and os.getenv("DATABASE_URL"):
            # A plain SQLAlchemy URL (local Postgres, or SQLite for tests) instead of Cloud SQL.
            _engine = create_engine(os.environ["DATABASE_URL"], pool_pre_ping=True)
        if _engine is None:
            instance, database, user, password, ip_type = _connection_settings()
            connector = Connector(ip_type=ip_type)
            try:
                engine = create_engine(
                    "postgresql+pg8000://",
                    creator=lambda: connector.connect(
                        instance,
                        "pg8000",
                        user=user,
                        password=password,
                        db=database,
                    ),
                    pool_pre_ping=True,
                    pool_size=5,
                    max_overflow=5,
                    pool_timeout=30,
                    pool_recycle=1800,
                )
            except Exception:
                connector.close()
                raise
            _connector = connector
            _engine = engine
        return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return a reusable SQLAlchemy session factory bound to the shared engine."""
    global _session_factory
    engine = get_engine()
    with _lock:
        if _session_factory is None:
            _session_factory = sessionmaker(
                bind=engine,
                autoflush=False,
                expire_on_commit=False,
            )
        return _session_factory


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that closes each request's session."""
    try:
        session = get_session_factory()()
    except RuntimeError as exc:
        raise DatabaseUnavailableError("Database unavailable") from exc
    try:
        yield session
    except SQLAlchemyError as exc:
        raise DatabaseUnavailableError("Database unavailable") from exc
    finally:
        session.close()


def test_connection() -> None:
    """Open a real database connection and verify it can execute a trivial query."""
    with get_engine().connect() as connection:
        result = connection.execute(text("SELECT 1")).scalar_one()
    if result != 1:
        raise RuntimeError("Database connectivity check returned an unexpected result")


def shutdown_database() -> None:
    """Dispose pooled connections and close the shared Cloud SQL connector."""
    global _connector, _engine, _session_factory
    with _lock:
        if _engine is not None:
            _engine.dispose()
            _engine = None
        if _connector is not None:
            _connector.close()
            _connector = None
        _session_factory = None
