from datetime import timedelta

from app import clock
from tests.conftest import N
from tests.test_books import acct, cat, party


def post_txn(c, kind, amount, day, category):
    r = c.post("/api/txns", json={"kind": kind, "amount_kobo": N(amount), "date": day.isoformat(), "account_id": acct(c), "category_id": cat(c, category)})
    assert r.status_code == 200, r.text


def test_cashflow_balance_matches_home(owner):
    t = clock.today()
    post_txn(owner, "in", 5000, t - timedelta(days=3), "Sales")
    post_txn(owner, "out", 1200, t - timedelta(days=2), "Rent")
    cash = owner.get("/api/reports/home").json()["cash_kobo"]
    for p in ("d", "w", "m", "y"):
        r = owner.get(f"/api/reports/cashflow?period={p}").json()
        assert r["buckets"][-1]["balance_kobo"] == cash
        assert r["totals"]["net_kobo"] == r["totals"]["in_kobo"] - r["totals"]["out_kobo"]
    d = owner.get("/api/reports/cashflow?period=d").json()
    assert d["totals"]["in_kobo"] == N(5000) and d["totals"]["out_kobo"] == N(1200)
    assert 14 <= len(d["buckets"]) <= 30


def test_transfers_do_not_change_cashflow(owner):
    c = owner
    t = clock.today()
    bank = acct(c, "bank")
    r = c.post("/api/txns", json={"kind": "transfer", "amount_kobo": N(1000), "date": t.isoformat(), "account_id": acct(c), "to_account_id": bank})
    assert r.status_code == 200, r.text
    d = c.get("/api/reports/cashflow?period=d").json()
    assert d["totals"]["in_kobo"] == 0 and d["totals"]["out_kobo"] == 0


def test_projection_needs_history_and_health_is_explained(owner):
    a = owner.get("/api/reports/analytics").json()
    assert a["projection"]["available"] is False
    assert a["health"]["available"] is False  # nothing recorded: no score invented
    t = clock.today()
    for i in range(0, 70, 7):
        post_txn(owner, "in", 3000, t - timedelta(days=i), "Sales")
        post_txn(owner, "out", 1000, t - timedelta(days=i), "Rent")
    a = owner.get("/api/reports/analytics").json()
    assert a["projection"]["available"] is True and a["projection"]["avg_weekly_net_kobo"] == N(2000)
    assert len(a["projection"]["points"]) == 9


def test_ageing_buckets_sum_to_total(owner):
    t = clock.today()
    p = party(owner, "Late Co")
    r = owner.post("/api/invoices", json={"kind": "receivable", "party_id": p, "total_kobo": N(900), "issue_date": (t - timedelta(days=50)).isoformat(), "due_date": (t - timedelta(days=40)).isoformat(), "category_id": cat(owner, "Sales")})
    assert r.status_code == 200, r.text
    ag = owner.get("/api/reports/analytics").json()["receivables"]
    assert ag["total_kobo"] == N(900) and ag["buckets"]["d31_60"]["kobo"] == N(900)
    assert sum(b["kobo"] for b in ag["buckets"].values()) == ag["total_kobo"]


def test_analytics_needs_read_permission(owner):
    owner.post("/api/users", json={"name": "Till", "username": "till", "password": "till2026", "role": "cashier"})
    owner.post("/api/auth/logout")
    owner.post("/api/auth/login", json={"username": "till", "password": "till2026"})
    assert owner.get("/api/reports/analytics").status_code == 403
    assert owner.get("/api/reports/cashflow").status_code == 403
