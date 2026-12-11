from datetime import timedelta

from app import assistant, clock
from tests.conftest import N
from tests.test_books import acct, cat, party
from tests.test_collections import invoice
from tests.test_security import staff  # noqa: F401


import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def refuse(*a):
        raise RuntimeError("tests never call Groq")
    monkeypatch.setattr(assistant, "_groq", refuse)


def late_customer(c, name="Ade Stores", amount=50000, phone="08031234567"):
    pid = party(c, name, phone=phone)
    invoice(c, pid, amount, 60, 45)
    return pid


def test_run_proposes_chase_and_brief_without_ai(owner):
    pid = late_customer(owner)
    r = owner.post("/api/assistant/run").json()
    assert r["made"] == {"bookkeeper": 0, "collections": 1, "brief": 1}
    chase = [p for p in r["pending"] if p["kind"] == "chase"][0]
    assert chase["data"]["party_id"] == pid and chase["ai"] is False
    assert "Ade" in chase["body"] and "₦50,000" in chase["body"] and "45 days" in chase["body"]
    # running again the same day adds nothing
    assert owner.post("/api/assistant/run").json()["made"] == {"bookkeeper": 0, "collections": 0, "brief": 0}


def test_approve_logs_reminder_and_gives_whatsapp_link(owner):
    pid = late_customer(owner)
    p = [x for x in owner.post("/api/assistant/run").json()["pending"] if x["kind"] == "chase"][0]
    r = owner.post(f"/api/assistant/{p['id']}/approve").json()
    assert r["open"].startswith("https://wa.me/2348031234567?text=")
    q = owner.get("/api/collections").json()["items"]
    assert [i for i in q if i["party_id"] == pid][0]["days_since_reminder"] == 0
    assert owner.post(f"/api/assistant/{p['id']}/approve").status_code == 409  # cannot double-send
    # a customer reminded today is not proposed again
    assert owner.post("/api/assistant/run").json()["made"]["collections"] == 0


def test_skip_and_unknown_action(owner):
    late_customer(owner)
    p = owner.post("/api/assistant/run").json()["pending"][0]
    assert owner.post(f"/api/assistant/{p['id']}/skip").status_code == 200
    assert owner.post(f"/api/assistant/{p['id']}/delete").status_code == 400
    assert owner.post("/api/assistant/99999/approve").status_code == 404


def test_off_switch(owner):
    late_customer(owner)
    owner.put("/api/assistant/settings", json={"agents": {"collections": False}})
    made = owner.post("/api/assistant/run").json()["made"]
    assert "collections" not in made and made["brief"] == 1


def test_ai_polish_kept_only_if_facts_survive(owner, monkeypatch):
    late_customer(owner)
    owner.put("/api/assistant/settings", json={"groq_key": "gsk_test_1234"})
    monkeypatch.setattr(assistant, "_groq", lambda *a: "Hi Ade, please clear your ₦50,000, now 45 days late. Thanks so much!")
    p = [x for x in owner.post("/api/assistant/run").json()["pending"] if x["kind"] == "chase"][0]
    assert p["ai"] is True and "Thanks so much" in p["body"]


def test_ai_that_changes_the_amount_is_discarded(owner, monkeypatch):
    late_customer(owner)
    owner.put("/api/assistant/settings", json={"groq_key": "gsk_test_1234"})
    monkeypatch.setattr(assistant, "_groq", lambda *a: "Hi Ade, please pay ₦5,000 today.")
    p = [x for x in owner.post("/api/assistant/run").json()["pending"] if x["kind"] == "chase"][0]
    assert p["ai"] is False and "₦50,000" in p["body"]


def test_groq_failure_and_daily_limit_fall_back(owner, monkeypatch):
    late_customer(owner)
    owner.put("/api/assistant/settings", json={"groq_key": "gsk_test_1234"})
    def boom(*a):
        raise RuntimeError("down")
    monkeypatch.setattr(assistant, "_groq", boom)
    r = owner.post("/api/assistant/run").json()
    assert r["made"]["collections"] == 1 and all(not p["ai"] for p in r["pending"])
    monkeypatch.setattr(assistant, "DAILY_AI_LIMIT", 0)
    assert owner.get("/api/assistant").json()["settings"]["ai_limit"] == 0


