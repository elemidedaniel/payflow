"""Subscriptions on a hosted site. Paystack is never called for real: its answers are faked."""
import hashlib
import hmac
import json
from datetime import timedelta

import pytest

from app import billing, clock
from app.errors import BusinessError
from tests.conftest import N
from tests.test_tenancy import BASE, hosted, signup  # noqa: F401

KEY = "sk_test_unit"


@pytest.fixture(autouse=True)
def paystack_env(monkeypatch):
    monkeypatch.setenv("PAYSTACK_SECRET_KEY", KEY)
    monkeypatch.setenv("PAYFLOW_PRICE_KOBO", "500000")
    monkeypatch.delenv("PAYSTACK_WEBHOOK_SECRET", raising=False)


def biz(hosted, slug="acme"):
    signup(hosted(BASE), slug)
    c = hosted(f"{slug}.{BASE}")
    assert c.post("/api/auth/login", json={"username": "ada", "password": "Ada-pass-2026-x"}).status_code == 200
    return c


def fake(monkeypatch, *, status="success", amount=500000, currency="NGN", slug="acme", calls=None):
    def f(method, path, body=None):
        if calls is not None:
            calls.append((method, path, body))
        if path.startswith("/transaction/initialize"):
            return {"data": {"authorization_url": "https://checkout.paystack.com/abc", "reference": body["reference"]}}
        return {"data": {"status": status, "amount": amount, "currency": currency, "metadata": {"slug": slug}, "customer": {"email": "a@b.co"}}}
    monkeypatch.setattr(billing, "_paystack", f)


def ref(slug="acme", tail="0123456789ab"):
    return f"pf-{slug}-{tail}"


def sale(c):
    from tests.test_books import acct
    return c.post("/api/txns", json={"kind": "in", "amount_kobo": N(100), "account_id": acct(c), "note": "x"})


def test_new_business_has_a_free_trial_and_can_write(hosted):
    c = biz(hosted)
    s = c.get("/api/billing").json()
    assert s["status"] == "trial" and s["days_left"] == 14 and s["can_pay"] is True
    assert sale(c).status_code == 200


def test_grace_then_locked_read_only_but_still_reachable(hosted):
    c = biz(hosted)
    clock.set_today(clock.today() + timedelta(days=16))
    assert c.get("/api/billing").json()["status"] == "grace" and sale(c).status_code == 200
    clock.set_today(clock.today() + timedelta(days=7))
    assert c.get("/api/billing").json()["status"] == "locked"
    r = sale(c)
    assert r.status_code == 402 and "subscription" in r.json()["detail"]
    assert c.get("/api/txns").status_code == 200 and c.get("/api/backup").status_code == 200  # books can still be seen and saved
    assert c.get("/api/billing").status_code == 200


def test_paying_unlocks_and_extends_from_the_end_not_from_today(hosted, monkeypatch):
    c = biz(hosted)
    fake(monkeypatch)
    ends = c.get("/api/billing").json()["ends"]
    r = c.post("/api/billing/confirm", json={"reference": ref()}).json()
    assert r["applied"] is True and r["status"] == "active"
    assert r["paid_until"] > ends  # the trial days left are not thrown away
    again = c.post("/api/billing/confirm", json={"reference": ref()}).json()
    assert again["applied"] is False and again["paid_until"] == r["paid_until"]  # same payment never counts twice
    clock.set_today(clock.today() + timedelta(days=60))
    assert sale(c).status_code == 402
    fake(monkeypatch)
    assert c.post("/api/billing/confirm", json={"reference": ref(tail="ffffffffffff")}).json()["status"] == "active"
    assert sale(c).status_code == 200


def test_yearly_plan_is_ten_months_price_for_twelve(hosted, monkeypatch):
    c = biz(hosted)
    fake(monkeypatch, amount=5_000_000)
    r = c.post("/api/billing/confirm", json={"reference": ref()}).json()
    assert r["applied"] and r["paid_until"] >= (clock.today() + timedelta(days=360)).isoformat()


