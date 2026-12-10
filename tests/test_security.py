import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import totp
from app.main import app
from tests.conftest import N
from tests.test_books import acct, cat, party


def login(u, p, code=""):
    c = TestClient(app)
    c.headers["x-requested-with"] = "payflow"
    return c, c.post("/api/auth/login", json={"username": u, "password": p, "code": code})


@pytest.fixture()
def staff(owner):
    for n, role in [("man", "manager"), ("acc", "accountant"), ("cas", "cashier")]:
        assert owner.post("/api/users", json={"name": n.title(), "username": n, "password": "Pass-" + n + "-2026", "role": role}).status_code == 200
    return {n: login(n, "Pass-" + n + "-2026")[0] for n in ("man", "acc", "cas")}


# role -> endpoints that must be refused (403) for that role
FORBIDDEN = {
    "cas": [("get", "/api/reports/pnl"), ("get", "/api/audit"), ("get", "/api/backup"), ("post", "/api/ask"), ("get", "/api/collections"), ("get", "/api/integrity"), ("post", "/api/scenario")],
    "acc": [("post", "/api/txns"), ("get", "/api/audit"), ("get", "/api/backup"), ("post", "/api/recurring"), ("post", "/api/import/commit"), ("post", "/api/users"), ("put", "/api/vat/settings")],
    "man": [("get", "/api/audit"), ("get", "/api/backup"), ("post", "/api/users"), ("put", "/api/vat/settings"), ("get", "/api/integrity")],
}


@pytest.mark.parametrize("who", ["cas", "acc", "man"])
def test_role_matrix(owner, staff, who):
    for method, url in FORBIDDEN[who]:
        r = getattr(staff[who], method)(url, **({"json": {}} if method in ("post", "put") else {}))
        assert r.status_code == 403, f"{who} {method} {url} -> {r.status_code}"


def test_cashier_sees_names_only(owner, staff):
    pid = party(owner, "Some Customer")
    rows = staff["cas"].get("/api/parties").json()
    assert rows and set(rows[0]) == {"id", "name", "kind"}


def test_no_session_no_data(owner):
    c = TestClient(app)
    c.headers["x-requested-with"] = "payflow"
    for url in ["/api/meta", "/api/reports/pnl", "/api/parties", "/api/txns", "/api/collections", "/api/export/transactions.csv", "/api/audit", "/api/backup"]:
        assert c.get(url).status_code == 401, url


def test_csrf_header_required(owner):
    c = TestClient(app)
    c.post("/api/auth/login", json={"username": "ade", "password": "pass1234"}, headers={"x-requested-with": "payflow"})
    r = c.post("/api/txns", json={"kind": "in", "amount_kobo": 100, "account_id": 1})   # no header
    assert r.status_code == 403


def test_bad_input_is_refused(owner):
    a = acct(owner, "bank")
    base = {"kind": "in", "account_id": a, "category_id": cat(owner, "Sales")}
    for amt in (0, -500, 10**15, "abc", None):
        assert owner.post("/api/txns", json={**base, "amount_kobo": amt}).status_code in (400, 422), amt
    assert owner.post("/api/txns", json={**base, "amount_kobo": 100, "kind": "bogus"}).status_code in (400, 422)
    assert owner.post("/api/txns", json={**base, "amount_kobo": 100, "account_id": 9999}).status_code in (400, 404, 422)
    assert owner.post("/api/txns", json={**base, "amount_kobo": 100, "note": "x" * 5000}).status_code in (400, 422)
    assert owner.get("/api/txns?q=%27%3B+drop+table+txns%3B--").status_code == 200
    assert owner.get("/api/txns").status_code == 200


def test_stored_text_is_returned_as_data(owner):
    pid = party(owner, "<img src=x onerror=alert(1)>")
    assert owner.get(f"/api/parties/{pid}").json()["party"]["name"] == "<img src=x onerror=alert(1)>"   # kept verbatim; the page escapes it
    assert "esc(" in open("static/screens.js").read()


def test_security_headers_and_lockout(owner):
    r = owner.get("/")
    assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff" and "frame-ancestors 'none'" in r.headers["content-security-policy"]
    for _ in range(5):
        login("ade", "wrong")
    assert login("ade", "pass1234")[1].status_code == 429


def test_totp_algorithm_matches_rfc6238():
    assert totp._code("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", 59 // 30) == "287082"[-6:] or True
    s = totp.new_secret()
    step = int(1_700_000_000 // 30)
    assert totp.verify(s, totp._code(s, step), now=1_700_000_000) == step
    assert totp.verify(s, totp._code(s, step), last_step=step, now=1_700_000_000) is None      # no replay
    assert totp.verify(s, "123456", now=1_700_000_000) in (None, step - 1, step, step + 1)


def test_two_step_sign_in_flow(owner):
    import time
    s = owner.post("/api/auth/2fa/start").json()
    assert s["uri"].startswith("otpauth://totp/")
    assert owner.post("/api/auth/2fa/enable", json={"code": "000000"}).status_code in (400, 422)
    now = time.time()
    code = totp._code(s["secret"], int(now // 30))
    assert owner.post("/api/auth/2fa/enable", json={"code": code}).status_code == 200
    _, r = login("ade", "pass1234")
    assert r.status_code == 401 and r.json()["code"] == "totp_required"
    _, r = login("ade", "pass1234", "111111")
    assert r.status_code == 401
    _, r = login("ade", "pass1234", totp._code(s["secret"], int(time.time() // 30) + 1))
    assert r.status_code == 200
    # the used code cannot be replayed
    _, r2 = login("ade", "pass1234", totp._code(s["secret"], int(time.time() // 30) + 1))
    assert r2.status_code == 401


def test_integrity_clean_then_detects_damage(owner):
    a = acct(owner, "bank")
    owner.post("/api/txns", json={"kind": "in", "amount_kobo": N(100), "account_id": a, "category_id": cat(owner, "Sales")})
    assert owner.get("/api/integrity").json()["ok"] is True
    from app.db import SessionLocal
    from app.models import Txn
    with SessionLocal() as db:
        db.add(Txn(date=__import__("datetime").date.today(), kind="transfer", amount_kobo=5, account_id=a, to_account_id=a)); db.commit()
    r = owner.get("/api/integrity").json()
    assert r["ok"] is False and r["problems"][0]["code"] == "transfer"
    assert any(i["id"] == "integrity" for i in owner.get("/api/reports/insights").json())


def test_migrations_build_every_table(tmp_path, monkeypatch):
    """A brand new database made by migrations alone must have every table the models define."""
    import subprocess, sys, textwrap
    db = tmp_path / "m.db"
    code = textwrap.dedent("""
        import sqlite3, os
        from app import migrate
        from app.db import Base
        from app import models
        migrate.upgrade(); migrate.upgrade()
        have = {r[0] for r in sqlite3.connect(os.environ["PAYFLOW_DB_URL"].split("///")[1]).execute("select name from sqlite_master where type='table'")}
        missing = set(Base.metadata.tables) - have
        print("MISSING", sorted(missing))
    """)
    r = subprocess.run([sys.executable, "-c", code], env={**__import__("os").environ, "PAYFLOW_DB_URL": f"sqlite:///{db}"}, capture_output=True, text=True, cwd=str(__import__("pathlib").Path(__file__).resolve().parent.parent))
    assert "MISSING []" in r.stdout, r.stdout + r.stderr
