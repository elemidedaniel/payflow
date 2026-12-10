"""Products and stock movements."""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    have = set(sa.inspect(op.get_bind()).get_table_names())
    if "products" not in have:
        op.create_table("products", sa.Column("id", sa.Integer, primary_key=True), sa.Column("name", sa.String(80), nullable=False), sa.Column("unit", sa.String(16), nullable=False, server_default="pcs"),
                        sa.Column("cost_kobo", sa.Integer, nullable=False, server_default="0"), sa.Column("price_kobo", sa.Integer, nullable=False, server_default="0"),
                        sa.Column("reorder_level", sa.Integer, nullable=False, server_default="0"), sa.Column("active", sa.Boolean, nullable=False, server_default=sa.true()), sa.Column("created_at", sa.DateTime))
    if "stock_moves" not in have:
        op.create_table("stock_moves", sa.Column("id", sa.Integer, primary_key=True), sa.Column("product_id", sa.Integer, sa.ForeignKey("products.id"), nullable=False), sa.Column("date", sa.Date, nullable=False),
                        sa.Column("kind", sa.String(10), nullable=False), sa.Column("qty", sa.Integer, nullable=False), sa.Column("unit_price_kobo", sa.Integer, nullable=False, server_default="0"),
                        sa.Column("unit_cost_kobo", sa.Integer, nullable=False, server_default="0"), sa.Column("txn_id", sa.Integer, sa.ForeignKey("txns.id")), sa.Column("note", sa.String(120), nullable=False, server_default=""),
                        sa.Column("created_by", sa.Integer, sa.ForeignKey("users.id")))
        op.create_index("ix_move_product", "stock_moves", ["product_id", "date"])


def downgrade():
    op.drop_table("stock_moves")
    op.drop_table("products")
