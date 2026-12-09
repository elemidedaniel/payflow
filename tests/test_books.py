from datetime import timedelta

from app import clock
from tests.conftest import N


def meta(c):
    return c.get("/api/meta").json()


def cat(c, name):
    return next(x["id"] for x in meta(c)["categories"] if x["name"] == name)


def acct(c, kind="cash"):
    return next(a["id"] for a in meta(c)["accounts"] if a["kind"] == kind)


def party(c, name, kind="customer", **kw):
    r = c.post("/api/parties", json={"name": name, "kind": kind, **kw})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_setup_once_and_login(client):
    assert client.get("/api/auth/status").json()["needs_setup"] is True
    r = client.post("/api/auth/setup", json={"business": "Shop", "owner_name": "Ade", "username": "ade", "password": "pass1234"})
    assert r.status_code == 200
    assert client.post("/api/auth/setup", json={"business": "XX", "owner_name": "Bob", "username": "bob", "password": "pass1234"}).status_code == 409
    client.post("/api/auth/logout")
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/login", json={"username": "ade", "password": "nope"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "ADE", "password": "pass1234"}).status_code == 200


def test_login_locks_after_five_fails(client, owner):
    client.post("/api/auth/logout")
    for _ in range(5):
        client.post("/api/auth/login", json={"username": "ade", "password": "bad"})
    assert client.post("/api/auth/login", json={"username": "ade", "password": "pass1234"}).status_code == 429


def test_csrf_header_needed_for_writes(owner):
    r = owner.post("/api/parties", json={"name": "Z", "kind": "customer"}, headers={"x-requested-with": ""})
    assert r.status_code == 403


def test_cash_balance_follows_money(owner):
    c, cash = owner, acct(owner)
    assert owner.get("/api/reports/home").json()["cash_kobo"] == N(100_000)
    c.post("/api/txns", json={"kind": "in", "amount_kobo": N(25_000), "account_id": cash, "category_id": cat(c, "Sales")})
    c.post("/api/txns", json={"kind": "out", "amount_kobo": N(4_000), "account_id": cash, "category_id": cat(c, "Transport")})
    assert c.get("/api/reports/home").json()["cash_kobo"] == N(121_000)


def test_transfer_moves_between_accounts_not_profit(owner):
    c, cash, bank = owner, acct(owner), acct(owner, "bank")
    c.post("/api/txns", json={"kind": "transfer", "amount_kobo": N(30_000), "account_id": cash, "to_account_id": bank})
    h = c.get("/api/reports/home").json()
    assert h["cash_kobo"] == N(100_000)
    assert {a["name"]: a["balance_kobo"] for a in h["accounts"]}["Bank account"] == N(30_000)
    assert h["month"]["income_kobo"] == 0 and h["month"]["cost_kobo"] == 0


def test_validation(owner):
    c, cash = owner, acct(owner)
    for amt in (0, -5, 10**15):
        assert c.post("/api/txns", json={"kind": "in", "amount_kobo": amt, "account_id": cash}).status_code == 400
    tomorrow = (clock.today() + timedelta(days=1)).isoformat()
    assert c.post("/api/txns", json={"kind": "in", "amount_kobo": 100, "account_id": cash, "date": tomorrow}).status_code == 400
    assert c.post("/api/txns", json={"kind": "in", "amount_kobo": 100, "account_id": cash, "category_id": cat(c, "Rent")}).status_code == 400   # cost category on money in


def test_credit_sale_is_income_when_sold_and_cash_when_paid(owner):
    c, cash = owner, acct(owner)
    ngozi = party(c, "Ngozi")
    inv = c.post("/api/invoices", json={"kind": "receivable", "party_id": ngozi, "total_kobo": N(50_000), "category_id": cat(c, "Sales")}).json()
    h = c.get("/api/reports/home").json()
    assert h["cash_kobo"] == N(100_000)                       # no cash yet
    assert h["month"]["income_kobo"] == N(50_000)             # but it is income
    assert h["owed_to_you"]["total"] == N(50_000)
    c.post(f"/api/parties/{ngozi}/settle", json={"amount_kobo": N(20_000), "account_id": cash})
    h = c.get("/api/reports/home").json()
    assert h["cash_kobo"] == N(120_000) and h["owed_to_you"]["total"] == N(30_000)
    assert h["month"]["income_kobo"] == N(50_000)              # payment is not income again
    assert inv["number"] == "INV-0001"


