from datetime import timedelta

from app import clock
from tests.conftest import N
from tests.test_books import acct, cat, party
from tests.test_collections import invoice


def test_scenario_delay_pushes_cash_later(owner):
    owner.post("/api/accounts", json={"name": "Extra", "kind": "bank"})
    a = acct(owner, "bank")
    pid = party(owner, "Slow Payer")
    t = clock.today()
    invoice(owner, pid, 300000, 5, -10)
    sup = party(owner, "Supplier", "supplier")
    r = owner.post("/api/invoices", json={"kind": "payable", "party_id": sup, "total_kobo": N(400000), "issue_date": t.isoformat(), "due_date": (t + timedelta(days=3)).isoformat(), "category_id": cat(owner, "Stock and goods")})
    assert r.status_code == 200, r.text
    base = owner.post("/api/scenario", json={}).json()
    late = owner.post("/api/scenario", json={"delay_days": 60}).json()
    assert base["changed"] is False and late["changed"] is True
    assert late["scenario"][-1]["in"] <= base["scenario"][-1]["in"] or sum(w["in"] for w in late["scenario"]) <= sum(w["in"] for w in base["scenario"])
    assert base["cash_kobo"] == late["cash_kobo"] and len(base["scenario"]) == 12
    ex = owner.post("/api/scenario", json={"one_off_kobo": N(900000), "one_off_week": 1}).json()
    assert ex["lowest"]["balance_kobo"] < base["lowest"]["balance_kobo"]


def test_duplicate_detection_and_insight(owner):
    a = acct(owner, "bank")
    b = {"kind": "in", "amount_kobo": N(7000), "account_id": a, "category_id": cat(owner, "Sales"), "note": "Counter"}
    owner.post("/api/txns", json=b); owner.post("/api/txns", json=b)
    w = owner.get("/api/watch").json()["anomalies"]
    assert w and w[0]["type"] == "duplicate"
    assert any(i["id"].startswith("dup-") for i in owner.get("/api/reports/insights").json())


def test_scores_grade_reliability(owner):
    a = acct(owner, "bank")
    pid = party(owner, "Always Late")
    t = clock.today()
    for n in range(3):
        invoice(owner, pid, 1000, 40, 25)
    invs = [i for i in owner.get("/api/invoices?kind=receivable").json()] if False else None
    r = owner.get("/api/scores?kind=customer").json()["items"]
    assert r and r[0]["grade"] in "CD" and r[0]["late_now"] == 3
