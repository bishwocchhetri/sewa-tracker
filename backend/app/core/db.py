"""Database engine, session factory and append-only audit triggers."""
from __future__ import annotations

from collections.abc import Generator
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.models import Base

_connect_args: dict[str, Any] = {}
if settings.database_url.startswith("sqlite"):
    _connect_args = {"check_same_thread": False, "timeout": 30}

engine: Engine = create_engine(
    settings.database_url,
    connect_args=_connect_args,
    pool_pre_ping=True,
    future=True,
)

if settings.database_url.startswith("sqlite"):

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=30000")
        cursor.close()


SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False, class_=Session)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency: yield a database session and close it afterwards."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def install_audit_guards(target_engine: Engine | None = None) -> None:
    """Install database triggers that make audit_logs append-only.

    PostgreSQL uses a PL/pgSQL trigger function; SQLite uses two triggers.
    The same logic lives in the Alembic migration so production gets it on
    deploy. Calling this function again is safe.
    """
    eng = target_engine or engine
    dialect = eng.dialect.name
    with eng.begin() as conn:
        if dialect == "postgresql":
            conn.execute(
                text(
                    """
                    CREATE OR REPLACE FUNCTION audit_logs_block_mutation()
                    RETURNS trigger AS $$
                    BEGIN
                        RAISE EXCEPTION 'audit_logs is append-only';
                    END;
                    $$ LANGUAGE plpgsql;
                    """
                )
            )
            conn.execute(text("DROP TRIGGER IF EXISTS audit_logs_no_update ON audit_logs"))
            conn.execute(
                text(
                    "CREATE TRIGGER audit_logs_no_update BEFORE UPDATE OR DELETE ON audit_logs "
                    "FOR EACH ROW EXECUTE FUNCTION audit_logs_block_mutation()"
                )
            )
        elif dialect == "sqlite":
            conn.execute(
                text(
                    "CREATE TRIGGER IF NOT EXISTS audit_logs_no_update BEFORE UPDATE ON audit_logs "
                    "BEGIN SELECT RAISE(ABORT, 'audit_logs is append-only'); END"
                )
            )
            conn.execute(
                text(
                    "CREATE TRIGGER IF NOT EXISTS audit_logs_no_delete BEFORE DELETE ON audit_logs "
                    "BEGIN SELECT RAISE(ABORT, 'audit_logs is append-only'); END"
                )
            )


def create_all_for_tests() -> None:
    """Create all tables and triggers. Used only by tests and local demos."""
    Base.metadata.create_all(bind=engine)
    install_audit_guards(engine)
