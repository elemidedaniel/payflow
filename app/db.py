import os
from pathlib import Path

from fastapi import Request
from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATA_DIR = Path(os.getenv("PAYFLOW_DATA", Path(__file__).resolve().parent.parent / "data"))
DATA_DIR.mkdir(parents=True, exist_ok=True)
def normalize_url(url: str) -> str:
    """Hosting services hand out postgres:// or postgresql:// URLs; SQLAlchemy needs to be told which driver."""
    for old in ("postgres://", "postgresql://"):
        if url.startswith(old):
            return "postgresql+psycopg2://" + url[len(old):]
    return url


DB_URL = normalize_url(os.getenv("PAYFLOW_DB_URL", f"sqlite:///{DATA_DIR / 'payflow.db'}"))


class Base(DeclarativeBase):
    pass


def make_engine(url: str = DB_URL, schema: str | None = None):
    sqlite = url.startswith("sqlite")
    args = {"check_same_thread": False} if sqlite else ({"options": f"-csearch_path={schema}"} if schema else {})
    eng = create_engine(url, connect_args=args, **({} if sqlite else {"pool_pre_ping": True, "pool_size": 3 if schema else 5, "max_overflow": 5}))
    if url.startswith("sqlite"):
        @event.listens_for(eng, "connect")
        def _pragmas(conn, _):
            cur = conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.close()
    return eng


engine = make_engine()
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def get_db(request: Request = None):
    """One session per request, on the business the web address belongs to."""
    from . import tenancy
    slug = getattr(request.state, "tenant", None) if request is not None else None
    db = tenancy.session_factory(slug)()
    db.info["tenant"] = slug or ""
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
