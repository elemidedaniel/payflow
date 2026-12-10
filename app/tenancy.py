"""One private database per business, found by web address (acme.payflow.ng).

Off by default: with PAYFLOW_MULTI unset PayFlow is a single business exactly as before.
On (PAYFLOW_MULTI=1 and PAYFLOW_BASE_DOMAIN=payflow.ng): each business has its own SQLite file, or its own Postgres schema, so one
business can never see another's books. The main domain shows sign-up and "find my business"; sub-domains are the businesses.
"""
from __future__ import annotations

import os
import re
import threading
from collections import OrderedDict

from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

from . import db as core
from .errors import BusinessError

SLUG = re.compile(r"^[a-z0-9](?:[a-z0-9-]{1,28})[a-z0-9]$")
RESERVED = {"www", "app", "api", "admin", "root", "mail", "support", "help", "status", "static", "assets", "billing", "login", "signup", "demo", "test", "payflow", "blog", "docs", "dashboard", "auth", "cdn", "ftp", "smtp"}
MAX_CACHED = 64
_lock = threading.Lock()
_engines: "OrderedDict[str, tuple]" = OrderedDict()


def multi() -> bool:
    return os.getenv("PAYFLOW_MULTI") == "1" and bool(base_domain())


def base_domain() -> str:
    return (os.getenv("PAYFLOW_BASE_DOMAIN") or "").strip().lower().strip(".")


def host_of(request) -> str:
    return (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].split(":")[0].strip().lower()


def resolve(request) -> tuple[str | None, bool]:
    """(tenant slug, is_root). Single-business mode returns (None, False)."""
    if not multi():
        return None, False
    h, b = host_of(request), base_domain()
    if h in (b, "www." + b):
        return None, True
    if h.endswith("." + b):
        label = h[: -len(b) - 1]
        if "." not in label:
            return label, False
    raise BusinessError("There is no PayFlow business at this address.", "no_tenant", 404)


def check_slug(slug: str) -> str:
    s = (slug or "").strip().lower()
    if not SLUG.match(s):
        raise BusinessError("The web address must be 3 to 30 letters, numbers or dashes, and cannot start or end with a dash.")
    if s in RESERVED:
        raise BusinessError("That address is reserved. Please choose another.")
    return s


def _url(slug: str) -> tuple[str, str | None]:
    base = core.DB_URL
    if base.startswith("sqlite"):
        folder = core.DATA_DIR / "tenants"
        folder.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{folder / (slug + '.db')}", None
    return base, "t_" + slug.replace("-", "_")


def exists(slug: str) -> bool:
    url, schema = _url(slug)
    if schema is None:
        return core.Path(url[len("sqlite:///"):]).exists()
    with core.engine.connect() as c:
        return bool(c.execute(text("select 1 from information_schema.schemata where schema_name=:s"), {"s": schema}).scalar())


def engine_for(slug: str):
    with _lock:
        if slug in _engines:
            _engines.move_to_end(slug)
            return _engines[slug][0]
    url, schema = _url(slug)
    eng = core.make_engine(url, schema)
    with _lock:
        _engines[slug] = (eng, sessionmaker(bind=eng, expire_on_commit=False))
        while len(_engines) > MAX_CACHED:
            _, (old, _f) = _engines.popitem(last=False)
            old.dispose()
    return eng


def session_factory(slug: str | None):
    if not slug:
        return core.SessionLocal
    if not exists(slug):
        raise BusinessError("There is no PayFlow business at this address.", "no_tenant", 404)
    engine_for(slug)
    return _engines[slug][1]


def create(slug: str):
    """Make the empty business database and bring it to the current schema."""
    from . import migrate
    if exists(slug):
        raise BusinessError("That address is taken. Please choose another.", "slug_taken", 409)
    url, schema = _url(slug)
    if schema:
        with core.engine.begin() as c:
            c.execute(text(f'create schema "{schema}"'))
    eng = engine_for(slug)
    migrate.upgrade(eng)
    return eng


def all_slugs() -> list[str]:
    if not multi():
        return []
    url, schema = _url("x")
    if schema is None:
        return sorted(p.stem for p in (core.DATA_DIR / "tenants").glob("*.db")) if (core.DATA_DIR / "tenants").exists() else []
    with core.engine.connect() as c:
        return sorted(r[0][2:].replace("_", "-") for r in c.execute(text("select schema_name from information_schema.schemata where schema_name like 't\\_%'")))


def destroy(slug: str) -> None:
    """Remove a half-made business (sign-up failed part way)."""
    with _lock:
        item = _engines.pop(slug, None)
    if item:
        item[0].dispose()
    url, schema = _url(slug)
    if schema:
        with core.engine.begin() as c:
            c.execute(text(f'drop schema if exists "{schema}" cascade'))
    else:
        for suffix in ("", "-wal", "-shm"):
            core.Path(url[len("sqlite:///"):] + suffix).unlink(missing_ok=True)


def upgrade_all() -> int:
    """After an update, bring every business up to the newest database layout. Takes a safety copy of each file first."""
    from . import backup, migrate
    n = 0
    for slug in all_slugs():
        url, schema = _url(slug)
        if schema is None:
            backup.daily_backup(url)
        migrate.upgrade(engine_for(slug))
        n += 1
    return n


def may_get_certificate(domain: str) -> bool:
    """Caddy asks this before it requests an HTTPS certificate, so only real businesses get one."""
    d, b = (domain or "").strip().lower().rstrip("."), base_domain()
    if not multi():
        return False
    if d in (b, "www." + b):
        return True
    if not d.endswith("." + b):
        return False
    label = d[: -len(b) - 1]
    return bool(SLUG.match(label)) and label not in RESERVED and exists(label)
