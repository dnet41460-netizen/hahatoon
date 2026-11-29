"""Add random-token public passport verification links."""
import sqlalchemy as sa
from alembic import op

revision = "0005_public_passport_links"
down_revision = "0004_audit_hash_chain"
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    tables = set(sa.inspect(bind).get_table_names())
    if "public_passport_links" not in tables:
        op.create_table(
            "public_passport_links",
            sa.Column("token_hash", sa.String(64), primary_key=True),
            sa.Column("animal_uid", sa.String(160), sa.ForeignKey("animals.uid", ondelete="CASCADE"), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("public_passport_links")}
    if "ix_public_passport_links_animal_uid" not in indexes:
        op.create_index("ix_public_passport_links_animal_uid", "public_passport_links", ["animal_uid"])


def downgrade():
    op.drop_index("ix_public_passport_links_animal_uid", table_name="public_passport_links")
    op.drop_table("public_passport_links")
