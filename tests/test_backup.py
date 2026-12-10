import sqlite3
import tempfile
from pathlib import Path

from app import backup


def test_backup_is_owner_only_and_a_real_database(owner, client):
    r = owner.get("/api/backup")
    assert r.status_code == 200
    if backup.is_postgres():
        assert r.content[:5] == b"PGDMP"
    else:
        assert r.content[:15] == b"SQLite format 3"
        with tempfile.NamedTemporaryFile(suffix=".db") as f:
            f.write(r.content); f.flush()
            assert sqlite3.connect(f.name).execute("select count(*) from users").fetchone()[0] >= 1
    assert owner.post("/api/users", json={"name": "Chi", "username": "chi", "password": "till2026", "role": "cashier"}).status_code == 200
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app) as anon:
        anon.headers["x-requested-with"] = "payflow"
        assert anon.get("/api/backup").status_code in (401, 403)
        assert anon.post("/api/auth/login", json={"username": "chi", "password": "till2026"}).status_code == 200
        assert anon.get("/api/backup").status_code == 403


import pytest


@pytest.mark.skipif(backup.is_postgres(), reason="SQLite file behaviour")
def test_cli_backup_and_reset_refuse_demo(tmp_path, monkeypatch):
    from app import cli
    src = tmp_path / "demo.db"
    sqlite3.connect(src).execute("create table t(x)").connection.commit()
    monkeypatch.setattr(backup, "DB_URL", f"sqlite:///{src}")
    monkeypatch.setattr(backup.Path, "home", lambda: tmp_path)
    assert cli.main(["backup", str(tmp_path / "out")]) == 0 and list((tmp_path / "out").glob("*.db"))
    assert cli.main(["reset"]) == 1 and src.exists()
