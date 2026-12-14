"""Many businesses on one site: each gets its own private books."""
import shutil

import pytest
from fastapi.testclient import TestClient

from app import tenancy
from app.api import _signups
from app.db import DATA_DIR
from app.main import app

BASE = "payflow.test"


def wipe():
    """Remove every hosted business (files on SQLite, schemas on Postgres) so each test starts clean."""
    from sqlalchemy import text
    from app.db import engine
    for _s, (eng, _f) in list(tenancy._engines.items()):
        eng.dispose()
    tenancy._engines.clear()
    shutil.rmtree(DATA_DIR / "tenants", ignore_errors=True)
    if engine.dialect.name == "postgresql":
        with engine.begin() as c:
            for (name,) in c.execute(text("select schema_name from information_schema.schemata where schema_name like 't\\_%'")).all():
                c.execute(text(f'drop schema "{name}" cascade'))


@pytest.fixture()
def hosted(monkeypatch):
    monkeypatch.setenv("PAYFLOW_MULTI", "1")
    monkeypatch.setenv("PAYFLOW_BASE_DOMAIN", BASE)
    _signups.clear()
    from app import security
    security._fails.clear()
    wipe()

    def at(host):
        c = TestClient(app, base_url=f"http://{host}")
        c.headers["x-requested-with"] = "payflow"
        return c
    with TestClient(app):
        yield at
    wipe()


def signup(root, slug, name="Acme Foods", user="ada", pw="Ada-pass-2026-x"):
    return root.post("/api/tenants", json={"slug": slug, "business": name, "owner_name": "Ada", "username": user, "password": pw, "opening_cash_kobo": 100_000, "agree": True})


def test_signup_creates_a_private_business_and_signs_in_once(hosted):
    root = hosted(BASE)
    r = signup(root, "acme")
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["url"] == f"https://acme.{BASE}" and "#/enter?t=" in j["enter"]
    biz = hosted(f"acme.{BASE}")
    token = j["enter"].split("t=")[1]
    assert biz.post("/api/auth/enter", json={"token": token}).status_code == 200
    assert biz.get("/api/meta").json()["business"] == "Acme Foods"
    assert hosted(f"acme.{BASE}").post("/api/auth/enter", json={"token": token}).status_code == 401  # one use only


def test_two_businesses_never_see_each_other(hosted):
    root = hosted(BASE)
    signup(root, "acme", "Acme Foods", "ada")
    signup(root, "beta", "Beta Tools", "bob", "Bob-pass-2026-x")
    a, b = hosted(f"acme.{BASE}"), hosted(f"beta.{BASE}")
    assert a.post("/api/auth/login", json={"username": "ada", "password": "Ada-pass-2026-x"}).status_code == 200
    assert b.post("/api/auth/login", json={"username": "bob", "password": "Bob-pass-2026-x"}).status_code == 200
    pid = a.post("/api/parties", json={"name": "Only Acme Customer", "kind": "customer"}).json()["id"]
    assert pid and [p["name"] for p in a.get("/api/parties").json()] == ["Only Acme Customer"]
    assert b.get("/api/parties").json() == []
    assert b.get("/api/meta").json()["business"] == "Beta Tools"
    # ada's password does not work on beta, and her session cookie is useless there
    assert hosted(f"beta.{BASE}").post("/api/auth/login", json={"username": "ada", "password": "Ada-pass-2026-x"}).status_code == 401
    stolen = hosted(f"beta.{BASE}")
    stolen.cookies.set("pf_session", a.cookies.get("pf_session") or "x", domain=f"beta.{BASE}")
    assert stolen.get("/api/meta").status_code == 401


def test_lockout_is_per_business(hosted):
    root = hosted(BASE)
    signup(root, "acme"); signup(root, "beta", "Beta", "ada")
    a, b = hosted(f"acme.{BASE}"), hosted(f"beta.{BASE}")
    for _ in range(6):
        a.post("/api/auth/login", json={"username": "ada", "password": "wrong-wrong"})
    assert a.post("/api/auth/login", json={"username": "ada", "password": "Ada-pass-2026-x"}).status_code in (401, 429)
    assert b.post("/api/auth/login", json={"username": "ada", "password": "Ada-pass-2026-x"}).status_code == 200