def test_payment_goes_to_oldest_bill_and_cannot_overpay(owner):
    c, cash = owner, acct(owner)
    p = party(c, "Tunde")
    today = clock.today()
    old = c.post("/api/invoices", json={"kind": "receivable", "party_id": p, "total_kobo": N(10_000), "issue_date": (today - timedelta(days=30)).isoformat(), "due_date": (today - timedelta(days=16)).isoformat()}).json()
    new = c.post("/api/invoices", json={"kind": "receivable", "party_id": p, "total_kobo": N(10_000)}).json()
    c.post(f"/api/parties/{p}/settle", json={"amount_kobo": N(12_000), "account_id": cash})
    invs = {i["id"]: i for i in c.get("/api/invoices?kind=receivable").json()}
    assert invs[old["id"]]["status"] == "paid"
    assert invs[new["id"]]["open_kobo"] == N(8_000)
    r = c.post(f"/api/parties/{p}/settle", json={"amount_kobo": N(9_000), "account_id": cash})
    assert r.status_code == 400 and r.json()["code"] == "overpay"


def test_credit_limit_needs_confirmation(owner):
    c = owner
    p = party(c, "Hotel", credit_limit_kobo=N(30_000))
    body = {"kind": "receivable", "party_id": p, "total_kobo": N(40_000)}
    r = c.post("/api/invoices", json=body)
    assert r.status_code == 409 and r.json()["code"] == "over_limit"
    assert c.post("/api/invoices", json={**body, "force": True}).status_code == 200


def test_wrong_kind_of_party_is_refused(owner):
    s = party(owner, "Feed Mill", "supplier")
    assert owner.post("/api/invoices", json={"kind": "receivable", "party_id": s, "total_kobo": 1000}).status_code == 400


def test_supplier_bill_is_a_cost_and_paying_it_is_cash_out(owner):
    c, cash = owner, acct(owner)
    s = party(c, "Grand Feed Mill", "supplier")
    c.post("/api/invoices", json={"kind": "payable", "party_id": s, "total_kobo": N(80_000), "category_id": cat(c, "Stock and goods")})
    h = c.get("/api/reports/home").json()
    assert h["month"]["cost_kobo"] == N(80_000) and h["cash_kobo"] == N(100_000) and h["you_owe"]["total"] == N(80_000)
    c.post(f"/api/parties/{s}/settle", json={"amount_kobo": N(80_000), "account_id": cash})
    h = c.get("/api/reports/home").json()
    assert h["cash_kobo"] == N(20_000) and h["you_owe"]["total"] == 0 and h["month"]["cost_kobo"] == N(80_000)


def test_undo_entry_and_invoice_rules(owner):
    c, cash = owner, acct(owner)
    t = c.post("/api/txns", json={"kind": "in", "amount_kobo": N(5_000), "account_id": cash}).json()["id"]
    assert c.delete(f"/api/txns/{t}").status_code == 200
    assert c.get("/api/reports/home").json()["cash_kobo"] == N(100_000)
    assert c.delete(f"/api/txns/{t}").status_code == 404
    p = party(c, "Ola")
    inv = c.post("/api/invoices", json={"kind": "receivable", "party_id": p, "total_kobo": N(9_000)}).json()["id"]
    c.post(f"/api/parties/{p}/settle", json={"amount_kobo": N(1_000), "account_id": cash})
    assert c.delete(f"/api/invoices/{inv}").status_code == 400
    pay = c.get(f"/api/parties/{p}").json()["txns"][0]["id"]
    c.delete(f"/api/txns/{pay}")
    assert c.delete(f"/api/invoices/{inv}").status_code == 200


