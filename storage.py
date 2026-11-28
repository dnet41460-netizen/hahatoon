"""SQLAlchemy repository with Alembic migrations and a SQLite development default."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, create_engine, event, func, inspect, select
from sqlalchemy.engine.url import make_url
from sqlalchemy.orm import Session, sessionmaker

from db_models import (AnimalEntity, AnimalEvent, AppSnapshot, AuditEntry, DemoUser,
                       ImportBatch, ImportSourceRow, InventoryAssignment, LinkResolution, TaskResolution,
                       UserSession, utc_now)

ROOT = Path(__file__).resolve().parent


def _iso(value: datetime | None) -> str:
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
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
        database = database or os.environ.get("BOVIID_DATABASE_URL") or ROOT / ".boviid" / "boviid.sqlite3"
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
                        db.add(AuditEntry(id=row[0], role=row[1], action=row[2], entity=row[3], entity_id=row[4], changes=_json_load(row[5], {}), created_at=_datetime(row[6])))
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
    def _animal_model(animal: dict, batch_id: int | None) -> AnimalEntity:
        corrected = bool(animal.get("injStatus") == "normalized" or animal.get("inventoryOriginal") and animal.get("inventoryOriginal") != animal.get("id") or animal.get("birthOriginal") != animal.get("birth") or
                         animal.get("breedOriginal") and animal.get("breedOriginal") != animal.get("breed") or
                         animal.get("groupOriginal") and animal.get("groupOriginal") != animal.get("group"))
        return AnimalEntity(uid=str(animal["uid"]), inj=str(animal.get("inj") or ""), inventory_number=str(animal.get("id") or ""),
                            name=str(animal.get("name") or ""), status=str(animal.get("status") or ""), breed=str(animal.get("breed") or ""),
                            group_name=str(animal.get("group") or ""), birth_date=animal.get("birth"), birth_raw=str(animal.get("birthOriginal") or animal.get("birth") or ""),
                            source_sheet=animal.get("sourceSheet") or "Реестр", source_row=animal.get("sourceRow"), automatically_corrected=corrected,
                            payload=animal, import_batch_id=batch_id)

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
                snapshot = db.get(AppSnapshot, "import")
                if snapshot:
                    snapshot.value = {"batchId": existing.id}
                else:
                    db.add(AppSnapshot(key="import", value={"batchId": existing.id}))
                return False
            db.query(ImportBatch).delete(synchronize_session=False)
            batch = ImportBatch(content_hash=content_hash, source_filename=str(value.get("fileName") or "import.xlsx"),
                                report=value.get("diagnostics", {}).get("summary", {}), snapshot=value)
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
                animals.append(self._animal_model(animal, batch.id))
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
                    source_rows.append(ImportSourceRow(import_batch_id=batch.id, source_sheet=sheet, source_row=int(source_row),
                                                       automatically_corrected=_row_was_corrected(sheet, row), raw_data=row))
                    if len(source_rows) >= 2000:
                        flush_buffer(source_rows)
            flush_buffer(source_rows)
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
            return {"batchId": batch.id, "fileName": batch.source_filename, "importedAt": _iso(batch.imported_at),
                    "contentHash": batch.content_hash, "summary": batch.report} if batch else {}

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
            entry = AuditEntry(role=role, action=action, entity="animal", entity_id=animal["uid"],
                               changes=changes or {"name": animal.get("name"), "inventory": animal.get("id"), "status": animal.get("status")}, created_at=now)
            db.add(entry)
            db.flush()
            audit_id = entry.id
        return {"id": audit_id, "role": role, "action": action, "entity": "animal", "entityId": animal["uid"], "changes": changes or {}, "createdAt": _iso(now)}

    def animal_overrides(self) -> dict[str, dict]:
        with self.Session() as db:
            rows = db.scalars(select(AnimalEntity)).all()
            return {item.uid: item.payload for item in rows}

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
            audit = AuditEntry(role=role, action="create", entity=item["type"], entity_id=item["uid"], changes=changes, created_at=now)
            db.add(audit)
            db.flush()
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
            audit = AuditEntry(role=role, action="update", entity=model.event_type, entity_id=model.animal_uid, changes=changes, created_at=now)
            db.add(audit)
            db.flush()
            audit_id = audit.id
        return updated, {"id": audit_id, "role": role, "action": "update", "entity": updated.get("type", "record"), "entityId": updated.get("uid", ""), "changes": changes, "createdAt": _iso(now)}

    def audit(self, limit: int = 500) -> list[dict]:
        with self.Session() as db:
            rows = db.scalars(select(AuditEntry).order_by(AuditEntry.id.desc()).limit(limit)).all()
            return [{"id": r.id, "role": r.role, "action": r.action, "entity": r.entity, "entityId": r.entity_id, "changes": r.changes, "createdAt": _iso(r.created_at)} for r in rows]

    def save_link(self, sheet: str, row: int, uid: str, role: str) -> dict:
        now = utc_now()
        changes = {"sheet": sheet, "row": row, "uid": uid}
        with self.Session.begin() as db:
            link = db.scalar(select(LinkResolution).where(LinkResolution.source_sheet == sheet, LinkResolution.source_row == row))
            if link:
                link.animal_uid, link.role, link.created_at = uid, role, now
            else:
                db.add(LinkResolution(source_sheet=sheet, source_row=row, animal_uid=uid, role=role, created_at=now))
            audit = AuditEntry(role=role, action="link", entity=sheet, entity_id=f"{sheet}:{row}", changes=changes, created_at=now)
            db.add(audit)
            db.flush()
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
                db.add(AuditEntry(role=role, action="close", entity="task", entity_id=task_key,
                                  changes={"type": task_type, "sheet": sheet, "row": row, "note": note}, created_at=now))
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
                old_expiry = old_expiry.replace(tzinfo=timezone.utc)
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
                expires_at = expires_at.replace(tzinfo=timezone.utc)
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
