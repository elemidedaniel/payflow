"""Branches, payroll and receipt photos."""
import base64
from datetime import timedelta

import httpx
import pytest

from app import clock, receipts
from tests.conftest import N
from tests.test_books import acct, cat, party
from tests.test_v18 import cashier


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Nothing in these tests may reach Groq: the assistant's own daily check is switched off and its call point is blocked."""
    from app import assistant
    monkeypatch.setattr(assistant, "run_if_due", lambda db: None)
    monkeypatch.setattr(assistant, "_groq", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("blocked in tests")))


def txn(c, kind, amt, a, category, **kw):
    r = c.post("/api/txns", json={"kind": kind, "amount_kobo": N(amt), "account_id": a, "category_id": cat(c, category), **kw})
    assert r.status_code == 200, r.text
    return r.json()["id"]


# ---------- branches ----------
def test_branches_stamp_entries_and_report_adds_up(owner):
    a = acct(owner, "cash")
    ikeja = owner.post("/api/branches", json={"name": "Ikeja Shop"}).json()["id"]
    lekki = owner.post("/api/branches", json={"name": "Lekki Shop"}).json()["id"]
    assert owner.post("/api/branches", json={"name": "ikeja shop"}).status_code == 400        # no look-alike names
    txn(owner, "in", 10000, a, "Sales", branch_id=ikeja)
    txn(owner, "in", 6000, a, "Sales", branch_id=lekki)
    txn(owner, "out", 2000, a, "Rent", branch_id=lekki)
    txn(owner, "in", 1000, a, "Sales")                                             # no branch
    r = owner.get("/api/reports/branches").json()
    rows = {b["name"]: b for b in r["branches"]}
    assert rows["Ikeja Shop"]["income_kobo"] == N(10000) and rows["Lekki Shop"]["profit_kobo"] == N(4000) and rows["No branch"]["income_kobo"] == N(1000)
    assert sum(b["income_kobo"] for b in r["branches"]) == r["total"]["income_kobo"] == N(17000)
    assert sum(b["profit_kobo"] for b in r["branches"]) == r["total"]["profit_kobo"] == N(15000)
    assert owner.get("/api/reports/pnl", params={"branch": lekki}).json()["income_kobo"] == N(6000)
    assert owner.get("/api/reports/pnl", params={"branch": 0}).json()["income_kobo"] == N(1000)
    assert owner.get("/api/reports/pnl").json()["income_kobo"] == N(17000)
    assert owner.post("/api/txns", json={"kind": "in", "amount_kobo": N(5), "account_id": a, "branch_id": 9999}).status_code == 400


def test_person_tied_to_a_branch_cannot_pick_another(owner):
    a = acct(owner, "cash")
    ikeja = owner.post("/api/branches", json={"name": "Ikeja"}).json()["id"]
    lekki = owner.post("/api/branches", json={"name": "Lekki"}).json()["id"]
    owner.post("/api/users", json={"name": "Chi", "username": "chi", "password": "till2026", "role": "cashier"})
    uid = next(u["id"] for u in owner.get("/api/users").json() if u["username"] == "chi")
    assert owner.put(f"/api/users/{uid}/branch", json={"branch_id": ikeja}).status_code == 200
    c = cashier(owner, "chi")
    assert c.post("/api/txns", json={"kind": "in", "amount_kobo": N(500), "account_id": a, "branch_id": lekki}).status_code == 200
    rows = {b["name"]: b for b in owner.get("/api/reports/branches").json()["branches"]}
    assert rows["Ikeja"]["income_kobo"] == N(500) and rows["Lekki"]["income_kobo"] == 0            # stamped Ikeja, the request for Lekki was ignored
    assert c.put(f"/api/users/{uid}/branch", json={"branch_id": lekki}).status_code == 403
    assert c.post("/api/branches", json={"name": "Mine"}).status_code == 403
    assert c.get("/api/branches").json()["mine"] == ikeja
    # closing a branch frees its people and keeps its history in the comparison
    owner.delete(f"/api/branches/{ikeja}")
    assert next(u for u in owner.get("/api/users").json() if u["id"] == uid)["branch_id"] is None
    names = [b["name"] for b in owner.get("/api/reports/branches").json()["branches"]]
    assert "Ikeja (closed)" in names


