import os
from pathlib import Path
from typing import Optional

from sqlalchemy import Integer, create_engine, event, func
from sqlalchemy.orm import Session, declarative_base, sessionmaker
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent.parent
Base = declarative_base()


def get_config(key: str, default: Optional[str] = None) -> Optional[str]:
    """Read configuration from environment first, then st.secrets with safe local fallback."""
    env_val = os.getenv(key)
    if env_val:
        return env_val
    try:
        secret_val = st.secrets.get(key)
        if secret_val is not None and str(secret_val).strip():
            return str(secret_val).strip()
    except Exception:
        pass
    return default


def resolve_db_path() -> Path:
    """Resolve the SQLite database file path (default lab_management.db next to app.py)."""
    configured = get_config("LAB_DB_PATH")
    if configured:
        return Path(configured)
    return BASE_DIR / "lab_management.db"


@st.cache_resource
def _get_cached_db(db_path_str: str):
    """Create cached SQLAlchemy engine, initialize schema, and seed empty DB once per app start."""
    engine = create_engine(
        f"sqlite:///{db_path_str}",
        connect_args={"check_same_thread": False},
    )

    @event.listens_for(engine, "connect")
    def set_sqlite_pragma(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    import core.models  # noqa: F401
    from core.seed import seed_database

    Base.metadata.create_all(bind=engine)
    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = session_factory()
    try:
        seed_database(db)
    finally:
        db.close()

    return engine, session_factory


def ensure_db_ready() -> None:
    """Ensure SQLite tables and initial seed data exist."""
    _get_cached_db(str(resolve_db_path()))


def open_session() -> Session:
    """Open a new SQLAlchemy session bound to the cached SQLite engine."""
    _, session_factory = _get_cached_db(str(resolve_db_path()))
    return session_factory()


def generate_prefixed_id(db: Session, model, id_column, prefix: str) -> str:
    """Generate the next sequential prefixed ID (e.g. PAT-0001) via SQL max-suffix query."""
    expected_prefix = f"{prefix}-"
    prefix_len = len(expected_prefix)
    max_num = (
        db.query(
            func.coalesce(
                func.max(func.cast(func.substr(id_column, prefix_len + 1), Integer)),
                0,
            )
        )
        .filter(
            id_column.like(f"{expected_prefix}%"),
            func.length(id_column) > prefix_len,
        )
        .scalar()
    ) or 0
    return f"{prefix}-{int(max_num) + 1:04d}"
