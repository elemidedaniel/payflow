"""v20: practice payment links, demo build/top-up, version in status."""
import os
from app import clock, paylinks, demo
from app.version import VERSION


def test_version_in_status(client):
    r = client.get("/api/auth/status")
    assert r.status_code == 200 and r.json().get("version") == VERSION


def test_practice_mode_off_without_env(monkeypatch):
    monkeypatch.delenv("PAYFLOW_DEMO", raising=False)
    assert paylinks.practice() is False


def test_practice_mode_on_with_env(monkeypatch):
    monkeypatch.setenv("PAYFLOW_DEMO", "1")
    assert paylinks.practice() is True
    out = paylinks._practice_call("POST", "/transaction/initialize",
                                  {"reference": "R1", "amount": 1000, "callback_url": "http://x/pay.html", "email": "a@b.c"})
    assert "practice=1" in out["data"]["authorization_url"]
    ok = paylinks._practice_call("GET", "/transaction/verify/R1", None)
    assert ok["data"]["status"] == "success"


def test_demo_builds_and_topup_is_idempotent(tmp_path, monkeypatch):
    from sqlalchemy import create_engine, text
    from sqlalchemy.orm import sessionmaker
    from app import db as dbm
    monkeypatch.setenv("PAYFLOW_DEMO", "1")
    monkeypatch.setattr(demo, "FILES", tmp_path / "files")
    eng = create_engine(f"sqlite:///{tmp_path/'d.db'}")
    S = sessionmaker(bind=eng)
    dbm.Base.metadata.create_all(eng)
    try:
        with S() as db:
            demo.build(db)
            demo.topup(db)
            n1 = db.execute(text("select count(*) from txns")).scalar()
            demo.topup(db)
            n2 = db.execute(text("select count(*) from txns")).scalar()
        assert n1 > 500 and n1 == n2
        assert (tmp_path / "files" / "4-bank-statement.csv").exists()
    finally:
        clock.set_today(None)


def test_pilot_stats_counts_the_three_numbers(tmp_path, monkeypatch):
    from datetime import timedelta
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from app import db as dbm, pilot
    from app.models import Txn, Reminder
    monkeypatch.setenv("PAYFLOW_DEMO", "1")
    monkeypatch.setattr(demo, "FILES", tmp_path / "files")
    eng = create_engine(f"sqlite:///{tmp_path/'p.db'}")
    dbm.Base.metadata.create_all(eng)
    try:
        with sessionmaker(bind=eng)() as db:
            assert pilot.stats(db)["started"] is None and "no entries" in pilot.report("x", pilot.stats(db))
            demo.build(db)
            s = pilot.stats(db)
            assert s["entries"] > 100 and s["started"] and isinstance(s["got_going"], bool)
            assert "Got going" in pilot.report("demo", s)
    finally:
        clock.set_today(None)