def test_pnl_owner_money_not_a_cost_and_unsorted_shown(owner):
    c, cash = owner, acct(owner)
    c.post("/api/txns", json={"kind": "in", "amount_kobo": N(100_000), "account_id": cash, "category_id": cat(c, "Sales")})
    c.post("/api/txns", json={"kind": "out", "amount_kobo": N(30_000), "account_id": cash, "category_id": cat(c, "Rent")})
    c.post("/api/txns", json={"kind": "out", "amount_kobo": N(20_000), "account_id": cash, "category_id": cat(c, "Owner took money")})
    c.post("/api/txns", json={"kind": "out", "amount_kobo": N(5_000), "account_id": cash})
    p = c.get("/api/reports/pnl").json()
    assert p["income_kobo"] == N(100_000) and p["cost_kobo"] == N(35_000) and p["profit_kobo"] == N(65_000)
    assert p["owner_took_kobo"] == N(20_000) and p["margin_pct"] == 65.0
    assert any(r["name"] == "Not sorted yet" for r in p["costs"])
    assert len(c.get("/api/txns?unsorted=true").json()) == 1


def test_cashier_can_only_sell_today(owner):
    c = owner
    assert c.post("/api/users", json={"name": "Chi", "username": "chi", "password": "till1", "role": "cashier"}).status_code == 200
    cash = acct(c)
    c.post("/api/auth/logout")
    c.post("/api/auth/login", json={"username": "chi", "password": "till1"})
    assert c.post("/api/txns", json={"kind": "in", "amount_kobo": N(2_000), "account_id": cash}).status_code == 200
    assert c.post("/api/txns", json={"kind": "out", "amount_kobo": N(2_000), "account_id": cash}).status_code == 403
    assert c.get("/api/reports/home").status_code == 403
    assert c.get("/api/till").json()["total_kobo"] == N(2_000)
    assert "balance_kobo" not in c.get("/api/meta").json()["accounts"][0]
    assert c.get("/api/users").status_code == 403


def test_accountant_reads_but_cannot_write(owner):
    c = owner
    c.post("/api/users", json={"name": "Acc", "username": "acc", "password": "audit123", "role": "accountant"})
    cash = acct(c)
    c.post("/api/auth/logout")
    c.post("/api/auth/login", json={"username": "acc", "password": "audit123"})
    assert c.get("/api/reports/pnl").status_code == 200
    assert c.get("/api/export/transactions.csv").status_code == 200
    assert c.post("/api/txns", json={"kind": "in", "amount_kobo": 100, "account_id": cash}).status_code == 403


def test_close_day_reports_difference(owner):
    c, cash = owner, acct(owner)
    c.post("/api/txns", json={"kind": "in", "amount_kobo": N(10_000), "account_id": cash})
    r = c.post("/api/close", json={"account_id": cash, "counted_kobo": N(109_000)}).json()
    assert r["expected_kobo"] == N(110_000) and r["difference_kobo"] == -N(1_000)
    assert any(f["id"] == "till-diff" for f in c.get("/api/reports/insights").json())


def test_insights_flag_late_customers_and_runway(owner):
    c, cash = owner, acct(owner)
    p = party(c, "Late Larry")
    today = clock.today()
    c.post("/api/invoices", json={"kind": "receivable", "party_id": p, "total_kobo": N(60_000), "issue_date": (today - timedelta(days=40)).isoformat(), "due_date": (today - timedelta(days=26)).isoformat()})
    ids = {f["id"] for f in c.get("/api/reports/insights").json()}
    assert "late-customers" in ids


def test_csv_export(owner):
    c, cash = owner, acct(owner)
    c.post("/api/txns", json={"kind": "in", "amount_kobo": 12345, "account_id": cash, "category_id": cat(c, "Sales"), "note": "bread, rolls"})
    text = c.get("/api/export/transactions.csv").text
    assert "123.45" in text and '"bread, rolls"' in text


def test_duplicate_party_name_refused(owner):
    party(owner, "Same")
    assert owner.post("/api/parties", json={"name": "same", "kind": "customer"}).status_code == 400


