"""The daily round prepares suggestions on its own, once a day, and never for lapsed businesses."""
from app import billing, cli, daily, tenancy
from app.models import Proposal
from sqlalchemy import select
from tests.test_tenancy import BASE, hosted, signup  # noqa: F401


def _count(slug):
    with tenancy.session_factory(slug)() as db:
        return len(db.scalars(select(Proposal)).all())


def test_runs_once_a_day_and_skips_lapsed(hosted):
    a = signup(hosted(BASE), "daily-a")
    b = signup(hosted(BASE), "daily-b")
    r1 = daily.run_all()
    assert r1["daily-a"] == "ran" and r1["daily-b"] == "ran"
    assert daily.run_all()["daily-a"] == "already done"      # same day: nothing repeats
    assert _count("daily-a") >= 1                              # the morning note was prepared
    # lapse business b, then reset the day marker: it must be skipped
    from app import assistant
    with tenancy.session_factory("daily-b")() as db:
        assistant._put(db, "assistant.last_run", "2000-01-01")
        db.commit()
    with tenancy.session_factory("daily-b")() as db:
        billing._put(db, "billing.trial_ends", "2000-01-01")
        billing._put(db, "billing.paid_until", "2000-01-01")
        db.commit()
    assert daily.run_all()["daily-b"] == "skipped"
    assert cli.main(["daily"]) == 0


def test_one_failure_does_not_stop_the_rest(hosted, monkeypatch):
    signup(hosted(BASE), "daily-c"); signup(hosted(BASE), "daily-d")
    real = daily._one
    c_factory = tenancy.session_factory("daily-c")
    def flaky(f, slug=""):
        if f is c_factory:
            raise RuntimeError("boom")
        return real(f, slug)
    monkeypatch.setattr(daily, "_one", flaky)
    res = daily.run_all()
    assert res["daily-c"] == "failed" and res["daily-d"] in ("ran", "already done")
    assert cli.main(["daily"]) == 1                          # exit code tells the operator something failed