def test_branch_on_credit_sales_and_opening_balances(owner):
    b = owner.post("/api/branches", json={"name": "Ikeja"}).json()["id"]
    pid = party(owner, "Ada")
    r = owner.post("/api/invoices", json={"kind": "receivable", "party_id": pid, "total_kobo": N(9000), "category_id": cat(owner, "Sales"), "branch_id": b})
    assert r.status_code == 200
    assert owner.get("/api/reports/pnl", params={"branch": b}).json()["income_kobo"] == N(9000)
    owner.post("/api/import/sheet/commit", json={"kind": "customers", "text": "name,balance\nOld Debt,5000\n"})
    assert owner.get("/api/reports/pnl").json()["income_kobo"] == N(9000)             # opening balance is not income


# ---------- payroll ----------
def test_advance_then_payroll_total_cost_is_the_salary(owner):
    a = acct(owner, "cash")
    sid = owner.post("/api/staff", json={"name": "Chi Obi", "salary_kobo": N(50000), "title": "Cashier", "phone": "0803 123 4567"}).json()["id"]
    assert owner.post("/api/staff", json={"name": "chi obi"}).status_code == 400
    t = clock.today()
    month = f"{t.year}-{t.month:02d}"
    adv = owner.post(f"/api/staff/{sid}/advance", json={"amount_kobo": N(15000), "account_id": a, "note": "school fees"}).json()["id"]
    assert owner.get("/api/staff").json()["items"][0]["advance_kobo"] == N(15000)
    pv = owner.get("/api/payroll/preview", params={"month": month}).json()
    row = pv["rows"][0]
    assert (row["salary_kobo"], row["advance_kobo"], row["deduct_kobo"], row["net_kobo"], row["paid"]) == (N(50000), N(15000), N(15000), N(35000), False)
    assert owner.post(f"/api/staff/{sid}/advance", json={"amount_kobo": 0, "account_id": a}).status_code == 400
    r = owner.post("/api/payroll/run", json={"month": month, "account_id": a, "lines": [{"staff_id": sid, "deduct_kobo": N(15000)}]})
    assert r.status_code == 200 and r.json() == {"month": month, "paid": 1, "net_total_kobo": N(35000)}
    # cost recorded under Salaries = advance 15k + net 35k = the 50k salary
    pnl = owner.get("/api/reports/pnl").json()
    assert next(x for x in pnl["costs"] if x["name"] == "Salaries and wages")["kobo"] == N(50000)
    assert owner.get("/api/staff").json()["items"][0]["advance_kobo"] == 0
    again = owner.post("/api/payroll/run", json={"month": month, "account_id": a, "lines": [{"staff_id": sid, "deduct_kobo": 0}]})
    assert again.status_code == 400 and "already paid" in again.json()["detail"]
    pid = owner.get("/api/payroll/preview", params={"month": month}).json()["rows"][0]["payment_id"]
    sl = owner.get(f"/api/payroll/payments/{pid}/payslip").json()
    assert sl["net_kobo"] == N(35000) and "Advance taken back: ₦15,000" in sl["text"] and "Paid to you: ₦35,000" in sl["text"]
    # undoing the pay restores the advance and removes the cash-out
    assert owner.delete(f"/api/payroll/payments/{pid}").status_code == 200
    assert owner.get("/api/staff").json()["items"][0]["advance_kobo"] == N(15000)
    assert next(x for x in owner.get("/api/reports/pnl").json()["costs"] if x["name"] == "Salaries and wages")["kobo"] == N(15000)
    assert owner.delete(f"/api/staff/{sid}").status_code == 400                       # still owes an advance
    assert owner.delete(f"/api/staff/advances/{adv}").status_code == 200
    assert owner.delete(f"/api/staff/{sid}").status_code == 200


