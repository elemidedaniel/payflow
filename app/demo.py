"""A believable practice business: four months of a Lagos provisions store, so every screen has something to show."""
from __future__ import annotations

import random
from datetime import timedelta
from pathlib import Path

from sqlalchemy import func, select, update

from . import clock, ledger, security
from .db import Base, SessionLocal, engine
from .models import Account, Branch, Category, Party, Product, Recurring, Setting, Staff, User

LOGINS = [("owner", "Pay-Flow-Boss-26", "Ade Bakare", "owner"), ("manager", "Shelf-Stock-Mgr-26", "Funmi Okoro", "manager"),
          ("cashier", "till2026", "Chidi Eze", "cashier"), ("accountant", "Audit-Books-26", "Ibrahim Sule", "accountant"),
          ("cashier2", "till2026", "Tola Adewale", "cashier")]       # tied to the Ikeja outlet by topup()
DAYS = 160


def n(x: float) -> int:
    return int(round(x * 100))


def r50(x: float) -> int:
    """Round to a believable amount: the nearest ₦50."""
    return n(max(50, round(x / 50) * 50))


def build(db) -> None:
    rnd = random.Random(2026)
    today = clock.today()
    prev_start = (today.replace(day=1) - timedelta(days=1)).replace(day=1)   # payroll takes over salaries from last month on
    users = {}
    for uname, pw, name, role in LOGINS:
        u = User(name=name, username=uname, pw_hash=security.hash_pw(pw), role=role)
        db.add(u)
        users[uname] = u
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
        if d.day == 5 and d < prev_start:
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


PRODUCTS = [  # name, unit, cost, price, reorder level, quantity to have now, barcode
    ("Rice 50kg bag", "bag", 4_200_000, 5_000_000, 5, 14, "6001234500011"),
    ("Indomie carton", "carton", 780_000, 950_000, 8, 6, "6001234500028"),          # low
    ("Groundnut oil 5L", "can", 920_000, 1_150_000, 6, 22, "6001234500035"),
    ("Sugar 1kg", "pack", 180_000, 230_000, 20, 0, "6001234500042"),                # out of stock
    ("Peak milk tin", "tin", 95_000, 125_000, 24, 48, "6001234500059"),
    ("Spaghetti 500g", "pack", 62_000, 85_000, 30, 12, "6001234500066"),            # low
    ("Salt 500g", "pack", 25_000, 40_000, 30, 90, "6001234500073"),
    ("Coca-Cola 50cl crate", "crate", 420_000, 520_000, 6, 9, "6001234500080"),
    ("Bournvita 900g", "tin", 230_000, 295_000, 10, 4, "6001234500097"),            # low
    ("Tomato paste carton", "carton", 640_000, 780_000, 5, 11, "6001234500103"),
    ("Eggs crate (30)", "crate", 330_000, 400_000, 8, 15, "6001234500110"),
    ("Detergent 1kg", "pack", 110_000, 150_000, 15, 0, "6001234500127"),            # out of stock
]
STAFF = [("Funmi Okoro", "0803 700 0001", "Manager", 50_000), ("Chidi Eze", "0803 700 0002", "Cashier", 35_000),
         ("Tola Adewale", "0803 700 0003", "Cashier", 30_000), ("Musa Danjuma", "0803 700 0004", "Security", 25_000)]
AGEING = [(3, 38_500), (20, 52_000), (45, 64_300), (75, 41_800), (110, 27_500)]   # days since the invoice was issued; terms are 14 days
FILES = Path(__file__).resolve().parent.parent / "demo-files"


def _step(label: str, fn) -> None:
    try:
        fn()
    except Exception as e:                         # a demo top-up must never stop the app from starting
        print(f"  (demo: skipped {label}: {e})")


