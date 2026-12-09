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