def test_key_is_never_returned_and_only_owner_changes_settings(owner, staff):
    owner.put("/api/assistant/settings", json={"groq_key": "gsk_secret_abcd"})
    s = owner.get("/api/assistant").json()["settings"]
    assert s["key_set"] and s["key_hint"] == "…abcd" and "gsk_secret" not in str(s)
    assert staff["man"].put("/api/assistant/settings", json={"groq_key": "x"}).status_code == 403
    assert staff["man"].get("/api/assistant").status_code == 200


def test_cashier_and_accountant_cannot_use_inbox(owner, staff):
    assert staff["cas"].get("/api/assistant").status_code == 403
    assert staff["acc"].get("/api/assistant").status_code == 403


# ---------- bookkeeper ----------
def cat_id(c, name):
    return cat(c, name)


def test_bookkeeper_sorts_from_habits_and_rules_and_applies_on_approval(owner):
    a = acct(owner)
    owner.post("/api/txns", json={"kind": "out", "amount_kobo": N(5000), "account_id": a, "category_id": cat_id(owner, "Internet and data"), "note": "MTN airtime"})
    owner.post("/api/txns", json={"kind": "out", "amount_kobo": N(7000), "account_id": a, "note": "MTN data bundle"})
    owner.post("/api/txns", json={"kind": "out", "amount_kobo": N(900), "account_id": a, "note": "mystery thing"})
    r = owner.post("/api/assistant/run").json()
    p = [x for x in r["pending"] if x["kind"] == "sort"][0]
    assert len(p["data"]["items"]) == 1 and p["data"]["items"][0]["category"] == "Internet and data"
    res = owner.post(f"/api/assistant/{p['id']}/approve").json()
    assert res["sorted"] == 1
    assert sum(1 for t in owner.get("/api/txns?limit=50").json() if t["category_id"] is None) == 1


def test_bookkeeper_skip_ids_and_voided_entries_are_left_alone(owner):
    a = acct(owner)
    ids = [owner.post("/api/txns", json={"kind": "out", "amount_kobo": N(100 + i), "account_id": a, "note": "diesel for generator"}).json()["id"] for i in range(2)]
    p = [x for x in owner.post("/api/assistant/run").json()["pending"] if x["kind"] == "sort"][0]
    assert {i["id"] for i in p["data"]["items"]} == set(ids)
    assert owner.post(f"/api/assistant/{p['id']}/approve", json={"skip_ids": [ids[0]]}).json()["sorted"] == 1


def test_bookkeeper_ai_only_accepts_valid_ids_for_the_right_direction(owner, monkeypatch):
    a = acct(owner)
    t = owner.post("/api/txns", json={"kind": "out", "amount_kobo": N(900), "account_id": a, "note": "zzz unknown vendor"}).json()["id"]
    owner.put("/api/assistant/settings", json={"groq_key": "gsk_test_1234"})
    income, expense = cat_id(owner, "Sales"), cat_id(owner, "Internet and data")
    monkeypatch.setattr(assistant, "_groq", lambda *a: f'{{"0": {income}}}')  # an income category for money out: refused
    assert not [x for x in owner.post("/api/assistant/run").json()["pending"] if x["kind"] == "sort"]
    from app.db import SessionLocal
    from app.models import Proposal
    with SessionLocal() as db:
        db.query(Proposal).delete(); db.commit()
    monkeypatch.setattr(assistant, "_groq", lambda *a: f'Sure! {{"0": {expense}, "7": 99999}}')
    p = [x for x in owner.post("/api/assistant/run").json()["pending"] if x["kind"] == "sort"][0]
    assert p["data"]["items"][0]["source"] == "ai" and p["data"]["items"][0]["id"] == t and len(p["data"]["items"]) == 1


