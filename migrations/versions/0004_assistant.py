"""Assistant proposals."""
import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    if "proposals" not in set(sa.inspect(op.get_bind()).get_table_names()):
        op.create_table("proposals", sa.Column("id", sa.Integer, primary_key=True), sa.Column("agent", sa.String(20), nullable=False), sa.Column("kind", sa.String(20), nullable=False),
                        sa.Column("title", sa.String(160), nullable=False), sa.Column("body", sa.Text, nullable=False, server_default=""), sa.Column("data", sa.Text, nullable=False, server_default="{}"),
                        sa.Column("status", sa.String(10), nullable=False, server_default="pending"), sa.Column("ai", sa.Boolean, nullable=False, server_default=sa.false()),
                        sa.Column("dedupe", sa.String(60), nullable=False, unique=True), sa.Column("created_at", sa.DateTime), sa.Column("decided_at", sa.DateTime),
                        sa.Column("decided_by", sa.Integer, sa.ForeignKey("users.id")))
        op.create_index("ix_prop_status", "proposals", ["status", "id"])


def downgrade():
    op.drop_table("proposals")
