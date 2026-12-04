from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from .config import settings


class Base(DeclarativeBase):
    pass


if settings.database_url.startswith("sqlite"):
    sqlite_path = settings.database_url.replace("sqlite:///", "", 1).replace("sqlite://", "", 1)
    database_file = Path(sqlite_path).expanduser().resolve()
    database_file.parent.mkdir(parents=True, exist_ok=True)
    connect_args = {"check_same_thread": False}
else:
    database_file = None
    connect_args = {}

engine = create_engine(settings.database_url, connect_args=connect_args, pool_pre_ping=True, hide_parameters=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def lock_rows_for_update(db: Session, model, ids):
    # Acquire row locks in ascending order to keep concurrent operations consistent.
    for item_id in sorted(set(ids)):
        db.scalar(
            select(model.id)
            .where(model.id == item_id)
            .with_hint(model, "WITH (UPDLOCK, HOLDLOCK)", dialect_name="mssql")
            .with_for_update()
        )
