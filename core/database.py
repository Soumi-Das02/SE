from contextlib import contextmanager
from contextvars import ContextVar
import os
from pathlib import Path
import time
from typing import Optional
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import Integer, create_engine, event, func, inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, declarative_base, sessionmaker
import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx

BASE_DIR = Path(__file__).resolve().parent.parent
Base = declarative_base()

_TIMING_STATS: ContextVar[Optional[dict]] = ContextVar("_db_timing_stats", default=None)
_ACTIVE_PAGE_SESSION: ContextVar[Optional["_LazyPageSession"]] = ContextVar(
    "_active_page_session", default=None
)
_SHARED_TIMING_LOCK = __import__("threading").Lock()
_SHARED_TIMING_STATS: Optional[dict] = None


def is_db_timing_enabled() -> bool:
    """Return True when terminal DB query timing is enabled via DB_TIMING=1."""
    return os.getenv("DB_TIMING") == "1"


def begin_page_timing(label: str) -> None:
    """Start per-page-run DB query counter and timer when DB_TIMING=1."""
    global _SHARED_TIMING_STATS
    if not is_db_timing_enabled():
        return
    entry = {
        "label": label,
        "queries": 0,
        "db_ms": 0.0,
        "wall_start": time.perf_counter(),
    }
    _TIMING_STATS.set(entry)
    with _SHARED_TIMING_LOCK:
        _SHARED_TIMING_STATS = entry


def finish_page_timing() -> Optional[dict]:
    """Print and return per-page-run DB query count and total duration when DB_TIMING=1."""
    global _SHARED_TIMING_STATS
    stats = _TIMING_STATS.get()
    if stats is None:
        with _SHARED_TIMING_LOCK:
            stats = _SHARED_TIMING_STATS
            _SHARED_TIMING_STATS = None
    else:
        with _SHARED_TIMING_LOCK:
            if _SHARED_TIMING_STATS is stats:
                _SHARED_TIMING_STATS = None
    _TIMING_STATS.set(None)
    if stats is None:
        return None
    wall_ms = (time.perf_counter() - stats["wall_start"]) * 1000.0
    result = {
        "label": stats["label"],
        "queries": stats["queries"],
        "db_ms": round(stats["db_ms"], 1),
        "wall_ms": round(wall_ms, 1),
    }
    if is_db_timing_enabled():
        print(
            f"[DB_TIMING SUMMARY] {result['label']} | queries={result['queries']} "
            f"| db_time={result['db_ms']:.1f} ms | wall_time={result['wall_ms']:.1f} ms",
            flush=True,
        )
    return result


def _attach_timing_listeners(engine) -> None:
    """Attach cursor-execute listeners for DB_TIMING=1 (logs SQL summary + duration only)."""
    if not is_db_timing_enabled():
        return

    @event.listens_for(engine, "before_cursor_execute")
    def _before_cursor_execute(conn, _cursor, _statement, _parameters, _context, _executemany):
        conn.info.setdefault("_query_start_times", []).append(time.perf_counter())

    @event.listens_for(engine, "after_cursor_execute")
    def _after_cursor_execute(conn, _cursor, statement, _parameters, _context, _executemany):
        starts = conn.info.get("_query_start_times")
        if not starts:
            return
        elapsed_ms = (time.perf_counter() - starts.pop()) * 1000.0
        stats = _TIMING_STATS.get()
        if stats is not None:
            stats["queries"] += 1
            stats["db_ms"] += elapsed_ms
        else:
            with _SHARED_TIMING_LOCK:
                if _SHARED_TIMING_STATS is not None:
                    _SHARED_TIMING_STATS["queries"] += 1
                    _SHARED_TIMING_STATS["db_ms"] += elapsed_ms
        sql_preview = " ".join(statement.strip().split())[:100]
        print(f"[DB_TIMING] {elapsed_ms:7.1f} ms | {sql_preview}", flush=True)


class DatabaseConnectionError(RuntimeError):
    """Sanitized database connection error that never exposes credentials or URLs."""


