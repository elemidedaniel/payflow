from tests.conftest import N
from tests.test_books import acct


def product(c, name="Rice 50kg", cost=40000, price=50000, qty=10, low=3):
    r = c.post("/api/products", json={"name": name, "unit": "bag", "cost_kobo": N(cost), "price_kobo": N(price), "reorder_level": low, "opening_qty": qty})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def row(c, pid):
    return next(i for i in c.get("/api/products").json()["items"] if i["id"] == pid)


def test_sell_reduces_stock_and_records_the_sale(owner):
    a = acct(owner, "bank")
    p = product(owner)
    r = owner.post(f"/api/products/{p}/sell", json={"qty": 4, "account_id": a})
    assert r.status_code == 200 and r.json()["total_kobo"] == N(200000) and r.json()["left"] == 6
    assert row(owner, p)["qty"] == 6 and row(owner, p)["status"] == "ok"
    assert owner.get("/api/reports/pnl").json()["income_kobo"] == N(200000)
    assert row(owner, p)["profit_30d_kobo"] == N(40000)                      # 4 × (50,000 − 40,000)
    assert owner.post(f"/api/products/{p}/sell", json={"qty": 7, "account_id": a}).status_code == 409   # only 6 left


def test_undoing_a_sale_puts_stock_back(owner):
    a = acct(owner, "bank")
    p = product(owner)
    tid = owner.post(f"/api/products/{p}/sell", json={"qty": 3, "account_id": a}).json()["txn_id"]
    assert row(owner, p)["qty"] == 7
    assert owner.delete(f"/api/txns/{tid}").status_code == 200
    assert row(owner, p)["qty"] == 10 and row(owner, p)["profit_30d_kobo"] == 0


def test_restock_pay_adjust_and_low_alert(owner):
    a = acct(owner, "bank")
    p = product(owner, qty=2, low=3)
    assert row(owner, p)["status"] == "low"
    assert any(i["id"] == "low-stock" for i in owner.get("/api/reports/insights").json())
    r = owner.post(f"/api/products/{p}/restock", json={"qty": 10, "unit_cost_kobo": N(42000), "account_id": a})
    assert r.status_code == 200 and r.json()["paid"] is True
    assert row(owner, p)["qty"] == 12 and row(owner, p)["cost_kobo"] == N(42000)
    assert owner.get("/api/reports/pnl").json()["cost_kobo"] == N(420000)
    assert owner.post(f"/api/products/{p}/adjust", json={"delta": -20, "note": "damaged"}).status_code == 400
    assert owner.post(f"/api/products/{p}/adjust", json={"delta": -2, "note": "damaged"}).json()["left"] == 10


def test_validation_and_cashier_limits(owner):
    a = acct(owner, "bank")
    p = product(owner)
    assert owner.post("/api/products", json={"name": "Rice 50kg"}).status_code == 400            # duplicate
    for q in (0, -1, 10**9):
        assert owner.post(f"/api/products/{p}/sell", json={"qty": q, "account_id": a}).status_code == 400
    owner.post("/api/users", json={"name": "Chi", "username": "chi", "password": "till2026", "role": "cashier"})
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        c.headers["x-requested-with"] = "payflow"
        c.post("/api/auth/login", json={"username": "chi", "password": "till2026"})
        item = c.get("/api/products").json()["items"][0]
        assert "cost_kobo" not in item and "profit_30d_kobo" not in item                      # no costs or profit at the till
        assert c.post(f"/api/products/{p}/sell", json={"qty": 1, "account_id": a, "price_kobo": 1}).status_code == 403
        assert c.post(f"/api/products/{p}/sell", json={"qty": 1, "account_id": a}).status_code == 200
        assert c.post("/api/products", json={"name": "X"}).status_code == 403
        assert c.post(f"/api/products/{p}/restock", json={"qty": 1}).status_code == 403
