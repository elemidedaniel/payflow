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
    try:
        from . import ops
        ops.mark("backup", "taken on start")
    except Exception:
        pass
    return target



# ---- manual backups (CLI and the Settings button) ----
import os  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
from datetime import datetime  # noqa: E402

from sqlalchemy.engine import make_url  # noqa: E402


def is_postgres(db_url: str | None = None) -> bool:
    return (db_url or DB_URL).startswith("postgresql")


def db_path(db_url: str | None = None) -> Path:
    url = db_url or DB_URL
    if not url.startswith("sqlite:///"):
        raise RuntimeError("This database is not a single file.")
    return Path(url.removeprefix("sqlite:///"))


def _pg_args(db_url: str) -> tuple[list[str], dict]:
    u = make_url(db_url)
    args = ["-d", u.database or ""]
    if u.host:
        args += ["-h", u.host]
    if u.port:
        args += ["-p", str(u.port)]
    if u.username:
        args += ["-U", u.username]
    env = {**os.environ, **({"PGPASSWORD": u.password} if u.password else {})}
    q = u.query or {}
    if q.get("host") and not u.host:           # socket-style URLs: postgresql://user@/db?host=/tmp&port=5433
        args += ["-h", q["host"]]
    if q.get("port") and not u.port:
        args += ["-p", str(q["port"])]
    return args, env


def make(dest: Path, db_url: str | None = None) -> Path:
    url = db_url or DB_URL
    dest.parent.mkdir(parents=True, exist_ok=True)
    if is_postgres(url):
        if not shutil.which("pg_dump"):
            raise RuntimeError("pg_dump is not installed on this server, so a Postgres backup cannot be made.")
        args, env = _pg_args(url)
        r = subprocess.run(["pg_dump", "-Fc", "--no-owner", *args, "-f", str(dest)], env=env, capture_output=True, text=True)
        if r.returncode:
            raise RuntimeError("Backup failed: " + r.stderr.strip()[:200])
    else:
        src = db_path(url)
        if not src.exists():
            raise FileNotFoundError("There is no database to back up yet.")
        a, b = sqlite3.connect(src), sqlite3.connect(dest)
        try:
            a.backup(b)
        finally:
            a.close()
            b.close()
    dest.chmod(0o600)
    return dest


def restore_postgres(src: Path, db_url: str | None = None) -> None:
    if not shutil.which("pg_restore"):
        raise RuntimeError("pg_restore is not installed on this server.")
    args, env = _pg_args(db_url or DB_URL)
    r = subprocess.run(["pg_restore", "--clean", "--if-exists", "--no-owner", *args, str(src)], env=env, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError("Restore failed: " + r.stderr.strip()[:300])


def default_name(db_url: str | None = None) -> str:
    return f"payflow-{datetime.now():%Y%m%d-%H%M%S}.{'dump' if is_postgres(db_url) else 'db'}"


def default_dir() -> Path:
    return Path.home() / "PayFlow-backups"


def backup_all(folder: Path, keep: int = 14) -> list[Path]:
    """One call that saves everything: the main books and every hosted business. Postgres is a single dump (it holds all businesses)."""
    from . import tenancy
    stamp = datetime.now().strftime("%Y%m%d-%H%M")
    made: list[Path] = []
    if is_postgres():
        made.append(make(folder / f"payflow-all-{stamp}.dump"))
        prefixes = ["payflow-all-"]
    else:
        prefixes = []
        if db_path().exists():
            made.append(make(folder / f"main-{stamp}.db"))
            prefixes.append("main-")
        for slug in tenancy.all_slugs():
            made.append(make(folder / f"{slug}-{stamp}.db", tenancy._url(slug)[0]))
            prefixes.append(slug + "-")
    for pre in set(prefixes):
        olds = sorted((f for f in folder.glob(pre + "*") if f.name[len(pre):len(pre) + 8].isdigit()), key=lambda f: f.stat().st_mtime)
        for old in olds[:-keep]:
            old.unlink()
    return made
