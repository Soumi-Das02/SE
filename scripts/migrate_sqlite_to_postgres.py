import argparse
from datetime import date, datetime
from pathlib import Path
import sqlite3
import sys
from typing import Any, Dict, List, Tuple

from sqlalchemy import Boolean, Date, DateTime, text

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from core.database import (  # noqa: E402
    Base,
    _connect_with_retry,
    create_postgres_engine,
    resolve_database_url,
)
from core.models import (  # noqa: E402
    AuditLog,
    BillingMaster,
    DoctorMaster,
    OrderItems,
    OrderMaster,
    PatientMaster,
    ResultMaster,
    SampleMaster,
    TestCatalog,
    UserMaster,
)

# Foreign-key-safe insertion order (parent tables before child tables).
MIGRATION_MODELS = [
    PatientMaster,
    UserMaster,
    TestCatalog,
    DoctorMaster,
    OrderMaster,
    OrderItems,
    SampleMaster,
    ResultMaster,
    BillingMaster,
    AuditLog,
]

SERIAL_SEQUENCES: List[Tuple[str, str]] = [
    ("User_Master", "user_id"),
    ("Order_Items", "id"),
    ("Audit_Log", "log_id"),
]


def _coerce_value(col_type: Any, value: Any) -> Any:
    if value is None:
        return None
    if isinstance(col_type, Boolean):
        return bool(value)
    if isinstance(col_type, DateTime):
        if isinstance(value, str):
            return datetime.fromisoformat(value)
        return value
    if isinstance(col_type, Date):
        if isinstance(value, str):
            return date.fromisoformat(value[:10])
        return value
    return value


def _read_sqlite_rows(sqlite_conn: sqlite3.Connection, model) -> List[Dict[str, Any]]:
    table_name = model.__tablename__
    exists = sqlite_conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    if not exists:
        return []

    cursor = sqlite_conn.execute(f'SELECT * FROM "{table_name}"')
    col_names = [desc[0] for desc in cursor.description]
    table_cols = {c.name: c.type for c in model.__table__.columns}

    converted: List[Dict[str, Any]] = []
    for raw_row in cursor.fetchall():
        row_dict: Dict[str, Any] = {}
        for idx, col_name in enumerate(col_names):
            if col_name in table_cols:
                row_dict[col_name] = _coerce_value(table_cols[col_name], raw_row[idx])
        converted.append(row_dict)
    return converted


def migrate(source_path: Path, force: bool = False) -> int:
    if not source_path.exists():
        print(f"ERROR: Source SQLite database not found: {source_path}")
        return 1

    pg_url = resolve_database_url(prefer_direct=True)
    pg_engine = create_postgres_engine(pg_url, pooled=False)

    try:
        print("Connecting to Neon PostgreSQL (with wake-up retry)...")
        _connect_with_retry(pg_engine, attempts=3, delay_seconds=2.0)
        Base.metadata.create_all(bind=pg_engine)

        with pg_engine.connect() as conn:
            non_empty = []
            for model in MIGRATION_MODELS:
                tname = model.__tablename__
                count = conn.execute(text(f'SELECT COUNT(*) FROM "{tname}"')).scalar() or 0
                if count > 0:
                    non_empty.append((tname, count))

            if non_empty and not force:
                print("ABORTED: Target PostgreSQL database already contains data:")
                for tname, count in non_empty:
                    print(f"  - {tname}: {count} row(s)")
                print("Re-run with --force to clear target tables and overwrite with SQLite data.")
                return 1

        sqlite_conn = sqlite3.connect(f"file:{source_path}?mode=ro", uri=True)
        try:
            source_data: Dict[str, List[Dict[str, Any]]] = {
                model.__tablename__: _read_sqlite_rows(sqlite_conn, model)
                for model in MIGRATION_MODELS
            }
        finally:
            sqlite_conn.close()

        with pg_engine.begin() as pg_tx:
            if force:
                for model in reversed(MIGRATION_MODELS):
                    pg_tx.execute(model.__table__.delete())

            for model in MIGRATION_MODELS:
                rows = source_data[model.__tablename__]
                if rows:
                    pg_tx.execute(model.__table__.insert(), rows)

            for table_name, pk_col in SERIAL_SEQUENCES:
                pg_tx.execute(
                    text(
                        f"SELECT setval("
                        f"pg_get_serial_sequence('\"{table_name}\"', '{pk_col}'), "
                        f"COALESCE((SELECT MAX(\"{pk_col}\") FROM \"{table_name}\"), 0) + 1, "
                        f"false)"
                    )
                )

        mismatches = 0
        print("\nMigration Row Count Summary:")
        print(f"{'Table':<18} {'Source (SQLite)':>16} {'Target (Postgres)':>18} {'Status':>10}")
        print("-" * 66)
        with pg_engine.connect() as conn:
            for model in MIGRATION_MODELS:
                tname = model.__tablename__
                src_cnt = len(source_data[tname])
                tgt_cnt = conn.execute(text(f'SELECT COUNT(*) FROM "{tname}"')).scalar() or 0
                status_str = "OK" if src_cnt == tgt_cnt else "MISMATCH"
                if src_cnt != tgt_cnt:
                    mismatches += 1
                print(f"{tname:<18} {src_cnt:>16} {tgt_cnt:>18} {status_str:>10}")

        if mismatches > 0:
            print(f"\nERROR: {mismatches} table(s) had mismatched row counts.")
            return 1

        print("\nMigration completed successfully with all IDs and sequences preserved.")
        return 0
    except Exception as exc:
        print(f"ERROR: Migration failed ({type(exc).__name__}). Check database connectivity and permissions.")
        return 1
    finally:
        pg_engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Copy all data from local lab_management.db (SQLite) into Neon PostgreSQL."
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=ROOT_DIR / "lab_management.db",
        help="Path to source SQLite database file (default: lab_management.db).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Clear existing target PostgreSQL tables before migrating.",
    )
    args = parser.parse_args()
    return migrate(args.source, force=args.force)


if __name__ == "__main__":
    raise SystemExit(main())