def get_config(key: str, default: Optional[str] = None) -> Optional[str]:
    """Read configuration from environment first, then st.secrets with safe fallback."""
    env_val = os.getenv(key)
    if env_val and env_val.strip():
        return env_val.strip()
    try:
        secret_val = st.secrets.get(key)
        if secret_val is not None and str(secret_val).strip():
            return str(secret_val).strip()
    except Exception:
        pass
    return default


def normalize_database_url(raw_url: str) -> str:
    """Normalize a PostgreSQL URL to postgresql+psycopg2:// and ensure sslmode=require."""
    cleaned = raw_url.strip()
    if not cleaned:
        raise RuntimeError(
            "DATABASE_URL is empty. Set DATABASE_URL in the environment or in .streamlit/secrets.toml."
        )

    parts = urlsplit(cleaned)
    scheme = parts.scheme.lower()
    if scheme in ("postgres", "postgresql"):
        target_scheme = "postgresql+psycopg2"
    elif scheme == "postgresql+psycopg2":
        target_scheme = "postgresql+psycopg2"
    else:
        raise RuntimeError(
            "Unsupported DATABASE_URL scheme. Only PostgreSQL (postgres:// or postgresql://) URLs are supported."
        )

    query_params = parse_qsl(parts.query, keep_blank_values=True)
    has_sslmode = any(k.lower() == "sslmode" for k, _ in query_params)
    if not has_sslmode:
        query_params.append(("sslmode", "require"))

    return urlunsplit(
        (
            target_scheme,
            parts.netloc,
            parts.path,
            urlencode(query_params),
            parts.fragment,
        )
    )


def resolve_database_url(prefer_direct: bool = False) -> str:
    """Resolve and normalize DATABASE_URL (or DATABASE_URL_DIRECT when prefer_direct=True)."""
    raw_url: Optional[str] = None
    if prefer_direct:
        raw_url = get_config("DATABASE_URL_DIRECT")
    if not raw_url:
        raw_url = get_config("DATABASE_URL")

    if not raw_url:
        raise RuntimeError(
            "DATABASE_URL is not configured. Set DATABASE_URL in the environment or in .streamlit/secrets.toml."
        )
    return normalize_database_url(raw_url)


def create_postgres_engine(db_url: str, *, pooled: bool = True):
    """Create a SQLAlchemy PostgreSQL engine configured for Neon and PgBouncer transaction pooling."""
    kwargs = {
        "pool_pre_ping": True,
        "connect_args": {"connect_timeout": 10},
    }
    if pooled:
        kwargs.update(
            {
                "pool_size": 2,
                "max_overflow": 3,
                "pool_recycle": 240,
            }
        )
    engine = create_engine(db_url, **kwargs)
    _attach_timing_listeners(engine)
    return engine


def _run_with_retry(fn, attempts: int = 3, delay_seconds: float = 2.0):
    """Run `fn()` with retries for suspended Neon compute wake-up; zero delay when awake."""
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception:  # pragma: no cover - network timing path
            if attempt < attempts:
                time.sleep(delay_seconds)
    raise DatabaseConnectionError(
        "Unable to connect to the PostgreSQL database after multiple attempts. "
        "Please verify your database configuration and try again in a few seconds."
    ) from None


def _ensure_schema_on_engine(target_engine) -> None:
    """Inspect tables in a single query (with Neon wake-up retry) and run create_all only if needed."""
    def _inspect_and_create():
        existing_tables = set(inspect(target_engine).get_table_names())
        expected_tables = set(Base.metadata.tables.keys())
        if not expected_tables.issubset(existing_tables):
            Base.metadata.create_all(bind=target_engine)

    _run_with_retry(_inspect_and_create, attempts=3, delay_seconds=2.0)


