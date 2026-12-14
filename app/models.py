from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from . import clock
from .db import Base


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    username: Mapped[str] = mapped_column(String(40), unique=True)
    pw_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(12))            # owner, manager, cashier, accountant
    branch_id: Mapped[int | None] = mapped_column(Integer, nullable=True)   # a person can be tied to one branch; their entries are stamped with it
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=clock.utcnow)


class LoginSession(Base):
    __tablename__ = "sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=clock.utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(10))            # cash, bank, wallet, pos
    opening_kobo: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    kind: Mapped[str] = mapped_column(String(8))             # income, expense, owner
    icon: Mapped[str] = mapped_column(String(8), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Party(Base):
    __tablename__ = "parties"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(10))            # customer, supplier
    phone: Mapped[str] = mapped_column(String(30), default="")
    credit_limit_kobo: Mapped[int] = mapped_column(Integer, default=0)    # 0 = no limit
    note: Mapped[str] = mapped_column(String(200), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Invoice(Base):
    """Money owed to the business (receivable) or by it (payable). Counted as income or cost on the issue date."""
    __tablename__ = "invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))            # receivable, payable
    number: Mapped[str] = mapped_column(String(20))
    party_id: Mapped[int] = mapped_column(ForeignKey("parties.id"))
    issue_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    total_kobo: Mapped[int] = mapped_column(Integer)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), nullable=True)
    opening: Mapped[bool] = mapped_column(Boolean, default=False)           # a balance carried over from before PayFlow: not income or cost
    branch_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=clock.utcnow)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    party: Mapped[Party] = relationship()
    __table_args__ = (Index("ix_inv_party", "party_id"), Index("ix_inv_kind_due", "kind", "due_date"))


class Txn(Base):
    __tablename__ = "txns"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(10))            # in, out, transfer
    amount_kobo: Mapped[int] = mapped_column(Integer)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    to_account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), nullable=True)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), nullable=True)
    party_id: Mapped[int | None] = mapped_column(ForeignKey("parties.id"), nullable=True)
    invoice_id: Mapped[int | None] = mapped_column(ForeignKey("invoices.id"), nullable=True)
    branch_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    note: Mapped[str] = mapped_column(String(200), default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=clock.utcnow)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    voided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    __table_args__ = (Index("ix_txn_date", "date"), Index("ix_txn_invoice", "invoice_id"), Index("ix_txn_party", "party_id"), Index("ix_txn_account_date", "account_id", "date"), Index("ix_txn_voided", "voided_at"))


class DayClose(Base):
    __tablename__ = "day_closes"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date] = mapped_column(Date)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id"))
    expected_kobo: Mapped[int] = mapped_column(Integer)
    counted_kobo: Mapped[int] = mapped_column(Integer)
    by_user: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=clock.utcnow)


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=clock.utcnow)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(40))
    detail: Mapped[str] = mapped_column(Text, default="")


class Recurring(Base):
    """A cost that comes round again (rent, salaries, subscriptions). It reminds; money is only recorded when the owner says it was paid."""
    __tablename__ = "recurring"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    amount_kobo: Mapped[int] = mapped_column(Integer)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id"), nullable=True)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id"), nullable=True)
    party_id: Mapped[int | None] = mapped_column(ForeignKey("parties.id"), nullable=True)
    frequency: Mapped[str] = mapped_column(String(10))       # weekly, monthly, quarterly, yearly
    anchor_day: Mapped[int] = mapped_column(Integer, default=1)
    next_date: Mapped[date] = mapped_column(Date)
    last_paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=clock.utcnow)


class Reminder(Base):
    """A record that the owner nudged a customer, so nobody gets chased twice in a day."""
    __tablename__ = "reminders"
    id: Mapped[int] = mapped_column(primary_key=True)
    party_id: Mapped[int] = mapped_column(ForeignKey("parties.id"))
    sent_on: Mapped[date] = mapped_column(Date)
    channel: Mapped[str] = mapped_column(String(12), default="whatsapp")
    amount_kobo: Mapped[int] = mapped_column(Integer, default=0)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=clock.utcnow)
    __table_args__ = (Index("ix_rem_party", "party_id"),)


class Idempotency(Base):
    """Lets a phone retry a saved-offline entry without recording it twice."""
    __tablename__ = "idempotency"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    txn_id: Mapped[int] = mapped_column(Integer)
    user_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=clock.utcnow)


class Totp(Base):
    """Two-step sign-in secret for a user. Only counts once `enabled` is true."""
    __tablename__ = "totp"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    secret: Mapped[str] = mapped_column(String(64))
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    last_step: Mapped[int] = mapped_column(Integer, default=0)


