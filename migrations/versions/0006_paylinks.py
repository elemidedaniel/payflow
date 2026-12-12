"""Pay links and online payments."""
import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    have = set(sa.inspect(op.get_bind()).get_table_names())
    if "pay_links" not in have:
        op.create_table("pay_links", sa.Column("id", sa.Integer, primary_key=True), sa.Column("invoice_id", sa.Integer, sa.ForeignKey("invoices.id"), nullable=False, unique=True),
                        sa.Column("token", sa.String(40), nullable=False, unique=True), sa.Column("created_at", sa.DateTime))
    if "online_payments" not in have:
        op.create_table("online_payments", sa.Column("id", sa.Integer, primary_key=True), sa.Column("reference", sa.String(80), nullable=False, unique=True),
                        sa.Column("invoice_id", sa.Integer, sa.ForeignKey("invoices.id"), nullable=False), sa.Column("amount_kobo", sa.Integer, nullable=False),
                        sa.Column("payer_email", sa.String(120), nullable=False, server_default=""), sa.Column("created_at", sa.DateTime))


def downgrade():
    op.drop_table("online_payments")
    op.drop_table("pay_links")
