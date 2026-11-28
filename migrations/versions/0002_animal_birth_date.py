"""Add the normalized animal birth date column to existing installations."""
from __future__ import annotations

import json

from alembic import op
import sqlalchemy as sa

revision = "0002_animal_birth_date"
down_revision = "0001_relational_core"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    columns = {column["name"] for column in inspector.get_columns("animals")}
    if "birth_date" not in columns:
        op.add_column("animals", sa.Column("birth_date", sa.String(length=32), nullable=True))
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("animals")}
    if "ix_animals_birth_date" not in indexes:
        op.create_index("ix_animals_birth_date", "animals", ["birth_date"], unique=False)

    rows = bind.execute(sa.text("SELECT uid, payload FROM animals")).fetchall()
    for uid, payload in rows:
        try:
            value = json.loads(payload) if isinstance(payload, str) else payload
        except (TypeError, ValueError):
            value = {}
        if isinstance(value, dict) and value.get("birth"):
            bind.execute(sa.text("UPDATE animals SET birth_date=:birth WHERE uid=:uid AND birth_date IS NULL"),
                         {"birth": str(value["birth"])[:32], "uid": uid})


def downgrade():
    bind = op.get_bind()
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("animals")}
    if "ix_animals_birth_date" in indexes:
        op.drop_index("ix_animals_birth_date", table_name="animals")
    columns = {column["name"] for column in sa.inspect(bind).get_columns("animals")}
    if "birth_date" in columns:
        op.drop_column("animals", "birth_date")
