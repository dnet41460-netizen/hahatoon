"""Add tamper-evident hashes to the audit log."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime

import sqlalchemy as sa
from alembic import op

revision = "0004_audit_hash_chain"
down_revision = "0003_task_resolutions"
branch_labels = None
depends_on = None


def _hash(row, previous):
    created = row["created_at"]
    if isinstance(created, str):
        created = datetime.fromisoformat(created.replace("Z", "+00:00"))  # noqa: FURB162 Python 3.10 lacks fromisoformat Z support.
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    created = created.astimezone(UTC).isoformat(timespec="microseconds")
    material = {"id": row["id"], "role": row["role"], "action": row["action"],
                "entity": row["entity"], "entityId": row["entity_id"],
                "changes": row["changes"] or {}, "createdAt": created,
                "prevHash": previous}
    encoded = json.dumps(material, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def upgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("audit_entries")}
    if "prev_hash" not in columns:
        op.add_column("audit_entries", sa.Column("prev_hash", sa.String(64), nullable=True))
    if "entry_hash" not in columns:
        op.add_column("audit_entries", sa.Column("entry_hash", sa.String(64), nullable=True))
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("audit_entries")}
    if "ix_audit_entries_entry_hash" not in indexes:
        op.create_index("ix_audit_entries_entry_hash", "audit_entries", ["entry_hash"], unique=False)
    previous = ""
    rows = bind.execute(sa.text("SELECT id, role, action, entity, entity_id, changes, created_at FROM audit_entries ORDER BY id")).mappings()
    for row in rows:
        value = dict(row)
        try:
            value["changes"] = json.loads(value["changes"]) if isinstance(value["changes"], str) else value["changes"]
        except (TypeError, ValueError):
            value["changes"] = {}
        digest = _hash(value, previous)
        bind.execute(sa.text("UPDATE audit_entries SET prev_hash=:previous, entry_hash=:digest WHERE id=:id"),
                     {"previous": previous, "digest": digest, "id": value["id"]})
        previous = digest
    if "audit_heads" not in set(sa.inspect(bind).get_table_names()):
        op.create_table("audit_heads", sa.Column("id", sa.Integer(), primary_key=True),
                        sa.Column("entry_hash", sa.String(64), nullable=False, server_default=""))
    bind.execute(sa.text("INSERT INTO audit_heads (id, entry_hash) VALUES (1, :digest) "
                         "ON CONFLICT (id) DO UPDATE SET entry_hash=excluded.entry_hash"), {"digest": previous})


def downgrade():
    bind = op.get_bind()
    if "audit_heads" in sa.inspect(bind).get_table_names():
        op.drop_table("audit_heads")
    indexes = {index["name"] for index in sa.inspect(bind).get_indexes("audit_entries")}
    if "ix_audit_entries_entry_hash" in indexes:
        op.drop_index("ix_audit_entries_entry_hash", table_name="audit_entries")
    columns = {column["name"] for column in sa.inspect(bind).get_columns("audit_entries")}
    for name in ("entry_hash", "prev_hash"):
        if name in columns:
            op.drop_column("audit_entries", name)
