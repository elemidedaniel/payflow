"""A believable practice business: four months of a Lagos provisions store, so every screen has something to show."""
from __future__ import annotations

import random
from datetime import timedelta

from sqlalchemy import select

from . import clock, ledger, security
from .db import Base, SessionLocal, engine
from .models import Account, Category, Party, Product, Recurring, Setting, StockMove, User

LOGINS = [("owner", "Pay-Flow-Boss-26", "Ade Bakare", "owner"), ("manager", "Shelf-Stock-Mgr-26", "Funmi Okoro", "manager"),
          ("cashier", "till2026", "Chidi Eze", "cashier"), ("accountant", "Audit-Books-26", "Ibrahim Sule", "accountant")]
DAYS = 160


def n(x: float) -> int:
    return int(round(x * 100))


def r50(x: float) -> int:
    """Round to a believable amount: the nearest ₦50."""
    return n(max(50, round(x / 50) * 50))


def build(db) -> None:
    rnd = random.Random(2026)
    today = clock.today()
    users = {}
    for uname, pw, name, role in LOGINS:
        u = User(name=name, username=uname, pw_hash=security.hash_pw(pw), role=role)
        db.add(u)
        users[role] = u
    db.add(Setting(key="business", value="Bakare Fresh Provisions"))
    db.add(Setting(key="business_type", value="provision"))
    ledger.seed_categories(db, "provision")
    cash = Account(name="Cash in hand", kind="cash", opening_kobo=n(150_000))
    bank = Account(name="Bank account", kind="bank", opening_kobo=n(700_000))
    wallet = Account(name="Opay wallet", kind="wallet", opening_kobo=n(40_000))
    pos = Account(name="POS settlement", kind="pos", opening_kobo=0)
    db.add_all([cash, bank, wallet, pos])
    db.flush()
    cat = lambda name: ledger.category_by_name(db, name).id
    owner = users["owner"]

    cust_specs = [("Hotel Royale", 800_000, "0803 555 0101"), ("Bola's Kitchen", 400_000, "0802 555 0102"), ("Mama Joy Canteen", 300_000, "0805 555 0103"),
                  ("Kemi Bakery", 250_000, "0806 555 0104"), ("Sunrise Primary School", 500_000, "0807 555 0105"), ("Pastor Emeka", 150_000, "0809 555 0106")]
    sup_specs = [("Mile 12 Foodstuff Traders", "0810 555 0201"), ("Lekki Beverages Ltd", "0811 555 0202"), ("Sunshine Packaging", "0812 555 0203"), ("PowerGen Diesel", "0813 555 0204")]
    customers = {}
    for name, limit, ph in cust_specs:
        p = Party(name=name, kind="customer", credit_limit_kobo=n(limit), phone=ph)
        db.add(p)
        customers[name] = p
    suppliers = {}
    for name, ph in sup_specs:
        p = Party(name=name, kind="supplier", phone=ph)
        db.add(p)
        suppliers[name] = p
    db.flush()

    paydelay = {"Hotel Royale": (10, 18), "Bola's Kitchen": (22, 40), "Mama Joy Canteen": (6, 14), "Kemi Bakery": (8, 16), "Sunrise Primary School": (12, 25), "Pastor Emeka": (3, 9)}
    pending_pay = []   # (pay_date, party, amount)
    pending_bills = []

    def spot(day, **kw):
        return ledger.add_txn(db, owner, date_=day, **kw)

    for off in range(DAYS, -1, -1):
        d = today - timedelta(days=off)
        clock.set_today(d)
        dow = d.weekday()
        boost = 1.35 if dow == 5 else 0.8 if dow == 6 else 1.0
        growth = 1 + (DAYS - off) / DAYS * 0.25
        # cash sales across the day
        for _ in range(int(rnd.randint(5, 10) * boost)):
            amt = r50(rnd.choice([900, 1500, 2200, 3500, 4800, 6200, 9500, 14000]) * rnd.uniform(0.85, 1.2) * growth)
            acc = rnd.choices([cash, pos, bank, wallet], [52, 28, 14, 6])[0]
            ledger.add_txn(db, users["cashier"] if acc is cash else owner, kind="in", amount_kobo=amt, account_id=acc.id, date_=d, category_id=cat("Sales"), note=rnd.choice(["", "", "Counter sales", "Drinks and snacks", "Rice and oil", "Provisions"]))
        # credit sales
        if rnd.random() < 0.38:
            name = rnd.choice(list(customers))
            p = customers[name]
            amt = r50(rnd.uniform(35_000, 170_000) * growth)
            try:
                inv = ledger.create_invoice(db, owner, kind="receivable", party_id=p.id, total_kobo=amt, issue=d, due=d + timedelta(days=14), category_id=cat("Sales"), note=rnd.choice(["Weekly supply", "Party order", "Drinks and rice", "Provisions"]))
                lo, hi = paydelay[name]
                if name == "Bola's Kitchen" and off < 45:
                    continue                                    # stops paying: gets overdue
                pending_pay.append((d + timedelta(days=rnd.randint(lo, hi)), p, inv.id, amt))
            except Exception:
                pass
        # customers paying
        for item in [x for x in pending_pay if x[0] <= d]:
            pending_pay.remove(item)
            _, p, iid, amt = item
            acc = rnd.choice([bank, bank, bank, wallet])
            try:
                ledger.settle(db, owner, party_id=p.id, amount_kobo=amt, account_id=acc.id, date_=d, invoice_id=iid)
            except Exception:
                pass
        # stock bills
        if dow == 0 or (dow == 3 and rnd.random() < 0.5):
            name = rnd.choices(list(suppliers)[:3], [5, 3, 2])[0]
            amt = r50(rnd.uniform(140_000, 330_000) * growth)
            inv = ledger.create_invoice(db, owner, kind="payable", party_id=suppliers[name].id, total_kobo=amt, issue=d, due=d + timedelta(days=14), category_id=cat("Stock and goods"), note="Weekly stock")
            if not (name == "Lekki Beverages Ltd" and off < 30):
                pending_bills.append((d + timedelta(days=rnd.randint(10, 17)), suppliers[name], inv.id, amt))
        for item in [x for x in pending_bills if x[0] <= d]:
            pending_bills.remove(item)
            _, p, iid, amt = item
            bal = ledger.account_balances(db)
            src = bank if bal[bank.id] >= amt else cash
            ledger.settle(db, owner, party_id=p.id, amount_kobo=amt, account_id=src.id, date_=d, invoice_id=iid)
        # running costs
        if rnd.random() < 0.7:
            spot(d, kind="out", amount_kobo=n(rnd.randint(8, 30) * 100), account_id=cash.id, category_id=cat("Transport"), note=rnd.choice(["Bus fare to market", "Delivery bike", "Keke"]))
        if dow == 2:
            diesel = 16_000 * (1.6 if 20 < off < 40 else 1)
            spot(d, kind="out", amount_kobo=n(diesel), account_id=cash.id, category_id=cat("Fuel and diesel"), note="Generator diesel")
        if dow == 4:
            spot(d, kind="out", amount_kobo=n(rnd.randint(8, 25) * 100), account_id=bank.id, category_id=cat("Bank charges"), note="Transfer and POS charges")
            bals = ledger.account_balances(db)
            for src in (wallet, pos):
                if bals[src.id] > n(5_000):
                    ledger.add_txn(db, owner, kind='transfer', amount_kobo=bals[src.id], account_id=src.id, to_account_id=bank.id, date_=d, note='Settlement to bank')
            dep = n(rnd.randint(150, 260) * 1000)
            if ledger.account_balances(db)[cash.id] > dep + n(100_000):
                ledger.add_txn(db, owner, kind="transfer", amount_kobo=dep, account_id=cash.id, to_account_id=bank.id, date_=d, note="Bank deposit")
        if d.day == 1:
            spot(d, kind="out", amount_kobo=n(150_000), account_id=bank.id, category_id=cat("Rent"), note="Shop rent")
            spot(d, kind="out", amount_kobo=n(9_000), account_id=bank.id, category_id=cat("Internet and data"), note="Internet")
        if d.day == 5:
            spot(d, kind="out", amount_kobo=n(130_000), account_id=bank.id, category_id=cat("Salaries and wages"), note="Staff pay")
        if d.day == 20 and off > 15:
            spot(d, kind="out", amount_kobo=n(100_000), account_id=bank.id, category_id=cat("Owner took money"), note="Personal use")
        if d.day == 12:
            spot(d, kind="out", amount_kobo=n(rnd.randint(20, 45) * 1000), account_id=bank.id, category_id=cat("Electricity"), note="Prepaid meter")
        if rnd.random() < 0.05:
            spot(d, kind="out", amount_kobo=n(rnd.randint(5, 25) * 1000), account_id=cash.id, category_id=cat("Marketing"), note="Flyers and radio mention")
        if rnd.random() < 0.025:
            spot(d, kind="out", amount_kobo=n(rnd.randint(10, 60) * 1000), account_id=cash.id, category_id=cat("Repairs"), note="Freezer repair")
    clock.set_today(None)
    t = clock.today()
    # a few things that make the advisor and warnings interesting
    ledger.add_txn(db, owner, kind="out", amount_kobo=n(12_500), account_id=cash.id, date_=t - timedelta(days=1), note="POS terminal charge")      # not sorted
    ledger.add_txn(db, owner, kind="out", amount_kobo=n(7_800), account_id=cash.id, date_=t, note="Cleaning materials")
    ledger.add_txn(db, owner, kind="out", amount_kobo=n(45_000), account_id=bank.id, date_=t - timedelta(days=2), category_id=cat("Supplies"), note="Shelving")
    ledger.add_txn(db, owner, kind="out", amount_kobo=n(45_000), account_id=bank.id, date_=t - timedelta(days=2), category_id=cat("Supplies"), note="Shelving")
    ledger.add_txn(db, users["cashier"], kind="in", amount_kobo=n(18_400), account_id=cash.id, date_=t, category_id=cat("Sales"), note="Counter sales")
    ledger.close_day(db, owner, account_id=cash.id, counted_kobo=ledger.expected_in_till(db, cash.id) - n(1_500), d=t - timedelta(days=1))
    db.commit()