def _recurring(db) -> None:
    if db.scalar(select(Recurring)) is not None:
        return
    t = clock.today()
    cat = {c.name: c.id for c in db.scalars(select(Category))}
    acct = db.scalars(select(Account).order_by(Account.id)).first().id
    for name, amt, cname, due in (("Shop rent", 15_000_000, "Rent", 5), ("Staff salaries", 13_000_000, "Salaries and wages", -2), ("Internet and data plan", 900_000, "Internet and data", 12)):
        d = t + timedelta(days=due)
        db.add(Recurring(name=name, amount_kobo=amt, frequency="monthly", next_date=d, anchor_day=d.day, category_id=cat.get(cname), account_id=acct))


def _products(db) -> None:
    """12 products with barcodes, a month of sales, and a few left low or out so the warnings show."""
    from . import stock
    owner = db.scalar(select(User).where(User.role == "owner"))
    cash = db.scalar(select(Account).where(Account.kind == "cash"))
    have = {p.name: p for p in db.scalars(select(Product))}
    if all(p.barcode for p in have.values()) and len(have) >= len(PRODUCTS):
        return
    rnd = random.Random(7)
    for name, unit, cost, price, low, qty, code in PRODUCTS:
        p = have.get(name)
        if p is None:
            p = stock.save(db, owner, None, name=name, unit=unit, cost_kobo=cost, price_kobo=price, reorder_level=low, opening_qty=qty + 60, barcode=code)
        elif not p.barcode and not db.scalar(select(Product).where(Product.barcode == code)):
            p.barcode = code
    db.flush()
    today = clock.today()
    for _ in range(45):                            # a month of till sales, so "profit per item" has something to say
        d = today - timedelta(days=rnd.randint(0, 29))
        name = rnd.choice(PRODUCTS)[0]
        try:
            clock.set_today(d)
            stock.sell(db, owner, have.get(name, db.scalar(select(Product).where(Product.name == name))).id, rnd.randint(1, 3), account_id=cash.id, date_=d)
        except Exception:
            pass
        finally:
            clock.set_today(None)
    on = stock.on_hand(db)
    for name, unit, cost, price, low, qty, code in PRODUCTS:
        p = db.scalar(select(Product).where(Product.name == name))
        delta = qty - on.get(p.id, 0)
        if delta:
            stock.adjust(db, owner, p.id, delta, "Stock count")


def _branches(db) -> None:
    from . import branches
    from .models import Invoice, Txn
    if db.scalar(select(func.count()).select_from(Branch)):
        return
    owner = db.scalar(select(User).where(User.role == "owner"))
    main, ikeja = branches.save(db, owner, None, "Main shop"), branches.save(db, owner, None, "Ikeja outlet")
    db.flush()
    since = clock.today() - timedelta(days=60)
    db.execute(update(Txn).where(Txn.date >= since, Txn.kind != "transfer", Txn.branch_id.is_(None)).values(branch_id=main.id))
    db.execute(update(Txn).where(Txn.date >= since, Txn.kind == "in", Txn.id % 3 == 0).values(branch_id=ikeja.id))
    db.execute(update(Invoice).where(Invoice.issue_date >= since, Invoice.kind == "receivable").values(branch_id=main.id))
    for uname, b in (("cashier", main), ("cashier2", ikeja)):
        u = db.scalar(select(User).where(User.username == uname))
        if u:
            branches.assign(db, owner, u.id, b.id)


def _ageing_customer(db) -> None:
    if db.scalar(select(Party).where(Party.name == "Aunty Nkechi Stores")):
        return
    owner = db.scalar(select(User).where(User.role == "owner"))
    bank = db.scalar(select(Account).where(Account.kind == "bank"))
    cat = ledger.category_by_name(db, "Sales").id
    today = clock.today()
    nk = Party(name="Aunty Nkechi Stores", kind="customer", credit_limit_kobo=n(600_000), phone="0808 555 0107")
    db.add(nk)
    db.flush()
    for age, amt in AGEING:                        # one invoice in every ageing bucket
        d = today - timedelta(days=age)
        try:
            clock.set_today(d)
            inv = ledger.create_invoice(db, owner, kind="receivable", party_id=nk.id, total_kobo=n(amt), issue=d, due=d + timedelta(days=14), category_id=cat, note="Supply order")
        finally:
            clock.set_today(None)
        if age == 45:                              # a part payment, made 20 days after the invoice
            paid_on = d + timedelta(days=20)
            try:
                clock.set_today(paid_on)
                ledger.settle(db, owner, party_id=nk.id, amount_kobo=n(20_000), account_id=bank.id, date_=paid_on, invoice_id=inv.id)
            finally:
                clock.set_today(None)