@pytest.mark.parametrize("kw,code", [({"status": "failed"}, 402), ({"amount": 100}, 400), ({"currency": "USD"}, 400), ({"slug": "other"}, 400)])
def test_payments_that_do_not_check_out_are_refused(hosted, monkeypatch, kw, code):
    c = biz(hosted)
    fake(monkeypatch, **kw)
    before = c.get("/api/billing").json()["ends"]
    assert c.post("/api/billing/confirm", json={"reference": ref()}).status_code == code
    assert c.get("/api/billing").json()["ends"] == before


def test_cannot_claim_another_businesses_payment_or_a_made_up_reference(hosted, monkeypatch):
    c = biz(hosted)
    fake(monkeypatch)
    assert c.post("/api/billing/confirm", json={"reference": ref(slug="beta")}).status_code == 400
    assert c.post("/api/billing/confirm", json={"reference": "anything"}).status_code == 400


def test_checkout_amount_is_set_by_the_server(hosted, monkeypatch):
    c = biz(hosted)
    calls = []
    fake(monkeypatch, calls=calls)
    r = c.post("/api/billing/checkout", json={"plan": "monthly", "email": "ada@shop.com", "amount_kobo": 1})
    assert r.status_code == 200 and r.json()["url"].startswith("https://checkout.paystack.com")
    m, path, body = calls[0]
    assert path == "/transaction/initialize" and body["amount"] == 500000 and body["metadata"]["slug"] == "acme"
    assert body["reference"].startswith("pf-acme-") and body["callback_url"] == f"https://acme.{BASE}/"
    assert c.post("/api/billing/checkout", json={"plan": "monthly", "email": "nope"}).status_code == 400
    assert c.post("/api/billing/checkout", json={"plan": "free", "email": "a@b.co"}).status_code == 400


def test_checkout_works_even_when_locked_and_is_owner_only(hosted, monkeypatch):
    c = biz(hosted)
    fake(monkeypatch)
    clock.set_today(clock.today() + timedelta(days=30))
    assert c.post("/api/billing/checkout", json={"plan": "monthly", "email": "a@b.co"}).status_code == 200
    c.post("/api/users", json={"name": "Man", "username": "man", "password": "Pass-man-2026", "role": "manager"})
    # (adding staff is a write, so it is paused too; unlock first to create one)
    fake(monkeypatch)
    c.post("/api/billing/confirm", json={"reference": ref()})
    assert c.post("/api/users", json={"name": "Man", "username": "man", "password": "Pass-man-2026", "role": "manager"}).status_code == 200
    m = hosted(f"acme.{BASE}")
    m.post("/api/auth/login", json={"username": "man", "password": "Pass-man-2026"})
    assert m.post("/api/billing/checkout", json={"plan": "monthly", "email": "a@b.co"}).status_code == 403
    assert set(m.get("/api/billing").json()) <= {"enabled", "status", "days_left"}


def test_no_paystack_key_gives_a_clear_message(hosted, monkeypatch):
    c = biz(hosted)
    monkeypatch.delenv("PAYSTACK_SECRET_KEY")
    r = c.post("/api/billing/checkout", json={"plan": "monthly", "email": "a@b.co"})
    assert r.status_code == 503 and "not set up" in r.json()["detail"]


# ---------- webhook ----------
def hook(root, payload, key=KEY, sig=True):
    raw = json.dumps(payload).encode()
    h = {"content-type": "application/json"}
    if sig:
        h["x-paystack-signature"] = hmac.new(key.encode(), raw, hashlib.sha512).hexdigest()
    return root.post("/api/billing/webhook", content=raw, headers=h)


def test_webhook_needs_a_real_signature(hosted, monkeypatch):
    c = biz(hosted)
    root = hosted(BASE)
    fake(monkeypatch)
    body = {"event": "charge.success", "data": {"reference": ref()}}
    assert hook(root, body, sig=False).status_code == 401
    assert hook(root, body, key="sk_test_wrong").status_code == 401
    assert c.get("/api/billing").json()["status"] == "trial"
    assert hook(root, body).status_code == 200
    assert c.get("/api/billing").json()["status"] == "active"


