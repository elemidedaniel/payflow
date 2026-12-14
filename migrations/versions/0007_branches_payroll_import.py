"""Branches, payroll and staff advances, barcodes, and opening-balance invoices."""
import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def _cols(table):
    return {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def _add(table, column):
    if column.name not in _cols(table):
        op.add_column(table, column)


def upgrade():
    have = set(sa.inspect(op.get_bind()).get_table_names())
    if "branches" not in have:
        op.create_table("branches", sa.Column("id", sa.Integer, primary_key=True), sa.Column("name", sa.String(60), nullable=False), sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()))
    if "staff" not in have:
        op.create_table("staff", sa.Column("id", sa.Integer, primary_key=True), sa.Column("name", sa.String(80), nullable=False), sa.Column("phone", sa.String(30), nullable=False, server_default=""),
                        sa.Column("title", sa.String(60), nullable=False, server_default=""), sa.Column("salary_kobo", sa.Integer, nullable=False, server_default="0"),
                        sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()))
    if "staff_advances" not in have:
        op.create_table("staff_advances", sa.Column("id", sa.Integer, primary_key=True), sa.Column("staff_id", sa.Integer, sa.ForeignKey("staff.id"), nullable=False),
                        sa.Column("date", sa.Date, nullable=False), sa.Column("amount_kobo", sa.Integer, nullable=False), sa.Column("txn_id", sa.Integer, sa.ForeignKey("txns.id")),
                        sa.Column("note", sa.String(120), nullable=False, server_default=""), sa.Column("voided_at", sa.DateTime))
    if "payroll_payments" not in have:
        op.create_table("payroll_payments", sa.Column("id", sa.Integer, primary_key=True), sa.Column("staff_id", sa.Integer, sa.ForeignKey("staff.id"), nullable=False),
                        sa.Column("month", sa.String(7), nullable=False), sa.Column("date", sa.Date, nullable=False), sa.Column("gross_kobo", sa.Integer, nullable=False),
                        sa.Column("deducted_kobo", sa.Integer, nullable=False, server_default="0"), sa.Column("net_kobo", sa.Integer, nullable=False),
                        sa.Column("txn_id", sa.Integer, sa.ForeignKey("txns.id")), sa.Column("voided_at", sa.DateTime))
        op.create_index("ix_payroll_staff_month", "payroll_payments", ["staff_id", "month"])
    _add("users", sa.Column("branch_id", sa.Integer))
    _add("txns", sa.Column("branch_id", sa.Integer))
    _add("invoices", sa.Column("branch_id", sa.Integer))
    _add("invoices", sa.Column("opening", sa.Boolean, nullable=False, server_default=sa.false()))
    _add("products", sa.Column("barcode", sa.String(40), nullable=False, server_default=""))
    idx = {i["name"] for i in sa.inspect(op.get_bind()).get_indexes("txns")}
    if "ix_txn_branch" not in idx:
        op.create_index("ix_txn_branch", "txns", ["branch_id"])


def downgrade():
    pass