def _repeating(db) -> None:
    t = clock.today()
    cat = {c.name: c.id for c in db.scalars(select(Category))}
    acct = db.scalars(select(Account).order_by(Account.id)).first().id
    for name, amt, cname, due in (("Shop rent", 15_000_000, "Rent", 5), ("Staff salaries", 13_000_000, "Salaries and wages", -2), ("Internet and data plan", 900_000, "Internet and data", 12)):
        d = t + timedelta(days=due)
        db.add(Recurring(name=name, amount_kobo=amt, frequency="monthly", next_date=d, anchor_day=d.day, category_id=cat.get(cname), account_id=acct))


def _products(db) -> None:
    owner = db.scalar(select(User).where(User.role == "owner"))
    for name, unit, cost, price, low, qty in [("Rice 50kg bag", "bag", 4_200_000, 5_000_000, 5, 14), ("Indomie carton", "carton", 780_000, 950_000, 8, 6),
                                              ("Groundnut oil 5L", "can", 920_000, 1_150_000, 6, 22), ("Sugar 1kg", "pack", 180_000, 230_000, 20, 0)]:
        p = Product(name=name, unit=unit, cost_kobo=cost, price_kobo=price, reorder_level=low)
        db.add(p)
        db.flush()
        if qty:
            db.add(StockMove(product_id=p.id, date=clock.today() - timedelta(days=20), kind="adjust", qty=qty, unit_cost_kobo=cost, note="Opening stock", created_by=owner.id))


def ensure_demo() -> None:
    from . import migrate
    migrate.upgrade()
    with SessionLocal() as db:
        if db.scalar(select(User)) is None:
            build(db)
        if db.scalar(select(Recurring)) is None and db.scalar(select(User)) is not None:
            _repeating(db)
            db.commit()
        if db.scalar(select(Product)) is None and db.scalar(select(User)) is not None:
            _products(db)
            db.commit()


if __name__ == "__main__":
    ensure_demo()
    with SessionLocal() as db:
        from . import reports, insights
        h = reports.home(db)
        print("cash", h["cash_kobo"] / 100, "owed to you", h["owed_to_you"]["total"] / 100, "overdue", h["owed_to_you"]["overdue"] / 100, "you owe", h["you_owe"]["total"] / 100, "runway", h["runway_weeks"])
        print("this month", {k: v for k, v in h["month"].items() if k.endswith("kobo")})
        print([f["title"] for f in insights.findings(db)])
