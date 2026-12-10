from datetime import timedelta

from app import clock
from tests.conftest import N
from tests.test_books import acct, cat, party
from tests.test_collections import invoice


def sale(c, a, amt, **kw):
    r = c.post("/api/txns", json={"kind": "in", "amount_kobo": N(amt), "account_id": a, "category_id": cat(c, "Sales"), **kw})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_edit_entry_changes_books_and_is_logged(owner):
    a = acct(owner, "bank")
    t = sale(owner, a, 1000)
    before = owner.get("/api/reports/pnl").json()["income_kobo"]
    r = owner.put(f"/api/txns/{t}", json={"amount_kobo": N(1500), "account_id": a, "date": clock.today().isoformat(), "category_id": cat(owner, "Sales"), "note": "fixed"})
    assert r.status_code == 200, r.text
    assert owner.get("/api/reports/pnl").json()["income_kobo"] == before + N(500)
    assert any(x["action"] == "txn.edit" for x in owner.get("/api/audit").json()["items"])
    assert owner.put(f"/api/txns/{t}", json={"amount_kobo": 0, "account_id": a, "date": clock.today().isoformat()}).status_code == 400


def test_cannot_edit_payments_or_transfers(owner):
    a = acct(owner, "bank")
    pid = party(owner, "Payer")
    invoice(owner, pid, 1000, 5, -5)
    owner.post(f"/api/parties/{pid}/settle", json={"amount_kobo": N(400), "account_id": a})
    pay = next(x for x in owner.get("/api/txns").json() if x.get("invoice_id") or "payment" in (x.get("label", "") + x.get("note", "")).lower())
    r = owner.put(f"/api/txns/{pay['id']}", json={"amount_kobo": N(1), "account_id": a, "date": clock.today().isoformat()})
    assert r.status_code == 400


def test_cashier_cannot_edit(owner):
    a = acct(owner, "bank")
    t = sale(owner, a, 10)
    owner.post("/api/users", json={"name": "Chi", "username": "chi", "password": "till2026", "role": "cashier"})
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        c.headers["x-requested-with"] = "payflow"
        c.post("/api/auth/login", json={"username": "chi", "password": "till2026"})
        assert c.put(f"/api/txns/{t}", json={"amount_kobo": 1, "account_id": a, "date": clock.today().isoformat()}).status_code == 403


def test_digest_staff_and_checklist(owner):
    a = acct(owner, "bank")
    pid = party(owner, "Late One")
    invoice(owner, pid, 5000, 20, 10)
    sale(owner, a, 2000)
    d = owner.get("/api/digest").json()
    assert d["today"]["in_kobo"] == N(2000) and d["attention"] and d["attention"][0]["kobo"] == N(5000)
    s = owner.get("/api/reports/staff").json()
    assert s["people"][0]["name"] == "Ade" and s["people"][0]["sales_kobo"] == N(2000)
    o = owner.get("/api/onboarding").json()
    done = {i["key"]: i["done"] for i in o["items"]}
    assert done["sale"] and done["person"] and not done["backup"] and not done["team"]
    owner.get("/api/backup")
    assert {i["key"]: i["done"] for i in owner.get("/api/onboarding").json()["items"]}["backup"]
