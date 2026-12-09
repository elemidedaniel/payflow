from datetime import timedelta

from app import clock
from tests.conftest import N
from tests.test_books import cat, party


def invoice(c, pid, amount, issued_days_ago, due_days_ago):
    t = clock.today()
    r = c.post("/api/invoices", json={"kind": "receivable", "party_id": pid, "total_kobo": N(amount), "issue_date": (t - timedelta(days=issued_days_ago)).isoformat(),
                                      "due_date": (t - timedelta(days=due_days_ago)).isoformat(), "category_id": cat(c, "Sales")})
    assert r.status_code == 200, r.text


def test_queue_ranks_and_tones(owner):
    a, b, ok = party(owner, "Small Late"), party(owner, "Big Very Late"), party(owner, "Not Late")
    invoice(owner, a, 1000, 10, 3)
    invoice(owner, b, 50000, 60, 45)
    invoice(owner, ok, 9000, 1, -10)
    q = owner.get("/api/collections").json()
    assert [r["name"] for r in q["items"]] == ["Big Very Late", "Small Late", "Not Late"]
    tones = {r["name"]: r["tone"] for r in q["items"]}
    assert tones == {"Big Very Late": "final", "Small Late": "friendly", "Not Late": "heads-up"}
    assert q["summary"]["late_count"] == 2 and q["summary"]["late_kobo"] == N(51000) and q["summary"]["never_reminded"] == 2


def test_reminders_are_remembered(owner):
    a = party(owner, "Late Co")
    invoice(owner, a, 1000, 10, 3)
    assert owner.post(f"/api/parties/{a}/reminded", json={"amount_kobo": N(1000)}).status_code == 200
    q = owner.get("/api/collections").json()
    assert q["items"][0]["days_since_reminder"] == 0 and q["summary"]["never_reminded"] == 0 and q["summary"]["recently_reminded"] == 1


def test_paid_customers_leave_the_queue(owner):
    a = party(owner, "Pays Up")
    invoice(owner, a, 1000, 10, 3)
    r = owner.post(f"/api/parties/{a}/settle", json={"amount_kobo": N(1000), "account_id": 1})
    assert r.status_code == 200, r.text
    assert owner.get("/api/collections").json()["items"] == []
