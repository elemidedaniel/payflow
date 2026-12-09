from tests.conftest import N
from tests.test_books import acct, cat


def test_idempotent_txn_is_recorded_once(owner):
    a = acct(owner, "bank")
    body = {"kind": "in", "amount_kobo": N(5000), "account_id": a, "category_id": cat(owner, "Sales")}
    h = {"Idempotency-Key": "abc-123"}
    r1 = owner.post("/api/txns", json=body, headers=h).json()
    r2 = owner.post("/api/txns", json=body, headers=h).json()
    assert r1["id"] == r2["id"] and r2.get("repeat") is True
    assert len(owner.get("/api/txns").json()["items"] if isinstance(owner.get("/api/txns").json(), dict) else owner.get("/api/txns").json()) == 1


def test_different_keys_are_different_entries(owner):
    a = acct(owner, "bank")
    body = {"kind": "in", "amount_kobo": N(100), "account_id": a, "category_id": cat(owner, "Sales")}
    i1 = owner.post("/api/txns", json=body, headers={"Idempotency-Key": "k1"}).json()["id"]
    i2 = owner.post("/api/txns", json=body, headers={"Idempotency-Key": "k2"}).json()["id"]
    assert i1 != i2
