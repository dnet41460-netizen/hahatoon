"""Relational SQLAlchemy models for BoviID's operational data."""
from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utc_now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class ImportBatch(Base):
    __tablename__ = "import_batches"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    source_filename: Mapped[str] = mapped_column(String(255))
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    report: Mapped[dict] = mapped_column(JSON, default=dict)
    snapshot: Mapped[dict] = mapped_column(JSON)
    animals: Mapped[list[AnimalEntity]] = relationship(back_populates="import_batch", cascade="all, delete-orphan")
    events: Mapped[list[AnimalEvent]] = relationship(back_populates="import_batch", cascade="all, delete-orphan")
    source_rows: Mapped[list[ImportSourceRow]] = relationship(back_populates="import_batch", cascade="all, delete-orphan")


class AnimalEntity(Base):
    """One animal identity; INJ is indexed but deliberately not unique for dirty source data."""
    __tablename__ = "animals"

    uid: Mapped[str] = mapped_column(String(160), primary_key=True)
    inj: Mapped[str] = mapped_column(String(80), default="", index=True)
    inventory_number: Mapped[str] = mapped_column(String(80), default="", index=True)
    name: Mapped[str] = mapped_column(String(160), default="")
    status: Mapped[str] = mapped_column(String(80), default="")
    breed: Mapped[str] = mapped_column(String(120), default="")
    group_name: Mapped[str] = mapped_column(String(120), default="")
    birth_date: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    birth_raw: Mapped[str] = mapped_column(String(80), default="")
    source_sheet: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_row: Mapped[int | None] = mapped_column(Integer, nullable=True)
    automatically_corrected: Mapped[bool] = mapped_column(Boolean, default=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    import_batch_id: Mapped[int | None] = mapped_column(ForeignKey("import_batches.id", ondelete="CASCADE"), nullable=True, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now)
    import_batch: Mapped[ImportBatch | None] = relationship(back_populates="animals")
    inventory_periods: Mapped[list[InventoryAssignment]] = relationship(back_populates="animal", cascade="all, delete-orphan")


class InventoryAssignment(Base):
    __tablename__ = "inventory_assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    animal_uid: Mapped[str] = mapped_column(ForeignKey("animals.uid", ondelete="CASCADE"), index=True)
    inventory_number: Mapped[str] = mapped_column(String(80), index=True)
    valid_from: Mapped[str | None] = mapped_column(String(32), nullable=True)
    valid_to: Mapped[str | None] = mapped_column(String(32), nullable=True)
    source_sheet: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_row: Mapped[int | None] = mapped_column(Integer, nullable=True)
    automatically_corrected: Mapped[bool] = mapped_column(Boolean, default=False)
    import_batch_id: Mapped[int | None] = mapped_column(ForeignKey("import_batches.id", ondelete="CASCADE"), nullable=True, index=True)
    animal: Mapped[AnimalEntity] = relationship(back_populates="inventory_periods")


class AnimalEvent(Base):
    __tablename__ = "animal_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    animal_uid: Mapped[str] = mapped_column(ForeignKey("animals.uid", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(60), index=True)
    event_date: Mapped[str] = mapped_column(String(32), default="", index=True)
    source_sheet: Mapped[str | None] = mapped_column(String(120), nullable=True)
    source_row: Mapped[int | None] = mapped_column(Integer, nullable=True)
    automatically_corrected: Mapped[bool] = mapped_column(Boolean, default=False)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    role: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    import_batch_id: Mapped[int | None] = mapped_column(ForeignKey("import_batches.id", ondelete="CASCADE"), nullable=True, index=True)
    import_batch: Mapped[ImportBatch | None] = relationship(back_populates="events")


Index("ix_event_source", AnimalEvent.source_sheet, AnimalEvent.source_row)


class ImportSourceRow(Base):
    __tablename__ = "import_source_rows"
    __table_args__ = (UniqueConstraint("import_batch_id", "source_sheet", "source_row", name="uq_import_source_row"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    import_batch_id: Mapped[int] = mapped_column(ForeignKey("import_batches.id", ondelete="CASCADE"), index=True)
    source_sheet: Mapped[str] = mapped_column(String(120))
    source_row: Mapped[int] = mapped_column(Integer)
    automatically_corrected: Mapped[bool] = mapped_column(Boolean, default=False)
    raw_data: Mapped[dict] = mapped_column(JSON)
    import_batch: Mapped[ImportBatch] = relationship(back_populates="source_rows")


class AppSnapshot(Base):
    __tablename__ = "app_snapshots"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


class AuditEntry(Base):
    __tablename__ = "audit_entries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    role: Mapped[str] = mapped_column(String(40), index=True)
    action: Mapped[str] = mapped_column(String(40))
    entity: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[str] = mapped_column(String(160), index=True)
    changes: Mapped[dict] = mapped_column(JSON, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64), default="")
    entry_hash: Mapped[str] = mapped_column(String(64), default="", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, index=True)


class AuditHead(Base):
    __tablename__ = "audit_heads"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    entry_hash: Mapped[str] = mapped_column(String(64), default="")


class LinkResolution(Base):
    __tablename__ = "link_resolutions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    source_sheet: Mapped[str] = mapped_column(String(120))
    source_row: Mapped[int] = mapped_column(Integer)
    animal_uid: Mapped[str] = mapped_column(String(160), index=True)
    role: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    __table_args__ = (UniqueConstraint("source_sheet", "source_row", name="uq_manual_link"),)


class TaskResolution(Base):
    __tablename__ = "task_resolutions"
    __table_args__ = (UniqueConstraint("task_key", name="uq_task_resolution_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    task_key: Mapped[str] = mapped_column(String(500), index=True)
    batch_id: Mapped[str] = mapped_column(String(80), index=True)
    task_type: Mapped[str] = mapped_column(String(40))
    source_sheet: Mapped[str] = mapped_column(String(120))
    source_row: Mapped[int] = mapped_column(Integer)
    note: Mapped[str] = mapped_column(String(500), default="")
    role: Mapped[str] = mapped_column(String(40))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class DemoUser(Base):
    __tablename__ = "demo_users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    display_name: Mapped[str] = mapped_column(String(120))
    role: Mapped[str] = mapped_column(String(40), index=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class UserSession(Base):
    __tablename__ = "user_sessions"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("demo_users.id", ondelete="CASCADE"), index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class PublicPassportLink(Base):
    __tablename__ = "public_passport_links"

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    animal_uid: Mapped[str] = mapped_column(ForeignKey("animals.uid", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