def test_daily_backup_copies_and_prunes(tmp_path):
    import sqlite3
    from app import backup
    db = tmp_path / "payflow.db"
    con = sqlite3.connect(db); con.execute("create table t(x)"); con.execute("insert into t values (1)"); con.commit(); con.close()
    out = backup.daily_backup(f"sqlite:///{db}")
    assert out and out.exists() and sqlite3.connect(out).execute("select x from t").fetchone() == (1,)
    assert backup.daily_backup(f"sqlite:///{db}") == out          # once a day
    for i in range(20):
        (out.parent / f"payflow-2020-01-{i + 1:02d}.db").write_bytes(b"x")
    backup.daily_backup(f"sqlite:///{db}")
    assert len(list(out.parent.glob("payflow-*.db"))) == backup.KEEP


def test_business_types_public_and_seed_specific_categories(client):
    types = client.get("/api/business-types").json()
    assert len(types) >= 40 and {"key", "label", "icon", "group"} <= set(types[0])
    r = client.post("/api/auth/setup", json={"business": "Green Acres", "owner_name": "Ade", "username": "ade", "password": "pass1234", "business_type": "poultry", "opening_bank_kobo": 5_000_00})
    assert r.status_code == 200
    m = client.get("/api/meta").json()
    names = {c["name"] for c in m["categories"]}
    assert {"Egg sales", "Feed", "Vaccines and drugs", "Sales", "Rent"} <= names
    assert len(names) == len(m["categories"])                       # no duplicates
    assert m["business_type"]["key"] == "poultry"
    assert next(a for a in m["accounts"] if a["kind"] == "bank")["balance_kobo"] == 5_000_00


def test_unknown_business_type_refused(client):
    r = client.post("/api/auth/setup", json={"business": "Shop", "owner_name": "Ade", "username": "ade", "password": "pass1234", "business_type": "spaceship"})
    assert r.status_code == 400


def test_changing_business_type_adds_categories_without_removing(owner):
    before = {c["name"] for c in meta(owner)["categories"]}
    r = owner.put("/api/business", json={"name": "Test Shop", "business_type": "salon"}).json()
    after = {c["name"] for c in meta(owner)["categories"]}
    assert before <= after and "Hair and styling" in after and r["categories_added"] > 0


def test_custom_category_and_duplicates(owner):
    r = owner.post("/api/categories", json={"name": "Church donations", "kind": "income"})
    assert r.status_code == 200 and r.json()["icon"]
    assert owner.post("/api/categories", json={"name": "church donations", "kind": "income"}).status_code == 400


def test_change_own_password(owner):
    assert owner.post("/api/auth/password", json={"current": "wrong", "new": "newpass99"}).status_code == 400
    assert owner.post("/api/auth/password", json={"current": "pass1234", "new": "newpass99"}).status_code == 200
    owner.post("/api/auth/logout")
    assert owner.post("/api/auth/login", json={"username": "ade", "password": "pass1234"}).status_code == 401
    assert owner.post("/api/auth/login", json={"username": "ade", "password": "newpass99"}).status_code == 200


def test_owner_resets_staff_password_but_not_own(owner):
    uid = owner.post("/api/users", json={"name": "Chi", "username": "chi", "password": "till1", "role": "cashier"}).json()["id"]
    assert owner.put(f"/api/users/{uid}/password", json={"password": "till2"}).status_code == 200
    me_id = owner.get("/api/auth/me").json()["user"]["id"]
    assert owner.put(f"/api/users/{me_id}/password", json={"password": "xxxxxxxx1"}).status_code == 400


def test_cli_reset_owner(owner):
    from app import cli
    assert cli.main(["reset-owner", "ade", "brandnew88"]) == 0
    owner.post("/api/auth/logout")
    assert owner.post("/api/auth/login", json={"username": "ade", "password": "brandnew88"}).status_code == 200
    assert cli.main(["reset-owner", "nobody", "brandnew88"]) == 1
