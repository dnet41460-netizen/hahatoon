"""SQLAlchemy repository with Alembic migrations and a SQLite development default."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine, event, func, inspect, or_, select
from sqlalchemy.engine.url import make_url
from sqlalchemy.orm import Session, sessionmaker

from db_models import (
    AnimalEntity,
    AnimalEvent,
    AppSnapshot,
    AuditEntry,
    AuditHead,
    DemoUser,
    ImportBatch,
    ImportSourceRow,
    InventoryAssignment,
    LinkResolution,
    PublicPassportLink,
    TaskResolution,
    UserSession,
    utc_now,
)

ROOT = Path(__file__).resolve().parent


def _default_database() -> Path | str:
    # Free Render demo instances have ephemeral storage, so keep the demo
    # self-contained even if an old PostgreSQL URL is still configured there.
    if os.environ.get("RENDER") and os.environ.get("BOVIID_DEMO") == "1":
        return Path("/tmp/boviid.sqlite3")
    return os.environ.get("BOVIID_DATABASE_URL") or ROOT / ".boviid" / "boviid.sqlite3"


def _audit_digest(entry: AuditEntry, previous: str) -> str:
    created = entry.created_at
    if isinstance(created, str):
        created = datetime.fromisoformat(created.replace("Z", "+00:00"))  # noqa: FURB162 Python 3.10 lacks fromisoformat Z support.
    if created.tzinfo is None:
        created = created.replace(tzinfo=UTC)
    created = created.astimezone(UTC).isoformat(timespec="microseconds")
    material = {"id": entry.id, "role": entry.role, "action": entry.action,
                "entity": entry.entity, "entityId": entry.entity_id,
                "changes": entry.changes or {}, "createdAt": created,
                "prevHash": previous}
    payload = json.dumps(material, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _iso(value: datetime | None) -> str:
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone().isoformat(timespec="seconds")


def _read_source_metadata(event: dict) -> tuple[str | None, int | None, bool]:
    sheet = event.get("sourceSheet")
    row = event.get("sourceRow", event.get("row"))
    try:
        row = int(row) if row is not None else None
    except (TypeError, ValueError):
        row = None
    return sheet, row, bool(event.get("autoCorrected"))


class Store:
    def __init__(self, database: Path | str | None = None):
        database = database or _default_database()
        if isinstance(database, Path) or (isinstance(database, str) and "://" not in database):
            path = Path(database).resolve()
            path.parent.mkdir(parents=True, exist_ok=True)
            url = URL.create("sqlite", database=path.as_posix())
            self.path: Path | None = path
        else:
            url = str(database)
            if url.startswith("postgres://"):
                url = "postgresql+psycopg://" + url[len("postgres://"):]
            elif url.startswith("postgresql://") and "+" not in url.split(":", 1)[0]:
                url = "postgresql+psycopg://" + url[len("postgresql://"):]
            url = make_url(url)
            self.path = None
        kwargs: dict[str, Any] = {"future": True, "pool_pre_ping": True}
        if url.get_backend_name() == "sqlite":
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 15}
        self.engine = create_engine(url, **kwargs)
        if self.engine.dialect.name == "sqlite":
            @event.listens_for(self.engine, "connect")
            def _sqlite_pragmas(connection, _record):
                cursor = connection.cursor()
                cursor.execute("PRAGMA foreign_keys=ON")
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.close()
        self.Session = sessionmaker(self.engine, expire_on_commit=False, class_=Session)
        self._run_migrations(url)
        self._import_legacy_sqlite()

    @staticmethod
    def _run_migrations(url):
        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "migrations"))
        config.set_main_option("sqlalchemy.url", str(url).replace("%", "%%"))
        config.attributes["boviid_explicit_database_url"] = True
        command.upgrade(config, "head")

    def _import_legacy_sqlite(self):
        if self.engine.dialect.name != "sqlite":
            return
        tables = set(inspect(self.engine).get_table_names())
        if not {"legacy_animals", "legacy_link_resolutions", "app_data", "records", "audit_log"}.intersection(tables):
            return
        uid_remap: dict[str, str] = {}
        with self.Session.begin() as db:
            done = db.get(AppSnapshot, "legacy_migrated")
            if done:
                return
            old_import = None
            if "app_data" in tables:
                row = db.connection().exec_driver_sql("SELECT value FROM app_data WHERE key='import'").fetchone()
                if row:
                    try:
                        old_import = json.loads(row[0])
                    except (ValueError, TypeError):
                        old_import = None
        if old_import:
            if old_import.get("sheets"):
                from domain import analyze_book
                refreshed = analyze_book({"fileName": old_import.get("fileName", "legacy-import"), "sheets": old_import["sheets"]})
                refreshed["isDemo"] = bool(old_import.get("isDemo"))
                new_by_row = {animal.get("sourceRow"): animal["uid"] for animal in refreshed.get("animals", [])}
                uid_remap = {animal.get("uid"): new_by_row.get(animal.get("sourceRow"), animal.get("uid"))
                             for animal in old_import.get("animals", []) if animal.get("uid")}
                old_import = refreshed
            self.save_import(old_import)
        with self.Session.begin() as db:
            tables = set(inspect(self.engine).get_table_names())
            if "legacy_animals" in tables:
                for uid, payload in db.connection().exec_driver_sql("SELECT uid,payload FROM legacy_animals").fetchall():
                    value = _json_load(payload, {})
                    uid = uid_remap.get(uid, uid)
                    value["uid"] = uid
                    item = db.get(AnimalEntity, uid)
                    if item is None:
                        db.add(self._animal_model(value, None))
                    else:
                        updated = self._animal_model(value, item.import_batch_id)
                        for key in ("inj", "inventory_number", "name", "status", "breed", "group_name", "birth_raw", "payload", "automatically_corrected"):
                            setattr(item, key, getattr(updated, key))
            if "records" in tables:
                for rec_id, uid, payload, created_at in db.connection().exec_driver_sql("SELECT id,uid,payload,created_at FROM records ORDER BY id").fetchall():
                    value = _json_load(payload, {})
                    uid = uid_remap.get(uid, uid)
                    value["uid"] = uid
                    self._ensure_animal(db, uid)
                    value.pop("recordId", None)
                    model = self._event_model(value, role=value.get("role", ""))
                    db.add(model)
                    db.flush()
                    value["recordId"] = model.id
                    value.setdefault("createdAt", created_at)
                    model.payload = value
            if "audit_log" in tables:
                for row in db.connection().exec_driver_sql("SELECT id,role,action,entity,entity_id,changes,created_at FROM audit_log ORDER BY id").fetchall():
                    if db.get(AuditEntry, row[0]) is None:
                        self._add_audit(db, row[1], row[2], row[3], row[4], _json_load(row[5], {}), _datetime(row[6]))
            if "legacy_link_resolutions" in tables:
                for sheet, source_row, uid, role, created_at in db.connection().exec_driver_sql("SELECT source_sheet,source_row,uid,role,created_at FROM legacy_link_resolutions").fetchall():
                    db.add(LinkResolution(source_sheet=sheet, source_row=source_row, animal_uid=uid_remap.get(uid, uid), role=role, created_at=_datetime(created_at)))
            db.add(AppSnapshot(key="legacy_migrated", value={"migratedAt": _iso(utc_now())}))

    def _ensure_animal(self, db: Session, uid: str) -> AnimalEntity:
        animal = db.get(AnimalEntity, uid)
        if animal is None:
            animal = AnimalEntity(uid=uid, payload={"uid": uid})
            db.add(animal)
            db.flush()
        return animal

    @staticmethod
    def _add_audit(db: Session, role: str, action: str, entity: str, entity_id: str,
                   changes: dict, created_at: datetime | None = None) -> AuditEntry:
        head = db.scalar(select(AuditHead).where(AuditHead.id == 1).with_for_update())
        if head is None:
            head = AuditHead(id=1, entry_hash="")
            db.add(head)
            db.flush()
        entry = AuditEntry(role=role, action=action, entity=entity, entity_id=entity_id,
                           changes=changes or {}, created_at=created_at or utc_now(), prev_hash=head.entry_hash or "")
        db.add(entry)
        db.flush()
        entry.entry_hash = _audit_digest(entry, head.entry_hash or "")
        head.entry_hash = entry.entry_hash
        db.flush()
        return entry

    @staticmethod
    def _animal_model(animal: dict, batch_id: int | None, updated_at=None) -> AnimalEntity:
        corrected = bool(animal.get("injStatus") == "normalized" or animal.get("inventoryOriginal") and animal.get("inventoryOriginal") != animal.get("id") or animal.get("birthOriginal") != animal.get("birth") or
                         animal.get("breedOriginal") and animal.get("breedOriginal") != animal.get("breed") or
                         animal.get("groupOriginal") and animal.get("groupOriginal") != animal.get("group"))
        return AnimalEntity(uid=str(animal["uid"]), inj=str(animal.get("inj") or ""), inventory_number=str(animal.get("id") or ""),
                            name=str(animal.get("name") or ""), status=str(animal.get("status") or ""), breed=str(animal.get("breed") or ""),
                            group_name=str(animal.get("group") or ""), birth_date=animal.get("birth"), birth_raw=str(animal.get("birthOriginal") or animal.get("birth") or ""),
                            source_sheet=animal.get("sourceSheet") or "Реестр", source_row=animal.get("sourceRow"), automatically_corrected=corrected,
                            payload=animal, import_batch_id=batch_id, updated_at=updated_at or utc_now())

    @staticmethod
    def _event_model(record: dict, role: str = "", event_id: int | None = None, batch_id: int | None = None) -> AnimalEvent:
        sheet, row, corrected = _read_source_metadata(record)
        created = _datetime(record.get("createdAt")) if record.get("createdAt") else utc_now()
        return AnimalEvent(id=event_id, animal_uid=str(record["uid"]), event_type=str(record.get("type") or "record"),
                           event_date=str(record.get("date") or ""), source_sheet=sheet, source_row=row,
                           automatically_corrected=corrected, payload=record, role=role or str(record.get("role") or ""),
                           created_at=created, import_batch_id=batch_id)

    def save_import(self, value: dict, content_hash: str | None = None) -> bool:
        if not content_hash:
            content_hash = hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()
        with self.Session.begin() as db:
            existing = db.scalar(select(ImportBatch).where(ImportBatch.content_hash == content_hash))
            if existing:
                active_ref = db.get(AppSnapshot, "import")
                active_id = active_ref.value.get("batchId") if active_ref and isinstance(active_ref.value, dict) else None
                if active_id == existing.id:
                    return False
                if active_id:
                    db.query(AnimalEntity).filter(AnimalEntity.import_batch_id == active_id).delete(synchronize_session=False)
                    db.query(AnimalEvent).filter(AnimalEvent.import_batch_id == active_id).delete(synchronize_session=False)
                    db.query(InventoryAssignment).filter(InventoryAssignment.import_batch_id == active_id).delete(synchronize_session=False)
                    db.query(ImportSourceRow).filter(ImportSourceRow.import_batch_id == active_id).delete(synchronize_session=False)
                batch = existing
                batch.report = {**(batch.report or {}), "previousBatchId": active_id,
                                "previousSnapshot": db.get(ImportBatch, active_id).snapshot if active_id and db.get(ImportBatch, active_id) else None,
                                "previousContentHash": db.get(ImportBatch, active_id).content_hash if active_id and db.get(ImportBatch, active_id) else None}
                batch.snapshot = value
            else:
                active_ref = db.get(AppSnapshot, "import")
                active_id = active_ref.value.get("batchId") if active_ref and isinstance(active_ref.value, dict) else None
                previous = db.get(ImportBatch, active_id) if active_id else None
                if active_id:
                    db.query(AnimalEntity).filter(AnimalEntity.import_batch_id == active_id).delete(synchronize_session=False)
                    db.query(AnimalEvent).filter(AnimalEvent.import_batch_id == active_id).delete(synchronize_session=False)
                    db.query(InventoryAssignment).filter(InventoryAssignment.import_batch_id == active_id).delete(synchronize_session=False)
                    db.query(ImportSourceRow).filter(ImportSourceRow.import_batch_id == active_id).delete(synchronize_session=False)
            batch = ImportBatch(content_hash=content_hash, source_filename=str(value.get("fileName") or "import.xlsx"),
                                report={**value.get("diagnostics", {}).get("summary", {}),
                                        "previousBatchId": previous.id if active_id and previous else None,
                                        "previousSnapshot": previous.snapshot if previous else None,
                                        "previousContentHash": previous.content_hash if previous else None}, snapshot=value) if not existing else existing
            if not existing:
                db.add(batch)
                db.flush()
            snapshot = db.get(AppSnapshot, "import")
            if snapshot:
                snapshot.value = {"batchId": batch.id}
            else:
                db.add(AppSnapshot(key="import", value={"batchId": batch.id}))
            animals = []
            assignments = []
            for animal in value.get("animals", []):
                animals.append(self._animal_model(animal, batch.id, batch.imported_at))
                if animal.get("id"):
                    assignments.append(InventoryAssignment(animal_uid=animal["uid"], inventory_number=str(animal["id"]),
                                                           valid_from=None, valid_to=None, source_sheet="Реестр", source_row=animal.get("sourceRow"),
                                                           automatically_corrected=bool(animal.get("inventoryOriginal") and animal.get("inventoryOriginal") != animal.get("id")), import_batch_id=batch.id))
            if animals:
                db.bulk_save_objects(animals)
                db.flush()
            if assignments:
                db.bulk_save_objects(assignments)

            def flush_buffer(buffer):
                if buffer:
                    db.bulk_save_objects(buffer)
                    buffer.clear()

            events = []
            for animal in value.get("animals", []):
                for record in animal.get("history", []):
                    events.append(self._event_model({**record, "uid": animal["uid"]}, batch_id=batch.id))
                    if len(events) >= 2000:
                        flush_buffer(events)
            flush_buffer(events)

            source_rows = []
            for sheet, sheet_data in value.get("sheets", {}).items():
                for row in sheet_data.get("rows", []):
                    source_row = row.get("_row")
                    if source_row is None:
                        continue
                    source_rows.append(ImportSourceRow(import_batch_id=batch.id, source_sheet=str(row.get("_sourceSheet") or sheet), source_row=int(source_row),
                                                       automatically_corrected=_row_was_corrected(sheet, row), raw_data=row))
                    if len(source_rows) >= 2000:
                        flush_buffer(source_rows)
            flush_buffer(source_rows)
        return True

    def rollback_import(self) -> bool:
        with self.Session() as db:
            active_ref = db.get(AppSnapshot, "import")
            active_id = active_ref.value.get("batchId") if active_ref and isinstance(active_ref.value, dict) else None
            active = db.get(ImportBatch, active_id) if active_id else None
            if not active or not active.report.get("previousSnapshot"):
                return False
            previous_snapshot = active.report["previousSnapshot"]
            previous_hash = active.report.get("previousContentHash")
        with self.Session.begin() as db:
            db.query(ImportBatch).delete(synchronize_session=False)
            db.query(AppSnapshot).filter(AppSnapshot.key == "import").delete(synchronize_session=False)
        self.save_import(previous_snapshot, previous_hash)
        return True

    def get_import(self) -> dict | None:
        with self.Session() as db:
            snapshot = db.get(AppSnapshot, "import")
            if snapshot:
                value = snapshot.value
                batch_id = value.get("batchId") if isinstance(value, dict) else None
                batch = db.get(ImportBatch, batch_id) if batch_id else None
                if batch:
                    return batch.snapshot
                return value.get("data", value) if isinstance(value, dict) else value
        return None

    def import_report(self) -> dict:
        with self.Session() as db:
            batch_id = db.get(AppSnapshot, "import")
            batch = db.get(ImportBatch, batch_id.value.get("batchId")) if batch_id and batch_id.value.get("batchId") else None
            if not batch:
                return {}
            summary = {key: value for key, value in (batch.report or {}).items() if key not in {"previousSnapshot", "previousContentHash", "previousBatchId"}}
            return {"batchId": batch.id, "fileName": batch.source_filename, "importedAt": _iso(batch.imported_at),
                    "contentHash": batch.content_hash, "canRollback": bool(batch.report.get("previousSnapshot")), "summary": summary}

    def save_animal(self, animal: dict, role: str, action: str, changes: dict | None = None) -> dict:
        now = utc_now()
        with self.Session.begin() as db:
            model = db.get(AnimalEntity, animal["uid"])
            if model is None:
                model = self._animal_model(animal, None)
                db.add(model)
            else:
                batch_id = model.import_batch_id
                updated = self._animal_model(animal, batch_id)
                for key in ("inj", "inventory_number", "name", "status", "breed", "group_name", "birth_date", "birth_raw", "source_sheet", "source_row", "automatically_corrected", "payload", "import_batch_id"):
                    setattr(model, key, getattr(updated, key))
            if animal.get("id") and not db.query(InventoryAssignment).filter_by(animal_uid=animal["uid"], inventory_number=str(animal["id"])).first():
                db.add(InventoryAssignment(animal_uid=animal["uid"], inventory_number=str(animal["id"]), source_sheet=animal.get("sourceSheet"), source_row=animal.get("sourceRow")))
            entry = self._add_audit(db, role, action, "animal", animal["uid"],
                                    changes or {"name": animal.get("name"), "inventory": animal.get("id"), "status": animal.get("status")}, now)
            audit_id = entry.id
        return {"id": audit_id, "role": role, "action": action, "entity": "animal", "entityId": animal["uid"], "changes": changes or {}, "createdAt": _iso(now)}

    def animal_overrides(self) -> dict[str, dict]:
        with self.Session() as db:
            rows = db.scalars(select(AnimalEntity).outerjoin(
                ImportBatch, AnimalEntity.import_batch_id == ImportBatch.id
            ).where(or_(AnimalEntity.import_batch_id.is_(None), AnimalEntity.updated_at > ImportBatch.imported_at))).all()
            return {item.uid: item.payload for item in rows}

    def animal(self, uid: str) -> dict | None:
        with self.Session() as db:
            row = db.get(AnimalEntity, uid)
            return row.payload if row else None

    def animal_linked_sources(self, uid: str) -> list[dict]:
        with self.Session() as db:
            active = db.get(AppSnapshot, "import")
            batch_id = active.value.get("batchId") if active and isinstance(active.value, dict) else None
            if not batch_id:
                return []
            rows = db.execute(select(ImportSourceRow.source_sheet, ImportSourceRow.source_row,
                                     ImportSourceRow.raw_data).join(
                LinkResolution, (LinkResolution.source_sheet == ImportSourceRow.source_sheet) &
                                (LinkResolution.source_row == ImportSourceRow.source_row)
            ).where(LinkResolution.animal_uid == uid, ImportSourceRow.import_batch_id == batch_id,
                     LinkResolution.source_sheet == "Ветжурнал")).all()
            return [{"sheet": row.source_sheet, "row": row.source_row, "data": row.raw_data} for row in rows]

    def create_record(self, record: dict, role: str) -> tuple[dict, dict]:
        now = utc_now()
        with self.Session.begin() as db:
            self._ensure_animal(db, record["uid"])
            item = {**record, "role": role, "createdAt": _iso(now)}
            model = self._event_model(item, role)
            db.add(model)
            db.flush()
            item["recordId"] = model.id
            model.payload = item
            changes = {key: value for key, value in item.items() if key not in ("uid", "createdAt", "role")}
            audit = self._add_audit(db, role, "create", item["type"], item["uid"], changes, now)
            audit_id = audit.id
        return item, {"id": audit_id, "role": role, "action": "create", "entity": item["type"], "entityId": item["uid"], "changes": changes, "createdAt": _iso(now)}

    def records(self) -> dict[str, list[dict]]:
        with self.Session() as db:
            rows = db.scalars(select(AnimalEvent).where(AnimalEvent.import_batch_id.is_(None)).order_by(AnimalEvent.id)).all()
            out: dict[str, list[dict]] = {}
            for row in rows:
                out.setdefault(row.animal_uid, []).append(row.payload)
            return out

    def animal_history(self, uid: str) -> list[dict]:
        with self.Session() as db:
            rows = db.scalars(select(AnimalEvent).where(AnimalEvent.animal_uid == uid).order_by(AnimalEvent.event_date, AnimalEvent.id)).all()
            return [row.payload for row in rows]

    def all_animal_histories(self) -> dict[str, list[dict]]:
        with self.Session() as db:
            rows = db.scalars(select(AnimalEvent).order_by(AnimalEvent.animal_uid, AnimalEvent.event_date, AnimalEvent.id)).all()
            histories: dict[str, list[dict]] = {}
            for row in rows:
                histories.setdefault(row.animal_uid, []).append(row.payload)
            return histories

    def replace_public_passport_link(self, uid: str, token_hash: str) -> None:
        with self.Session.begin() as db:
            db.query(PublicPassportLink).filter_by(animal_uid=uid).delete(synchronize_session=False)
            db.add(PublicPassportLink(token_hash=token_hash, animal_uid=uid, created_at=utc_now()))

    def public_passport_uid(self, token_hash: str) -> str | None:
        with self.Session() as db:
            link = db.get(PublicPassportLink, token_hash)
            return link.animal_uid if link else None

    def get_record(self, record_id: int) -> dict | None:
        with self.Session() as db:
            row = db.get(AnimalEvent, record_id)
            return row.payload if row and row.import_batch_id is None else None

    def update_record(self, record_id: int, record: dict, role: str) -> tuple[dict, dict] | None:
        now = utc_now()
        with self.Session.begin() as db:
            model = db.get(AnimalEvent, record_id)
            if not model or model.import_batch_id is not None:
                return None
            before = model.payload
            updated = {**before, **record, "recordId": record_id, "createdAt": before.get("createdAt", _iso(now)), "updatedAt": _iso(now), "role": role}
            changes = {key: {"before": before.get(key), "after": updated.get(key)} for key in record if before.get(key) != updated.get(key)}
            model.event_date = str(updated.get("date") or "")
            model.payload = updated
            model.role = role
            audit = self._add_audit(db, role, "update", model.event_type, model.animal_uid, changes, now)
            audit_id = audit.id
        return updated, {"id": audit_id, "role": role, "action": "update", "entity": updated.get("type", "record"), "entityId": updated.get("uid", ""), "changes": changes, "createdAt": _iso(now)}

    def audit(self, limit: int = 500) -> list[dict]:
        with self.Session() as db:
            rows = db.scalars(select(AuditEntry).order_by(AuditEntry.id.desc()).limit(limit)).all()
            return [{"id": r.id, "role": r.role, "action": r.action, "entity": r.entity, "entityId": r.entity_id, "changes": r.changes, "createdAt": _iso(r.created_at), "prevHash": r.prev_hash, "hash": r.entry_hash} for r in rows]

    def verify_audit(self) -> dict:
        with self.Session() as db:
            rows = db.scalars(select(AuditEntry).order_by(AuditEntry.id)).all()
            previous = ""
            for row in rows:
                if (row.prev_hash or "") != previous or row.entry_hash != _audit_digest(row, previous):
                    return {"valid": False, "checked": row.id - 1, "firstInvalidId": row.id, "headHash": previous}
                previous = row.entry_hash
            head = db.get(AuditHead, 1)
            if head and (head.entry_hash or "") != previous:
                return {"valid": False, "checked": len(rows), "firstInvalidId": None, "headHash": previous}
            return {"valid": True, "checked": len(rows), "firstInvalidId": None, "headHash": previous}

    def save_link(self, sheet: str, row: int, uid: str, role: str) -> dict:
        now = utc_now()
        changes = {"sheet": sheet, "row": row, "uid": uid}
        with self.Session.begin() as db:
            link = db.scalar(select(LinkResolution).where(LinkResolution.source_sheet == sheet, LinkResolution.source_row == row))
            if link:
                link.animal_uid, link.role, link.created_at = uid, role, now
            else:
                db.add(LinkResolution(source_sheet=sheet, source_row=row, animal_uid=uid, role=role, created_at=now))
            audit = self._add_audit(db, role, "link", sheet, f"{sheet}:{row}", changes, now)
            audit_id = audit.id
        return {"id": audit_id, "role": role, "action": "link", "entity": sheet, "entityId": f"{sheet}:{row}", "changes": changes, "createdAt": _iso(now)}

    def links(self) -> dict[str, str]:
        with self.Session() as db:
            rows = db.scalars(select(LinkResolution)).all()
            return {f"{row.source_sheet}:{row.source_row}": row.animal_uid for row in rows}

    def task_resolutions(self, batch_id: str | int | None = None) -> list[dict]:
        with self.Session() as db:
            query = select(TaskResolution).order_by(TaskResolution.id)
            if batch_id is not None:
                query = query.where(TaskResolution.batch_id == str(batch_id))
            rows = db.scalars(query).all()
            return [{"taskKey": row.task_key, "batchId": row.batch_id, "type": row.task_type,
                     "sheet": row.source_sheet, "row": row.source_row, "note": row.note,
                     "role": row.role, "createdAt": _iso(row.created_at)} for row in rows]

    def resolve_task(self, task_key: str, batch_id: str | int, task_type: str,
                     sheet: str, row: int, note: str, role: str) -> dict:
        now = utc_now()
        with self.Session.begin() as db:
            model = db.scalar(select(TaskResolution).where(TaskResolution.task_key == task_key))
            if model is None:
                model = TaskResolution(task_key=task_key, batch_id=str(batch_id), task_type=task_type,
                                       source_sheet=sheet, source_row=row, note=note, role=role, created_at=now)
                db.add(model)
                self._add_audit(db, role, "close", "task", task_key,
                                {"type": task_type, "sheet": sheet, "row": row, "note": note}, now)
                db.flush()
            return {"taskKey": model.task_key, "batchId": model.batch_id, "type": model.task_type,
                    "sheet": model.source_sheet, "row": model.source_row, "note": model.note,
                    "role": model.role, "createdAt": _iso(model.created_at)}

    def clear_links(self) -> None:
        with self.Session.begin() as db:
            db.query(LinkResolution).delete(synchronize_session=False)

    def seed_demo_users(self, users: list[dict]) -> None:
        with self.Session.begin() as db:
            for user in users:
                if not db.scalar(select(DemoUser).where(DemoUser.username == user["username"])):
                    db.add(DemoUser(**user))

    def demo_user(self, username: str) -> DemoUser | None:
        with self.Session() as db:
            return db.scalar(select(DemoUser).where(DemoUser.username == username, DemoUser.enabled.is_(True)))

    def count_animals(self) -> int:
        with self.Session() as db:
            return int(db.scalar(select(func.count()).select_from(AnimalEntity)) or 0)

    def create_session(self, user_id: int, token_hash: str, expires_at: datetime) -> None:
        with self.Session.begin() as db:
            db.add(UserSession(token_hash=token_hash, user_id=user_id, expires_at=expires_at))

    def revoke_session(self, token_hash: str) -> None:
        with self.Session.begin() as db:
            session = db.get(UserSession, token_hash)
            if session:
                db.delete(session)

    def replace_session(self, old_token_hash: str, user_id: int, new_token_hash: str, expires_at: datetime) -> bool:
        with self.Session.begin() as db:
            old_session = db.get(UserSession, old_token_hash)
            if not old_session:
                return False
            old_expiry = old_session.expires_at
            if old_expiry.tzinfo is None:
                old_expiry = old_expiry.replace(tzinfo=UTC)
            if old_expiry <= utc_now():
                db.delete(old_session)
                return False
            db.delete(old_session)
            db.add(UserSession(token_hash=new_token_hash, user_id=user_id, expires_at=expires_at))
            return True

    def session_user(self, token_hash: str) -> DemoUser | None:
        with self.Session() as db:
            session = db.get(UserSession, token_hash)
            if not session:
                return None
            expires_at = session.expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
            if expires_at <= utc_now():
                return None
            return db.get(DemoUser, session.user_id)

    def close(self) -> None:
        self.engine.dispose()


def _json_load(value, fallback):
    try:
        return json.loads(value) if isinstance(value, str) else value
    except (ValueError, TypeError):
        return fallback


def _datetime(value):
    if isinstance(value, datetime):
        return value
    if value:
        try:
            return datetime.fromisoformat(str(value))
        except ValueError:
            pass
    return utc_now()


def _row_was_corrected(sheet: str, row: dict) -> bool:
    from domain import canonical_inj, normalize_date
    for header, value in row.items():
        key = str(header).casefold()
        if "инж" in key or "tag" in key:
            normalized, status = canonical_inj(value)
            if status == "normalized" and normalized:
                return True
        if any(marker in key for marker in ("дата", "date", "рожд")) and value not in (None, ""):
            normalized = normalize_date(value)
            if normalized.get("value") and str(value) != normalized["value"]:
                return True
    return False
