"""Persist manual closure of source-backed review tasks."""
from alembic import op
from sqlalchemy import inspect

from db_models import Base

revision = "0003_task_resolutions"
down_revision = "0002_animal_birth_date"
branch_labels = None
depends_on = None


def upgrade():
    if "task_resolutions" not in inspect(op.get_bind()).get_table_names():
        Base.metadata.tables["task_resolutions"].create(op.get_bind())


def downgrade():
    if "task_resolutions" in inspect(op.get_bind()).get_table_names():
        Base.metadata.tables["task_resolutions"].drop(op.get_bind())
