"""A safety copy of the books, taken once a day when PayFlow starts. Keeps the last 14."""
from __future__ import annotations

import sqlite3
from pathlib import Path

from . import clock
from .db import DB_URL

KEEP = 14


def daily_backup(db_url: str = DB_URL) -> Path | None:
    if not db_url.startswith("sqlite:///"):
        return None
    src = Path(db_url.removeprefix("sqlite:///"))
    if not src.exists() or src.stat().st_size == 0:
        return None
    folder = src.parent / "backups"
    folder.mkdir(exist_ok=True)
    target = folder / f"{src.stem}-{clock.today().isoformat()}.db"
    if not target.exists():
        with sqlite3.connect(src) as a, sqlite3.connect(target) as b:
            a.backup(b)
    for old in sorted(folder.glob(f"{src.stem}-*.db"))[:-KEEP]:
        old.unlink()
    return target



# ---- manual backups (CLI and the Settings button) ----
from datetime import datetime  # noqa: E402


def db_path(db_url: str | None = None) -> Path:
    url = db_url or DB_URL
    if not url.startswith("sqlite:///"):
        raise RuntimeError("Backups here support the built-in SQLite database only.")
    return Path(url.removeprefix("sqlite:///"))


def make(dest: Path) -> Path:
    src = db_path()
    if not src.exists():
        raise FileNotFoundError("There is no database to back up yet.")
    dest.parent.mkdir(parents=True, exist_ok=True)
    a, b = sqlite3.connect(src), sqlite3.connect(dest)
    try:
        a.backup(b)
    finally:
        a.close()
        b.close()
    dest.chmod(0o600)
    return dest


def default_name() -> str:
    return f"payflow-{datetime.now():%Y%m%d-%H%M%S}.db"


def default_dir() -> Path:
    return Path.home() / "PayFlow-backups"
