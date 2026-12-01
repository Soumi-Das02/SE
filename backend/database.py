import os
from pathlib import Path
from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.orm import declarative_base, sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.getenv("LAB_DB_PATH", str(BASE_DIR / "lab_management.db")))
SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(
    SQLALCHEMY_DATABASE_URL,
    connect_args={"check_same_thread": False},
)


@event.listens_for(Engine, "connect")
def set_sqlite_pragma(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    """Yield a database session per request."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def generate_prefixed_id(db, model, id_column, prefix: str) -> str:
    """Generate the next sequential prefixed ID such as PAT-0001."""
    rows = db.query(id_column).all()
    max_num = 0
    expected_prefix = f"{prefix}-"
    for (val,) in rows:
        if isinstance(val, str) and val.startswith(expected_prefix):
            suffix = val[len(expected_prefix):]
            if suffix.isdigit():
                max_num = max(max_num, int(suffix))
    return f"{prefix}-{max_num + 1:04d}"