def _staff(db) -> None:
    from . import payroll
    if db.scalar(select(func.count()).select_from(Staff)):
        return
    owner = db.scalar(select(User).where(User.role == "owner"))
    cash = db.scalar(select(Account).where(Account.kind == "cash"))
    bank = db.scalar(select(Account).where(Account.kind == "bank"))
    people = [payroll.save(db, owner, None, name=nm, phone=ph, title=ti, salary_kobo=n(sal)) for nm, ph, ti, sal in STAFF]
    db.flush()
    today = clock.today()
    prev_last = today.replace(day=1) - timedelta(days=1)
    try:
        clock.set_today(prev_last)                  # last month is already paid; this month is waiting to be run
        payroll.run(db, owner, prev_last.strftime("%Y-%m"), account_id=bank.id, date_=prev_last, lines=[{"staff_id": p.id, "deduct_kobo": 0} for p in people])
    finally:
        clock.set_today(None)
    payroll.give_advance(db, owner, people[2].id, amount_kobo=n(10_000), account_id=cash.id, date_=today - timedelta(days=8), note="School fees")   # Tola, deducted when you run this month's pay


def _bank_statement_rows(db) -> list[tuple]:
    """What the bank would show for the last 30 days: the books, with a few deliberate differences to find."""
    from .models import Txn
    bank = db.scalar(select(Account).where(Account.kind == "bank"))
    today = clock.today()
    rnd = random.Random(11)
    rows = []
    for t in db.scalars(select(Txn).where(Txn.date >= today - timedelta(days=30), Txn.voided_at.is_(None)).order_by(Txn.date, Txn.id)):
        cr = (t.kind == "in" and t.account_id == bank.id) or (t.kind == "transfer" and t.to_account_id == bank.id)
        dr = (t.kind == "out" and t.account_id == bank.id) or (t.kind == "transfer" and t.account_id == bank.id)
        if cr or dr:
            rows.append([t.date, (t.note or "Transaction").upper()[:40], t.amount_kobo, cr])
    if len(rows) > 8:
        for i in sorted(rnd.sample(range(len(rows)), 2), reverse=True):
            del rows[i]                              # in your books but not on the bank statement
        rows[3][0] += timedelta(days=1)              # a day late on the bank: still matches
        rows[5][2] += n(500)                         # a different amount: shows on both sides
    rows += [[today - timedelta(days=3), "SMS ALERT CHARGES", n(1_075), False], [today - timedelta(days=2), "TRANSFER FROM MAMA JOY CANTEEN", n(38_500), True],
             [today - timedelta(days=9), "ACCT MAINTENANCE FEE", n(2_500), False]]   # on the bank, not yet in your books
    return sorted(rows, key=lambda r: r[0])


