from datetime import timedelta

from app import clock, statements
from tests.conftest import N
from tests.test_books import acct, cat, party

CSV = """Account Statement
Date,Description,Debit,Credit,Balance
01/12/2026,POS purchase MTN airtime,"1,500.00",,98500.00
02/12/2026,Transfer from Mama Joy,,"25,000.00",123500.00
03-Dec-2026,Shop rent December,"150,000.00",,
bad date,oops,10,,
"""


def test_parse_dates_and_amounts():
    assert str(statements.parse_date("03-Dec-2026")) == "2026-12-03" and str(statements.parse_date("1/2/2026")) == "2026-02-01"
    assert statements.parse_amount("1,500.50") == 150050 and statements.parse_amount("(200)") == -20000 and statements.parse_amount("₦ 10") == 1000
    assert statements.parse_amount("") is None


def test_preview_and_commit(owner):
    a = acct(owner, "bank")
    p = party(owner, "Mama Joy")
    r = owner.post("/api/import/preview", json={"account_id": a, "csv_text": CSV})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["summary"]["count"] == 3 and d["skipped_count"] == 1
    assert d["summary"]["in_kobo"] == N(25000) and d["summary"]["out_kobo"] == N(151500)
    rows = {x["desc"]: x for x in d["rows"]}
    assert rows["POS purchase MTN airtime"]["category_id"] == cat(owner, "Internet and data")
    assert rows["Shop rent December"]["category_id"] == cat(owner, "Rent")
    assert rows["Transfer from Mama Joy"]["party_id"] == p
    before = owner.get("/api/reports/home").json()["cash_kobo"]
    c = owner.post("/api/import/commit", json={"account_id": a, "rows": [{"date": x["date"], "kind": x["kind"], "amount_kobo": x["amount_kobo"], "category_id": x["category_id"], "party_id": x["party_id"], "note": x["desc"]} for x in d["rows"]]})
    assert c.status_code == 200 and c.json()["imported"] == 3
    assert owner.get("/api/reports/home").json()["cash_kobo"] == before + N(25000) - N(151500)
    again = owner.post("/api/import/preview", json={"account_id": a, "csv_text": CSV}).json()
    assert again["summary"]["duplicates"] == 3  # importing the same file twice is caught


def test_import_learns_from_history(owner):
    a = acct(owner)
    owner.post("/api/txns", json={"kind": "out", "amount_kobo": N(900), "account_id": a, "category_id": cat(owner, "Marketing"), "note": "Zenith Flyers print"})
    d = owner.post("/api/import/preview", json={"account_id": a, "csv_text": "Date,Narration,Debit,Credit\n05/12/2026,ZENITH FLYERS LTD,2000,\n"}).json()
    assert d["rows"][0]["category_id"] == cat(owner, "Marketing") and d["rows"][0]["source"] == "learned"


def test_import_rejects_unreadable_file(owner):
    r = owner.post("/api/import/preview", json={"account_id": acct(owner), "csv_text": "hello,world\n1,2\n"})
    assert r.status_code == 400 and "column" in r.json()["detail"].lower()


def test_commit_is_all_or_nothing(owner):
    a = acct(owner)
    before = owner.get("/api/reports/home").json()["cash_kobo"]
    t = clock.today().isoformat()
    r = owner.post("/api/import/commit", json={"account_id": a, "rows": [{"date": t, "kind": "in", "amount_kobo": 1000}, {"date": t, "kind": "in", "amount_kobo": -5}]})
    assert r.status_code in (400, 422)
    assert owner.get("/api/reports/home").json()["cash_kobo"] == before


def test_repeating_cost_flow(owner):
    t = clock.today()
    a = acct(owner)
    r = owner.post("/api/recurring", json={"name": "Shop rent", "amount_kobo": N(1500), "frequency": "monthly", "next_date": (t - timedelta(days=2)).isoformat(), "category_id": cat(owner, "Rent"), "account_id": a})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    assert r.json()["status"] == "overdue"
    ins = owner.get("/api/reports/insights").json()
    assert any(f["id"] == "recurring-overdue" for f in ins)
    before = owner.get("/api/reports/home").json()["cash_kobo"]
    p = owner.post(f"/api/recurring/{rid}/pay", json={"account_id": a})
    assert p.status_code == 200
    assert owner.get("/api/reports/home").json()["cash_kobo"] == before - N(1500)
    nxt = p.json()["next_date"]
    assert nxt > t.isoformat() and p.json()["status"] != "overdue"
    assert not any(f["id"] == "recurring-overdue" for f in owner.get("/api/reports/insights").json())
    owner.delete(f"/api/recurring/{rid}")
    assert owner.get("/api/recurring").json()["items"] == []


def test_monthly_keeps_the_day_across_short_months(owner):
    from datetime import date
    from app import recurring
    from app.models import Recurring
    r = Recurring(name="x", amount_kobo=1, frequency="monthly", next_date=date(2027, 1, 31), anchor_day=31)
    n1 = recurring.advance(r, r.next_date)
    assert n1 == date(2027, 2, 28)
    assert recurring.advance(r, n1) == date(2027, 3, 31)


def test_cashier_cannot_import_or_edit_recurring(owner):
    owner.post("/api/users", json={"name": "Till", "username": "till", "password": "till2026", "role": "cashier"})
    owner.post("/api/auth/logout")
    owner.post("/api/auth/login", json={"username": "till", "password": "till2026"})
    assert owner.post("/api/import/preview", json={"account_id": 1, "csv_text": "x"}).status_code == 403
    assert owner.post("/api/recurring", json={"name": "a", "amount_kobo": 1, "frequency": "monthly", "next_date": "2027-01-01"}).status_code == 403


def test_reconcile_finds_differences(owner):
    a = acct(owner, "bank")
    # book only the airtime (a day off) and one entry that is not on the statement
    owner.post("/api/txns", json={"kind": "out", "amount_kobo": N(1500), "account_id": a, "date": "2026-12-02", "category_id": cat(owner, "Internet and data")}).status_code
    owner.post("/api/txns", json={"kind": "out", "amount_kobo": N(777), "account_id": a, "date": "2026-12-02", "category_id": cat(owner, "Internet and data")})
    r = owner.post("/api/import/reconcile", json={"account_id": a, "csv_text": CSV})
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["summary"]["matched"] == 1 and d["matched"][0]["days_apart"] == 1
    assert d["summary"]["not_in_books"] == 2 and d["summary"]["not_on_statement"] == 1 and not d["summary"]["clean"]
    assert d["not_on_statement"][0]["amount_kobo"] == N(777)


def test_reconcile_clean_and_bad_file(owner):
    a = acct(owner, "bank")
    assert owner.post("/api/import/reconcile", json={"account_id": a, "csv_text": "nothing useful here"}).status_code == 400
