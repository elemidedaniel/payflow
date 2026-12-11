"""Subscription payments."""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    if "billing_payments" not in set(sa.inspect(op.get_bind()).get_table_names()):
        op.create_table("billing_payments", sa.Column("id", sa.Integer, primary_key=True), sa.Column("reference", sa.String(80), nullable=False, unique=True),
                        sa.Column("amount_kobo", sa.Integer, nullable=False), sa.Column("months", sa.Integer, nullable=False, server_default="0"), sa.Column("days", sa.Integer, nullable=False, server_default="0"),
                        sa.Column("source", sa.String(10), nullable=False, server_default="paystack"), sa.Column("email", sa.String(120), nullable=False, server_default=""),
                        sa.Column("paid_until", sa.Date), sa.Column("created_at", sa.DateTime))


def downgrade():
    op.drop_table("billing_payments")
