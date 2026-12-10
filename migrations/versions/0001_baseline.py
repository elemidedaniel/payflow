"""Baseline: every table that existed up to PayFlow v10.

Safe on a brand new database (creates them) and on an existing one (skips what is already there).
From here on, every change to the tables gets its own numbered migration.
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

# Tables added after v10 get their own migration; everything older is created here.
LATER = {"totp"}


def upgrade():
    from app.db import Base
    bind = op.get_bind()
    tables = [t for t in Base.metadata.sorted_tables if t.name not in LATER]
    Base.metadata.create_all(bind, tables=tables, checkfirst=True)


def downgrade():
    pass