def write_samples(db) -> None:
    """Files to practise with: import lists (with a few deliberate mistakes), a bank statement, and a receipt photo."""
    import csv
    FILES.mkdir(exist_ok=True)
    def w(name, rows):
        with open(FILES / name, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerows(rows)
    w("1-customers-to-import.csv", [["Customer name", "Phone number", "Amount owing", "Credit limit", "Notes"],
        ["Ade Stores", "803 111 2222", "45000", "200000", "Pays on Fridays"], ["Bisi Foods", "0805 333 4444", "0", "150000", ""],
        ["Chief Okafor", "8061234567", "128500", "500000", "Opening balance from the old notebook"], ["Hotel Royale", "0803 555 0101", "10000", "", "ALREADY IN PAYFLOW: will be skipped"],
        ["", "0809 000 0000", "5000", "", "NO NAME: will be flagged"], ["=HYPERLINK(\"http://bad.example\",\"click\")", "0807 111 0000", "2500", "", "FORMULA TRICK: will be neutralised"]])
    w("2-suppliers-to-import.csv", [["Supplier", "Phone", "Balance", "Note"], ["Ojota Poultry Farm", "0814 222 0001", "86000", "Eggs and chicken"], ["Kano Grains Ltd", "0815 222 0002", "0", ""],
        ["Mile 12 Foodstuff Traders", "0810 555 0201", "5000", "ALREADY IN PAYFLOW: will be skipped"]])
    w("3-products-to-import.csv", [["Product", "Unit", "Cost price", "Selling price", "Reorder level", "Opening stock", "Barcode"],
        ["Cornflakes 500g", "pack", "1400", "1850", "10", "24", "6009876500011"], ["Cooking gas refill 12.5kg", "refill", "13000", "15500", "3", "6", "6009876500028"],
        ["Tea bags 100s", "pack", "900", "1250", "8", "0", "6009876500035"], ["Duplicate barcode test", "pack", "100", "200", "1", "1", PRODUCTS[0][6]]])
    rows = _bank_statement_rows(db)
    w("4-bank-statement.csv", [["Account Statement - Bank account"], ["Date", "Description", "Debit", "Credit"]] +
      [[r[0].strftime("%d/%m/%Y"), r[1], "" if r[3] else f"{r[2] / 100:.2f}", f"{r[2] / 100:.2f}" if r[3] else ""] for r in rows])
    try:
        from PIL import Image, ImageDraw, ImageFont
        img = Image.new("RGB", (640, 900), "white")
        dr = ImageDraw.Draw(img)
        big, small = ImageFont.load_default(size=34), ImageFont.load_default(size=26)
        y = 40
        for text, f in [("MAMA PUT SUPPLIES", big), ("12 Allen Avenue, Ikeja", small), ("Date: " + clock.today().strftime("%d/%m/%Y"), small), ("-" * 34, small), ("Rice 50kg x2          76,000.00", small),
                        ("Veg oil 5L x3         18,000.00", small), ("Seasoning cubes x10    4,500.00", small), ("Transport              2,500.00", small), ("-" * 34, small), ("TOTAL NGN         101,000.00", big),
                        ("Paid by transfer", small), ("Thank you for your business", small)]:
            dr.text((40, y), text, fill="black", font=f)
            y += 62 if f is big else 54
        img.save(FILES / "5-receipt-sample.png")
    except Exception as e:
        print("  (demo: receipt picture skipped:", e, ")")
    (FILES / "barcodes.txt").write_text("Barcodes of the practice products (type them in the scanner box):\n\n" + "\n".join(f"{c}  {nm}" for nm, _, _, _, _, _, c in PRODUCTS) + "\n")


def topup(db) -> None:
    """Brings any practice database up to date, including older ones made before these features existed. Safe to run again."""
    u = db.scalar(select(User).where(User.username == "cashier2"))
    if u is None and db.scalar(select(User)) is not None:
        db.add(User(name="Tola Adewale", username="cashier2", pw_hash=security.hash_pw("till2026"), role="cashier"))
    for label, fn in (("repeating costs", _recurring), ("products", _products), ("branches", _branches), ("customer ageing", _ageing_customer), ("staff", _staff)):
        _step(label, lambda f=fn: (f(db), db.commit()))
    _step("assistant", lambda: (__import__("app.assistant", fromlist=["x"]).run_if_due(db), db.commit()))
    _step("sample files", lambda: write_samples(db))


def ensure_demo() -> None:
    from . import migrate
    migrate.upgrade()
    with SessionLocal() as db:
        if db.scalar(select(User)) is None:
            build(db)
        topup(db)


if __name__ == "__main__":
    ensure_demo()
    with SessionLocal() as db:
        from . import reports, insights
        h = reports.home(db)
        print("cash", h["cash_kobo"] / 100, "owed to you", h["owed_to_you"]["total"] / 100, "overdue", h["owed_to_you"]["overdue"] / 100, "you owe", h["you_owe"]["total"] / 100, "runway", h["runway_weeks"])
        print("this month", {k: v for k, v in h["month"].items() if k.endswith("kobo")})
        print([f["title"] for f in insights.findings(db)])
        print("sample files in", FILES)
