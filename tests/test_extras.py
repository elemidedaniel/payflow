from tests.conftest import N
from tests.test_books import acct, cat


def test_audit_log_owner_only(owner):
    items = owner.get("/api/audit").json()["items"]
    assert items and items[0]["who"] and "what" in items[0]
    owner.post("/api/users", json={"name": "Chi", "username": "chi", "password": "till2026", "role": "cashier"})
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        c.headers["x-requested-with"] = "payflow"
        c.post("/api/auth/login", json={"username": "chi", "password": "till2026"})
        assert c.get("/api/audit").status_code == 403


def test_vat_estimate(owner):
    a = acct(owner, "bank")
    owner.post("/api/txns", json={"kind": "in", "amount_kobo": N(107500), "account_id": a, "category_id": cat(owner, "Sales")})
    assert owner.get("/api/vat").json()["output_vat_kobo"] == 0
    assert owner.put("/api/vat/settings", json={"registered": True, "rate_pct": 7.5, "prices_include_vat": True}).status_code == 200
    v = owner.get("/api/vat").json()
    assert v["output_vat_kobo"] == N(7500) and v["registered"] and v["due_date"].endswith("-21")
    owner.put("/api/vat/settings", json={"registered": True, "rate_pct": 7.5, "prices_include_vat": False})
    assert owner.get("/api/vat").json()["output_vat_kobo"] == round(N(107500) * 0.075)
