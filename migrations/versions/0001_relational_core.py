"""Initial normalized BoviID data model."""
from alembic import op
from sqlalchemy import inspect

from db_models import Base

revision = "0001_relational_core"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())
    # Preserve the previous JSON-based SQLite prototype for one-time import.
    for old, legacy in (("animals", "legacy_animals"), ("link_resolutions", "legacy_link_resolutions")):
        if old in tables and legacy not in tables:
            columns = {column["name"] for column in inspector.get_columns(old)}
            if "payload" in columns or "uid" in columns:
                op.rename_table(old, legacy)
    Base.metadata.create_all(bind=bind)


def downgrade():
    Base.metadata.drop_all(bind=op.get_bind())