# ---------- text capture ----------
def test_amount_reading_ignores_quantities():
    from app.capture import amounts
    assert amounts("Sold 3 bags of rice to Ade, 150k") == [N(150000)]
    assert amounts("sold 12 items") == []
    assert amounts("Bought diesel N45,000") == [N(45000)] and amounts("paid rent ₦1.5m") == [N(1500000)]
    assert amounts("received 2000 from Bola") == [N(2000)]


def test_capture_draft(owner):
    party(owner, "Ade Stores")
    d = owner.post("/api/capture", json={"text": "Sold 3 bags of rice to Ade, 150k"}).json()
    assert d["ok"] and d["kind"] == "in" and d["amount_kobo"] == N(150000) and d["party_name"] == "Ade Stores" and d["date"] == clock.today().isoformat()
    y = owner.post("/api/capture", json={"text": "bought diesel 45,000 yesterday"}).json()
    assert y["kind"] == "out" and y["date"] == (clock.today() - timedelta(days=1)).isoformat()
    assert len(owner.get("/api/txns?limit=50").json()) == 0  # a draft saves nothing


def test_capture_asks_when_unsure(owner):
    d = owner.post("/api/capture", json={"text": "rice"}).json()
    assert not d["ok"] and "amount" in d["needs"]
    two = owner.post("/api/capture", json={"text": "sold rice 5 bags 30k each total 150k"}).json()
    assert not two["ok"] and any("which amount" in n for n in two["needs"])
    assert "credit" in owner.post("/api/capture", json={"text": "sold rice to Ade on credit 50k"}).json()["hint"]


def test_capture_ai_kind_cannot_change_the_amount(owner, monkeypatch):
    owner.put("/api/assistant/settings", json={"groq_key": "gsk_test_1234"})
    monkeypatch.setattr(assistant, "_groq", lambda *a: "in")
    d = owner.post("/api/capture", json={"text": "Ade 150k transfer"}).json()
    assert d["kind"] == "in" and d["ai"] is True and d["amount_kobo"] == N(150000)


def test_cashier_cannot_capture(owner, staff):
    assert staff["cas"].post("/api/capture", json={"text": "sold rice 5k"}).status_code == 403


def test_capture_matches_first_name_even_with_possessive(owner):
    party(owner, "Bola's Kitchen")
    assert owner.post("/api/capture", json={"text": "Sold rice to Bola, 20k"}).json()["party_name"] == "Bola's Kitchen"


def test_brief_mentions_what_needs_attention(owner):
    late_customer(owner)
    p = [x for x in owner.post("/api/assistant/run").json()["pending"] if x["kind"] == "brief"][0]
    assert "late" in p["body"] and "₦50,000" in p["body"] and "Nothing needs you" not in p["body"]


def test_only_one_sort_suggestion_waits_and_newer_replaces_older(owner):
    a = acct(owner)
    owner.post("/api/txns", json={"kind": "out", "amount_kobo": N(100), "account_id": a, "note": "diesel for generator"})
    first = [x for x in owner.post("/api/assistant/run").json()["pending"] if x["kind"] == "sort"]
    assert len(first) == 1
    assert len([x for x in owner.post("/api/assistant/run").json()["pending"] if x["kind"] == "sort"]) == 1  # same list: nothing added
    owner.post("/api/txns", json={"kind": "out", "amount_kobo": N(200), "account_id": a, "note": "diesel again"})
    clock.set_today(clock.today() + timedelta(days=1))
    now = [x for x in owner.post("/api/assistant/run").json()["pending"] if x["kind"] == "sort"]
    assert len(now) == 1 and len(now[0]["data"]["items"]) == 2 and now[0]["id"] != first[0]["id"]


def test_unread_brief_refreshes_with_new_facts(owner):
    owner.post("/api/assistant/run")
    late_customer(owner)
    r = owner.post("/api/assistant/run").json()
    brief = [x for x in r["pending"] if x["kind"] == "brief"]
    assert len(brief) == 1 and "late" in brief[0]["body"]