class Product(Base):
    """Something the business sells. Quantity on hand is always worked out from StockMove rows, never stored, so it cannot drift."""
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    unit: Mapped[str] = mapped_column(String(16), default="pcs")
    cost_kobo: Mapped[int] = mapped_column(Integer, default=0)
    price_kobo: Mapped[int] = mapped_column(Integer, default=0)
    reorder_level: Mapped[int] = mapped_column(Integer, default=0)
    barcode: Mapped[str] = mapped_column(String(40), default="")
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=clock.utcnow)


class StockMove(Base):
    __tablename__ = "stock_moves"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    date: Mapped[date] = mapped_column(Date)
    kind: Mapped[str] = mapped_column(String(10))            # sale, restock, adjust
    qty: Mapped[int] = mapped_column(Integer)                # signed: sales are negative
    unit_price_kobo: Mapped[int] = mapped_column(Integer, default=0)   # price charged (sales)
    unit_cost_kobo: Mapped[int] = mapped_column(Integer, default=0)    # cost at the time
    txn_id: Mapped[int | None] = mapped_column(ForeignKey("txns.id"), nullable=True)
    note: Mapped[str] = mapped_column(String(120), default="")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    __table_args__ = (Index("ix_move_product", "product_id", "date"),)


class Proposal(Base):
    """Something the assistant suggests doing. Nothing happens until a person approves it."""
    __tablename__ = "proposals"
    id: Mapped[int] = mapped_column(primary_key=True)
    agent: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(20))  # chase | brief
    title: Mapped[str] = mapped_column(String(160))
    body: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[str] = mapped_column(Text, default="{}")  # JSON: facts the code worked out
    status: Mapped[str] = mapped_column(String(10), default="pending")  # pending | done | skipped
    ai: Mapped[bool] = mapped_column(Boolean, default=False)  # wording polished by AI
    dedupe: Mapped[str] = mapped_column(String(60), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=clock.utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    decided_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    __table_args__ = (Index("ix_prop_status", "status", "id"),)


class BillingPayment(Base):
    """One payment that extended a business's subscription. The reference is unique, so a repeated webhook cannot count twice."""
    __tablename__ = "billing_payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(80), unique=True)
    amount_kobo: Mapped[int] = mapped_column(Integer)
    months: Mapped[int] = mapped_column(Integer, default=0)
    days: Mapped[int] = mapped_column(Integer, default=0)
    source: Mapped[str] = mapped_column(String(10), default="paystack")  # paystack | manual
    email: Mapped[str] = mapped_column(String(120), default="")
    paid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=clock.utcnow)


class PayLink(Base):
    """A private web address a customer can open to pay one invoice online."""
    __tablename__ = "pay_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"), unique=True)
    token: Mapped[str] = mapped_column(String(40), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=clock.utcnow)


class OnlinePayment(Base):
    """A customer's online payment that was recorded. The reference is unique, so a repeat can never count twice."""
    __tablename__ = "online_payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    reference: Mapped[str] = mapped_column(String(80), unique=True)
    invoice_id: Mapped[int] = mapped_column(ForeignKey("invoices.id"))
    amount_kobo: Mapped[int] = mapped_column(Integer)
    payer_email: Mapped[str] = mapped_column(String(120), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=clock.utcnow)



class Branch(Base):
    __tablename__ = "branches"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Staff(Base):
    __tablename__ = "staff"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str] = mapped_column(String(30), default="")
    title: Mapped[str] = mapped_column(String(60), default="")
    salary_kobo: Mapped[int] = mapped_column(Integer, default=0)            # per month
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class StaffAdvance(Base):
    __tablename__ = "staff_advances"
    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    date: Mapped[date] = mapped_column(Date)
    amount_kobo: Mapped[int] = mapped_column(Integer)
    txn_id: Mapped[int | None] = mapped_column(ForeignKey("txns.id"), nullable=True)
    note: Mapped[str] = mapped_column(String(120), default="")
    voided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PayrollPayment(Base):
    __tablename__ = "payroll_payments"
    __table_args__ = (Index("ix_payroll_staff_month", "staff_id", "month"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    staff_id: Mapped[int] = mapped_column(ForeignKey("staff.id"))
    month: Mapped[str] = mapped_column(String(7))                            # YYYY-MM the salary is for
    date: Mapped[date] = mapped_column(Date)
    gross_kobo: Mapped[int] = mapped_column(Integer)
    deducted_kobo: Mapped[int] = mapped_column(Integer, default=0)           # advances taken back from this payment
    net_kobo: Mapped[int] = mapped_column(Integer)
    txn_id: Mapped[int | None] = mapped_column(ForeignKey("txns.id"), nullable=True)
    voided_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