def test_payroll_rules(owner):
    a = acct(owner, "cash")
    s1 = owner.post("/api/staff", json={"name": "Ada", "salary_kobo": N(40000)}).json()["id"]
    s2 = owner.post("/api/staff", json={"name": "Bola"}).json()["id"]                  # no salary set
    t = clock.today()
    month = f"{t.year}-{t.month:02d}"
    nxt = f"{t.year + (t.month == 12)}-{(t.month % 12) + 1:02d}"
    owner.post(f"/api/staff/{s1}/advance", json={"amount_kobo": N(60000), "account_id": a})     # more than a month's pay
    row = owner.get("/api/payroll/preview", params={"month": month}).json()["rows"][0]
    assert row["deduct_kobo"] == N(40000) and row["net_kobo"] == 0                    # take back at most the salary
    assert owner.post("/api/payroll/run", json={"month": month, "account_id": a, "lines": [{"staff_id": s1, "deduct_kobo": N(50000)}]}).status_code == 400   # more than the salary
    assert owner.post("/api/payroll/run", json={"month": month, "account_id": a, "lines": [{"staff_id": s2, "deduct_kobo": 0}]}).status_code == 400            # no salary
    assert owner.post("/api/payroll/run", json={"month": nxt, "account_id": a, "lines": [{"staff_id": s1, "deduct_kobo": 0}]}).status_code == 400              # future month
    assert owner.post("/api/payroll/run", json={"month": month, "account_id": a, "lines": [{"staff_id": s1, "deduct_kobo": 0}, {"staff_id": s1, "deduct_kobo": 0}]}).status_code == 400
    ok = owner.post("/api/payroll/run", json={"month": month, "account_id": a, "lines": [{"staff_id": s1, "deduct_kobo": N(40000)}]})
    assert ok.status_code == 200 and ok.json()["net_total_kobo"] == 0               # fully offset: nothing paid out, advance down to 20k
    assert owner.get("/api/staff").json()["items"][0]["advance_kobo"] == N(20000)
    assert owner.post("/api/payroll/run", json={"month": "2026-13", "account_id": a, "lines": [{"staff_id": s1}]}).status_code in (400, 422)


def test_only_the_owner_reaches_payroll(owner):
    owner.post("/api/users", json={"name": "Mgr", "username": "mgr", "password": "mgr-pass-2026", "role": "manager"})
    from fastapi.testclient import TestClient
    from app.main import app
    m = TestClient(app); m.headers["x-requested-with"] = "payflow"
    assert m.post("/api/auth/login", json={"username": "mgr", "password": "mgr-pass-2026"}).status_code == 200
    c = cashier(owner)
    for cl in (m, c):
        assert cl.get("/api/staff").status_code == 403 and cl.post("/api/staff", json={"name": "X"}).status_code == 403
        assert cl.get("/api/payroll/preview", params={"month": "2026-01"}).status_code == 403
        assert cl.post("/api/payroll/run", json={"month": "2026-01", "account_id": 1, "lines": []}).status_code == 403


# ---------- receipt photo ----------
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 200).decode()


def _key(owner):
    owner.put("/api/assistant/settings", json={"groq_key": "gsk_test_key_123456"})


def test_receipt_scan_reads_checks_and_never_saves(owner, monkeypatch):
    acct(owner, "cash")
    _key(owner)
    seen = []
    t = clock.today()
    reply = f'{{"vendor":"Mama Joy Stores","date":"{t.isoformat()}","total":"₦12,500","currency":"NGN","items":[{{"name":"Rice","amount":10000}},{{"name":"Sugar","amount":2500}}]}}'
    monkeypatch.setattr(receipts, "_call", lambda key, mime, b64: (seen.append((key, mime)), reply)[1])
    before = owner.get("/api/txns", params={"month": f"{t.year}-{t.month:02d}"}).json()
    r = owner.post("/api/receipts/scan", json={"image_b64": PNG, "mime": "image/png"})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["amount_kobo"] == N(12500) and d["vendor"] == "Mama Joy Stores" and d["kind"] == "out" and d["warnings"] == [] and len(d["items"]) == 2
    assert seen == [("gsk_test_key_123456", "image/png")]
    assert owner.get("/api/txns", params={"month": f"{t.year}-{t.month:02d}"}).json() == before        # a scan saves nothing
    assert owner.get("/api/assistant").json()["settings"]["ai_used"] == 1


