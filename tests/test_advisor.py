from datetime import timedelta

from app import clock
from tests.conftest import N
from tests.test_books import acct, cat, party
from tests.test_collections import invoice


def ask(c, q):
    r = c.post("/api/ask", json={"question": q})
    assert r.status_code == 200, r.text
    return r.json()


def test_debtors_answer_uses_real_numbers(owner):
    a, b = party(owner, "Small Late"), party(owner, "Big Debtor")
    invoice(owner, a, 1000, 10, 3)
    invoice(owner, b, 50000, 30, 12)
    d = ask(owner, "Who owes me the most?")
    assert d["intent"] == "debtors" and "Big Debtor" in d["answer"] and "₦50,000" in d["answer"] and "{" not in d["answer"]
    assert d["facts"][-1]["kobo"] == N(51000) and d["used"]


def test_afford_verdicts(owner):
    a = acct(owner, "bank")
    owner.post("/api/txns", json={"kind": "in", "amount_kobo": N(500000), "account_id": a, "category_id": cat(owner, "Sales")})
    cash = ask(owner, "How much cash do I have?")
    assert cash["intent"] == "cash" and any(f["kobo"] >= N(500000) for f in cash["facts"])
    assert ask(owner, "Can I afford a ₦100,000 stock order?")["verdict"] == "yes"
    assert ask(owner, "can i afford 900k")["verdict"] == "no"
    assert ask(owner, "Can I afford it?")["title"] == "How much?"


def test_compare_months_and_profit(owner):
    a = acct(owner, "bank")
    t = clock.today().replace(day=1)
    prev = t - timedelta(days=1)
    owner.post("/api/txns", json={"kind": "in", "amount_kobo": N(100000), "account_id": a, "date": prev.isoformat(), "category_id": cat(owner, "Sales")})
    owner.post("/api/txns", json={"kind": "in", "amount_kobo": N(40000), "account_id": a, "date": clock.today().isoformat(), "category_id": cat(owner, "Sales")})
    d = ask(owner, "Why was this month weaker than last month?")
    assert d["intent"] == "compare" and "weaker" in d["answer"] and "{" not in d["answer"]
    p = ask(owner, "What was my profit last month?")
    assert p["intent"] == "profit" and "₦100,000" in p["answer"]


def test_unknown_question_and_suggestions(owner):
    d = ask(owner, "tell me a joke")
    assert d["intent"] == "help" and d["followups"]
    assert owner.get("/api/ask/suggestions").json()["items"]


def test_ask_needs_login(client):
    assert client.post("/api/ask", json={"question": "cash"}).status_code in (401, 403)