def test_webhook_resent_does_not_extend_twice_and_ignores_strangers(hosted, monkeypatch):
    c = biz(hosted)
    root = hosted(BASE)
    fake(monkeypatch)
    body = {"event": "charge.success", "data": {"reference": ref()}}
    hook(root, body)
    first = c.get("/api/billing").json()["paid_until"]
    hook(root, body); hook(root, body)
    assert c.get("/api/billing").json()["paid_until"] == first
    assert hook(root, {"event": "charge.success", "data": {"reference": ref(slug="ghost")}}).status_code == 200
    assert hook(root, {"event": "transfer.success", "data": {"reference": ref()}}).status_code == 200
    assert hook(root, {"event": "charge.success", "data": {"reference": "junk"}}).status_code == 200


def test_webhook_asks_paystack_again_and_retries_when_paystack_is_down(hosted, monkeypatch):
    c = biz(hosted)
    root = hosted(BASE)
    fake(monkeypatch, status="abandoned")
    assert hook(root, {"event": "charge.success", "data": {"reference": ref()}}).status_code == 200
    assert c.get("/api/billing").json()["status"] == "trial"  # a signed message alone was not enough
    def down(*a, **k):
        raise BusinessError("down", "paystack", 502)
    monkeypatch.setattr(billing, "_paystack", down)
    assert hook(root, {"event": "charge.success", "data": {"reference": ref()}}).status_code == 502


def test_webhook_only_on_the_main_address(hosted, monkeypatch):
    biz(hosted)
    assert hook(hosted(f"acme.{BASE}"), {"event": "charge.success", "data": {"reference": ref()}}).status_code == 404


def test_newer_timestamped_signature_is_accepted(monkeypatch):
    import time
    monkeypatch.setenv("PAYSTACK_WEBHOOK_SECRET", "whsec_test")
    raw, t = b'{"a":1}', str(int(time.time()))
    sig = hmac.new(b"whsec_test", t.encode() + b"." + raw, hashlib.sha512).hexdigest()
    assert billing.verify_signature(raw, {"paystack-signature": f"t={t},v1=whk_1:{sig}"})
    assert not billing.verify_signature(raw, {"paystack-signature": f"t={t},v1=whk_1:{'0' * 128}"})
    old = str(int(time.time()) - 1000)
    stale = hmac.new(b"whsec_test", old.encode() + b"." + raw, hashlib.sha512).hexdigest()
    assert not billing.verify_signature(raw, {"paystack-signature": f"t={old},v1=whk_1:{stale}"})


# ---------- operator tools and single-business mode ----------
def test_support_can_grant_days_and_list(hosted, capsys):
    from app import cli
    c = biz(hosted)
    clock.set_today(clock.today() + timedelta(days=40))
    assert sale(c).status_code == 402
    assert cli.main(["billing-grant", "acme", "30"]) == 0
    assert sale(c).status_code == 200
    assert cli.main(["billing"]) == 0 and "acme" in capsys.readouterr().out
    assert cli.main(["billing-grant", "ghost", "30"]) == 1


def test_billing_is_off_without_hosting(owner):
    assert owner.get("/api/billing").json() == {"enabled": False, "status": "active"}
    clock.set_today(clock.today() + timedelta(days=900))
    assert owner.post("/api/parties", json={"name": "Still works", "kind": "customer"}).status_code == 200


def test_lapsed_subscription_pauses_owner_only_writes_too(hosted):
    """Payroll and advances record cash-outs, so a locked business must not be able to make them."""
    c = biz(hosted)
    assert c.post("/api/staff", json={"name": "Tunde", "salary_kobo": 6_000_000}).status_code == 200
    clock.set_today(clock.today() + timedelta(days=23))
    assert c.get("/api/billing").json()["status"] == "locked"
    for path, body in [("/api/staff", {"name": "Late", "salary_kobo": 1}), ("/api/branches", {"name": "New shop"}),
                       ("/api/payroll/run", {"month": clock.today().strftime("%Y-%m"), "account_id": 1, "lines": []})]:
        assert c.post(path, json=body).status_code == 402, path
    assert c.get("/api/staff").status_code == 200 and c.get("/api/branches").status_code == 200   # looking is still fine
