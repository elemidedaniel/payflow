"""Two-step sign-in table and indexes that keep lists fast with tens of thousands of entries."""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    insp = sa.inspect(op.get_bind())
    if "totp" not in insp.get_table_names():
        op.create_table("totp", sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id"), primary_key=True), sa.Column("secret", sa.String(64), nullable=False),
                        sa.Column("enabled", sa.Boolean, nullable=False, server_default=sa.false()), sa.Column("last_step", sa.Integer, nullable=False, server_default="0"))
    have = {i["name"] for i in insp.get_indexes("txns")}
    if "ix_txn_account_date" not in have:
        op.create_index("ix_txn_account_date", "txns", ["account_id", "date"])
    if "ix_txn_voided" not in have:
        op.create_index("ix_txn_voided", "txns", ["voided_at"])


def downgrade():
    op.drop_index("ix_txn_voided", "txns")
    op.drop_index("ix_txn_account_date", "txns")
    op.drop_table("totp")