@st.cache_resource(show_spinner="Connecting to database...")
def _get_cached_db(db_url: str):
    """Create cached PostgreSQL engine, initialize missing tables (via direct URL if set), and seed if empty."""
    engine = create_postgres_engine(db_url, pooled=True)

    import core.models  # noqa: F401
    from core.seed import seed_database

    direct_url = get_config("DATABASE_URL_DIRECT")
    ddl_url = normalize_database_url(direct_url) if direct_url else db_url

    if ddl_url != db_url:
        ddl_engine = create_postgres_engine(ddl_url, pooled=False)
        try:
            _ensure_schema_on_engine(ddl_engine)
        finally:
            ddl_engine.dispose()
    else:
        _ensure_schema_on_engine(engine)

    session_factory = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def _run_seed_check():
        db = session_factory()
        try:
            seed_database(db)
        except SQLAlchemyError:
            db.rollback()
            raise
        finally:
            db.close()

    if ddl_url != db_url:
        _run_with_retry(_run_seed_check, attempts=3, delay_seconds=2.0)
    else:
        _run_seed_check()

    return engine, session_factory


def ensure_db_ready() -> None:
    """Ensure PostgreSQL tables and initial seed data exist, showing a friendly UI error on failure."""
    try:
        db_url = resolve_database_url(prefer_direct=False)
        _get_cached_db(db_url)
    except Exception as exc:
        if get_script_run_ctx() is not None:
            if isinstance(exc, DatabaseConnectionError):
                st.error(str(exc))
            elif isinstance(exc, RuntimeError) and "DATABASE_URL" in str(exc):
                st.error(str(exc))
            else:
                st.error(
                    "Database initialization failed. Please verify your DATABASE_URL configuration and try again."
                )
            st.stop()
        if isinstance(exc, DatabaseConnectionError):
            raise
        raise DatabaseConnectionError(
            str(exc) if "DATABASE_URL" in str(exc) else "Database initialization failed."
        ) from None


def open_session() -> Session:
    """Open a new SQLAlchemy session bound to the cached PostgreSQL engine."""
    db_url = resolve_database_url(prefer_direct=False)
    _, session_factory = _get_cached_db(db_url)
    return session_factory()


class _LazyPageSession:
    """Lazy single-session container shared by multiple uncached calls within a page run."""

    def __init__(self) -> None:
        self._session: Optional[Session] = None

    def get_or_open(self) -> Session:
        if self._session is None:
            self._session = open_session()
        return self._session

    def close(self, *, rollback: bool = False) -> None:
        if self._session is not None:
            try:
                if rollback:
                    self._session.rollback()
            finally:
                self._session.close()
                self._session = None

    def __getattr__(self, name: str):
        return getattr(self.get_or_open(), name)


def get_active_page_session() -> Optional[_LazyPageSession]:
    """Return the active `_LazyPageSession` for the current `with page_session():` block, if any."""
    return _ACTIVE_PAGE_SESSION.get()


@contextmanager
def page_session():
    """Share one SQLAlchemy session (opened lazily on first uncached query) with rollback on error."""
    existing = _ACTIVE_PAGE_SESSION.get()
    if existing is not None:
        yield existing
        return

    holder = _LazyPageSession()
    token = _ACTIVE_PAGE_SESSION.set(holder)
    failed = False
    try:
        yield holder
    except Exception:
        failed = True
        raise
    finally:
        _ACTIVE_PAGE_SESSION.reset(token)
        holder.close(rollback=failed)


def generate_prefixed_id(db: Session, model, id_column, prefix: str) -> str:
    """Generate the next sequential prefixed ID (e.g. PAT-0001) safely for concurrent writers."""
    expected_prefix = f"{prefix}-"
    prefix_len = len(expected_prefix)

    # Acquire a transaction-scoped advisory lock per prefix (released on commit/rollback;
    # compatible with PgBouncer transaction pooling) so concurrent inserts do not collide.
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:lock_name))"),
        {"lock_name": f"prefixed_id:{prefix}"},
    )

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
            func.substr(id_column, prefix_len + 1).op("~")("^[0-9]+$"),
        )
        .scalar()
    ) or 0
    return f"{prefix}-{int(max_num) + 1:04d}"