def test_bad_addresses(hosted):
    root = hosted(BASE)
    assert hosted(f"nobody.{BASE}").get("/api/auth/status").status_code == 404
    assert hosted("evil.example.com").get("/api/auth/status").status_code == 404
    assert hosted(f"a.b.{BASE}").get("/api/auth/status").status_code == 404
    for bad in ("www", "admin", "ab", "-lead", "trail-", "UP per", "x" * 40, "has_underscore", "../etc"):
        assert signup(root, bad).status_code in (400, 422), bad
    assert signup(root, "acme").status_code == 200
    assert signup(root, "acme").status_code == 409  # taken
    assert root.get("/api/tenants/check", params={"slug": "acme"}).json()["ok"] is False
    assert root.get("/api/tenants/check", params={"slug": "fresh-one"}).json()["ok"] is True
    assert root.get("/api/tenants/check", params={"slug": "admin"}).json()["ok"] is False


def test_signup_only_on_root_and_rate_limited(hosted):
    assert signup(hosted(f"acme.{BASE}"), "x1x").status_code == 404
    root = hosted(BASE)
    for i in range(5):
        assert signup(root, f"shop{i}x").status_code == 200
    assert signup(root, "shop9x").status_code == 429


def test_weak_password_leaves_nothing_behind(hosted, monkeypatch):
    from app import security
    monkeypatch.setattr(security, "STRICT", True)
    root = hosted(BASE)
    r = signup(root, "acme", pw="12345678")
    assert r.status_code >= 400
    assert "acme" not in tenancy.all_slugs()
    assert signup(root, "acme", pw="Strong-Pw-9183!").status_code == 200  # the name is free again


def test_root_status_and_single_mode_untouched(hosted, monkeypatch):
    s = hosted(BASE).get("/api/auth/status").json()
    assert s["root"] is True and s["multi"] is True
    monkeypatch.delenv("PAYFLOW_MULTI")
    assert tenancy.resolve.__name__ and not tenancy.multi()


def test_update_brings_every_business_to_the_newest_layout(hosted):
    from sqlalchemy import text
    root = hosted(BASE)
    signup(root, "acme")
    eng = tenancy.engine_for("acme")
    with eng.begin() as c:
        c.execute(text("drop table proposals"))
        c.execute(text("update alembic_version set version_num='0003'"))
    assert tenancy.upgrade_all() == 1
    with eng.connect() as c:
        assert c.execute(text("select count(*) from proposals")).scalar() == 0
        assert c.execute(text("select version_num from alembic_version")).scalar() >= "0004"


def test_certificate_question_for_caddy(hosted):
    root = hosted(BASE)
    signup(root, "acme")
    ask = lambda d: root.get("/_ask", params={"domain": d}).status_code
    assert ask(f"acme.{BASE}") == 200 and ask(BASE) == 200
    assert ask(f"ghost.{BASE}") == 404 and ask("evil.example.com") == 404 and ask(f"admin.{BASE}") == 404 and ask(f"a.b.{BASE}") == 404 and ask("") == 404
    assert root.get("/healthz").status_code == 200  # probes work on any host


def test_backup_all_saves_every_business_and_prunes(hosted, tmp_path):
    import subprocess
    from app import backup
    from app.db import engine
    root = hosted(BASE)
    signup(root, "acme"); signup(root, "beta", "Beta", "bob", "Bob-pass-2026-x")
    made = backup.backup_all(tmp_path)
    assert made and all(f.stat().st_size > 0 for f in made)
    if engine.dialect.name == "postgresql":  # one dump holds every business
        assert len(made) == 1
        listing = subprocess.run(["pg_restore", "-l", str(made[0])], capture_output=True, text=True).stdout
        assert "t_acme" in listing and "t_beta" in listing
        return
    names = sorted(f.name.split("-")[0] for f in made)
    assert "acme" in names and "beta" in names
    for i in range(20):
        (tmp_path / f"acme-2025010{i % 10}{i:02d}-0000.db").write_bytes(b"x")
    backup.backup_all(tmp_path, keep=3)
    assert len(list(tmp_path.glob("acme-*"))) == 3


def test_support_can_reset_a_hosted_owner_password(hosted):
    from app import cli
    root = hosted(BASE)
    signup(root, "acme")
    assert cli.main(["reset-owner", "ada", "Brand-New-Pass-4417", "acme"]) == 0
    assert hosted(f"acme.{BASE}").post("/api/auth/login", json={"username": "ada", "password": "Brand-New-Pass-4417"}).status_code == 200
    assert cli.main(["reset-owner", "ada", "Brand-New-Pass-4417", "ghost"]) == 1
