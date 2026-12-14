"""Off-server backups (against a real S3 server, moto), health checks, alerts, legal pages, consent."""
import gzip
import os
import sqlite3
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import cli, clock, offsite, ops
from app.main import app


@pytest.fixture()
def s3(monkeypatch):
    from moto.server import ThreadedMotoServer
    srv = ThreadedMotoServer(port=0, verbose=False)
    srv.start()
    host, port = srv.get_host_and_port()
    for k, v in {"PAYFLOW_S3_BUCKET": "pf-test", "PAYFLOW_S3_ENDPOINT": f"http://{host}:{port}", "PAYFLOW_S3_REGION": "us-east-1", "AWS_ACCESS_KEY_ID": "x", "AWS_SECRET_ACCESS_KEY": "y",
                 "PAYFLOW_S3_PREFIX": "payflow/"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("PAYFLOW_BACKUP_KEY", raising=False)
    offsite._client().create_bucket(Bucket="pf-test")
    yield
    srv.stop()


def _db(path, rows=3):
    c = sqlite3.connect(path)
    c.execute("create table t (a text)")
    c.executemany("insert into t values (?)", [(f"row{i}",) for i in range(rows)])
    c.commit()
    c.close()
    return path


def test_upload_roundtrip_plain_and_encrypted(s3, tmp_path, monkeypatch):
    f = _db(tmp_path / "main-20261213-1400.db")
    key = offsite.upload(f)
    assert key == "payflow/main/main-20261213-1400.db.gz"
    raw = offsite._get(key)
    assert gzip.decompress(raw) == f.read_bytes()
    out = offsite.download(key, tmp_path / "back.db")
    assert sqlite3.connect(out).execute("select count(*) from t").fetchone()[0] == 3
    # encrypted: the provider holds ciphertext, and only the key opens it
    monkeypatch.setenv("PAYFLOW_BACKUP_KEY", offsite.generate_key())
    key2 = offsite.upload(tmp_path / "shop-20261213-1400.db")  if (tmp_path / "shop-20261213-1400.db").exists() else offsite.upload(_db(tmp_path / "shop-20261213-1400.db"))
    assert key2.endswith(".db.gz.enc")
    blob = offsite._get(key2)
    assert b"SQLite format" not in blob and b"row0" not in blob
    assert sqlite3.connect(offsite.download(key2, tmp_path / "shop-back.db")).execute("select count(*) from t").fetchone()[0] == 3
    monkeypatch.setenv("PAYFLOW_BACKUP_KEY", offsite.generate_key())           # a different key
    with pytest.raises(RuntimeError, match="does not open"):
        offsite.download(key2, tmp_path / "nope.db")
    monkeypatch.delenv("PAYFLOW_BACKUP_KEY")
    with pytest.raises(RuntimeError, match="encrypted"):
        offsite.download(key2, tmp_path / "nope.db")


def test_prune_keeps_newest_per_business(s3, tmp_path):
    import time
    for i in range(5):
        offsite.upload(_db(tmp_path / f"main-2026121{i}-1400.db"))
        time.sleep(1.05)                                   # S3 timestamps are whole seconds
    offsite.upload(_db(tmp_path / "other-20261210-1400.db"))
    assert offsite.prune("main", keep=2) == 3
    keys = [r["key"] for r in offsite.latest()]
    assert len([k for k in keys if "/main/" in k]) == 2 and any("main-20261214" in k for k in keys)
    assert len([k for k in keys if "/other/" in k]) == 1          # another business is untouched


def test_backup_all_cli_uploads_and_reports_failure(s3, tmp_path, monkeypatch):
    out = tmp_path / "bk"
    monkeypatch.setattr(ops, "_ping", lambda u: pings.append(u))
    pings = []
    monkeypatch.setenv("PAYFLOW_HEARTBEAT_URL", "https://hc.example/abc")
    from app import backup
    from app.db import Base, engine
    Base.metadata.create_all(engine)
    assert cli.main(["backup-all", str(out)]) == 0
    assert any(r["key"].startswith("payflow/main/") for r in offsite.latest())
    assert pings == ["https://hc.example/abc"]
    assert ops.read()["offsite"]["at"]
    # storage unreachable: non-zero exit, no crash, and the heartbeat is NOT sent
    pings.clear()
    monkeypatch.setenv("PAYFLOW_S3_ENDPOINT", "http://127.0.0.1:1")
    monkeypatch.setattr(offsite, "_client", lambda: __import__("boto3").client("s3", endpoint_url="http://127.0.0.1:1", region_name="us-east-1", config=__import__("botocore.config", fromlist=["Config"]).Config(retries={"max_attempts": 1}, connect_timeout=1)))
    assert cli.main(["backup-all", str(out)]) == 1
    assert pings == []


def test_backup_key_and_list_restore(s3, tmp_path, capsys):
    assert cli.main(["backup-key"]) == 0
    assert len(capsys.readouterr().out.strip()) == 44
    offsite.upload(_db(tmp_path / "main-20261213-1400.db"))
    assert cli.main(["offsite-list"]) == 0 and "payflow/main/main-20261213-1400.db.gz" in capsys.readouterr().out
    assert cli.main(["offsite-restore", "payflow/main/main-20261213-1400.db.gz", str(tmp_path / "r.db")]) == 0
    assert (tmp_path / "r.db").stat().st_mode & 0o077 == 0        # not readable by other users


def test_health_levels_and_alerts(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "STATE", tmp_path / "state.json")
    monkeypatch.delenv("PAYFLOW_S3_BUCKET", raising=False)
    rows = {r["name"]: r for r in ops.check()}
    assert rows["Database"]["level"] in ("ok", "warn")
    assert rows["Off-server backups"]["level"] == "warn" and "lost with it" in rows["Off-server backups"]["detail"]
    assert rows["Backups"]["level"] == "warn"                      # never run
    ops.mark("backup")
    assert {r["name"]: r for r in ops.check()}["Backups"]["level"] == "ok"
    # an old backup turns critical
    st = ops.read(); st["backup"]["at"] = (clock.utcnow() - timedelta(hours=100)).isoformat(); ops.STATE.write_text(__import__("json").dumps(st))
    assert {r["name"]: r for r in ops.check()}["Backups"]["level"] == "crit"
    sent = []
    monkeypatch.setattr(ops, "_post", lambda url, payload: sent.append((url, payload)))
    monkeypatch.setenv("PAYFLOW_ALERT_WEBHOOK", "https://hooks.example/x")
    code, text = ops.run_check(send_alert=True)
    assert code == 1 and "FAIL" in text and len(sent) == 1 and "Backups" in sent[0][1]["text"]
    ops.run_check(send_alert=True)
    assert len(sent) == 1                                          # the same problem is not repeated within 12 hours
    monkeypatch.setenv("PAYFLOW_ALERT_WEBHOOK", "http://insecure.example/x")
    assert ops.alert("another problem", "x", force=True) == []     # plain http webhooks are refused
    monkeypatch.delenv("PAYFLOW_HEARTBEAT_URL", raising=False)
    assert ops.heartbeat() is False


def test_alert_email_uses_system_mailer(tmp_path, monkeypatch):
    monkeypatch.setattr(ops, "STATE", tmp_path / "s.json")
    got = []
    from email.message import EmailMessage
    from app import mailer
    monkeypatch.setattr(mailer, "_deliver", lambda m: got.append(m))
    monkeypatch.setenv("PAYFLOW_SMTP_HOST", "smtp.example"); monkeypatch.setenv("PAYFLOW_SMTP_FROM", "alerts@example.com")
    monkeypatch.setenv("PAYFLOW_ALERT_EMAIL", "me@example.com"); monkeypatch.delenv("PAYFLOW_ALERT_WEBHOOK", raising=False)
    assert ops.alert("Backups failed", "details") == ["email"]
    assert got[0]["To"] == "me@example.com" and got[0]["Subject"] == "Backups failed"


def test_healthz_reports_database_down(client, monkeypatch):
    assert client.get("/healthz").json() == {"ok": True}
    from app import db
    class Dead:
        def connect(self): raise RuntimeError("down")
    import app.db
    monkeypatch.setattr(app.db, "engine", Dead())
    r = client.get("/healthz")
    assert r.status_code == 503 and r.json() == {"ok": False}


def test_legal_pages(client, monkeypatch):
    for path, word in (("/privacy", "Privacy Policy"), ("/terms", "Terms of Use")):
        r = client.get(path)
        assert r.status_code == 200 and word in r.text and "Draft" in r.text and "[Your company name]" in r.text
    monkeypatch.setenv("PAYFLOW_LEGAL_NAME", "Daniel <script>alert(1)</script> Ltd")
    monkeypatch.setenv("PAYFLOW_LEGAL_REVIEWED", "1")
    r = client.get("/terms")
    assert "<script>alert" not in r.text and "&lt;script&gt;" in r.text      # whoever's name goes in is escaped
    assert "Draft." not in r.text
    assert "Nigeria Data Protection Act" in client.get("/privacy").text