def test_receipt_warnings_and_failures(owner, monkeypatch):
    a = acct(owner, "cash")
    _key(owner)
    t = clock.today()
    rep = {}
    monkeypatch.setattr(receipts, "_call", lambda *a_: rep["v"])
    txn(owner, "out", 3000, a, "Rent")
    rep["v"] = f'{{"vendor":"X","date":"{(t + timedelta(days=9)).isoformat()}","total":3000,"currency":"USD","items":[{{"name":"A","amount":1000}}]}}'
    w = owner.post("/api/receipts/scan", json={"image_b64": PNG, "mime": "image/png"}).json()["warnings"]
    text = " ".join(w)
    assert "future" in text and "USD" in text and "add up" in text
    rep["v"] = f'```json\n{{"vendor":"Y","date":"{t.isoformat()}","total":3000,"items":[]}}\n```'          # fenced JSON still parses; same amount/date as an existing entry
    assert any("already have" in x for x in owner.post("/api/receipts/scan", json={"image_b64": PNG, "mime": "image/png"}).json()["warnings"])
    rep["v"] = '{"vendor":"Z","total":null,"items":[]}'
    assert owner.post("/api/receipts/scan", json={"image_b64": PNG, "mime": "image/png"}).status_code == 422
    rep["v"] = "not json at all"
    assert owner.post("/api/receipts/scan", json={"image_b64": PNG, "mime": "image/png"}).status_code == 422
    rep["v"] = '{"total": 99999999999999999999, "items": []}'
    assert owner.post("/api/receipts/scan", json={"image_b64": PNG, "mime": "image/png"}).status_code == 422


def test_receipt_input_checks_and_limits(owner, monkeypatch):
    acct(owner, "cash")
    monkeypatch.setattr(receipts, "_call", lambda *a: '{"total": 100}')
    assert owner.post("/api/receipts/scan", json={"image_b64": PNG, "mime": "image/png"}).status_code == 400          # no key yet
    _key(owner)
    assert owner.post("/api/receipts/scan", json={"image_b64": PNG, "mime": "application/pdf"}).status_code == 400
    assert owner.post("/api/receipts/scan", json={"image_b64": base64.b64encode(b"just text").decode(), "mime": "image/png"}).status_code == 400
    assert owner.post("/api/receipts/scan", json={"image_b64": "!!!not base64", "mime": "image/png"}).status_code == 400
    big = base64.b64encode(b"\x89PNG" + b"0" * 3_600_000).decode()
    assert owner.post("/api/receipts/scan", json={"image_b64": big, "mime": "image/png"}).status_code == 400
    # a provider error becomes a friendly message and still uses up an allowance (so failures cannot be spammed)
    def boom(*a):
        raise httpx.ConnectError("x")
    monkeypatch.setattr(receipts, "_call", boom)
    r = owner.post("/api/receipts/scan", json={"image_b64": PNG, "mime": "image/png"})
    assert r.status_code == 502 and "gsk_" not in r.text
    assert owner.get("/api/assistant").json()["settings"]["ai_used"] == 1
    from app import assistant
    monkeypatch.setattr(assistant, "DAILY_AI_LIMIT", 1)
    assert owner.post("/api/receipts/scan", json={"image_b64": PNG, "mime": "image/png"}).status_code == 429
    c = cashier(owner)
    assert c.post("/api/receipts/scan", json={"image_b64": PNG, "mime": "image/png"}).status_code == 403

