from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


def make_engine(url: str):
    kw = {"connect_args": {"check_same_thread": False}} if url.startswith("sqlite") else {"pool_pre_ping": True}
    return create_engine(url, **kw)


engine = make_engine(settings.database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


# Columns added to tables that already exist on running systems. create_all() only creates missing tables, so these
# are added with ALTER TABLE when they are missing (works on SQLite and PostgreSQL). Existing rows get the default.
ADDED_COLUMNS = [
    ("credit_accounts", "side", "VARCHAR(10) NOT NULL DEFAULT 'receivable'"),
    ("credit_accounts", "supplier_id", "VARCHAR(40) NOT NULL DEFAULT ''"),
]


def _add_missing_columns(bind) -> None:
    from sqlalchemy import inspect, text
    insp = inspect(bind)
    tables = set(insp.get_table_names())
    with bind.begin() as conn:
        for table, column, ddl in ADDED_COLUMNS:
            if table in tables and column not in {c["name"] for c in insp.get_columns(table)}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))


def init_db(bind=None) -> None:
    from . import models  # noqa: F401  (register tables)
    Base.metadata.create_all(bind or engine)
    _add_missing_columns(bind or engine)
