"""Loopback-only HTTP API and static server for the BoviID hackathon MVP."""
from __future__ import annotations

import gzip
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import time
import uuid
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from datetime import date as calendar_date
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, unquote, urlparse

from demo_data import demo_result
from domain import analyze_book, canonical_inj, normalize_date, parse_csv, parse_xlsx
from import_tools import (
    analyze_preview,
    apply_mapping,
    export_xlsx,
    mapping_preview,
    template_xlsx,
)
from reproduction import (
    fit_wood_curve,
    lactation_deviation,
    reproduction_analytics,
    split_lactations,
)
from storage import Store

ROOT = Path(__file__).resolve().parent
STORE = Store()
MAX_UPLOAD = 25 * 1024 * 1024
MAX_JSON = 1024 * 1024
SESSION_SECONDS = 12 * 60 * 60
ENVIRONMENT = os.environ.get("BOVIID_ENV", "development").strip().casefold()


def demo_mode_enabled(environment: str, configured_flag: str | None) -> bool:
    """Default demo accounts on locally, but require an explicit production flag."""
    if configured_flag is None:
        return environment != "production"
    return configured_flag.strip().casefold() in {"1", "true", "yes"}


DEMO_MODE = demo_mode_enabled(ENVIRONMENT, os.environ.get("BOVIID_DEMO"))
def local_secret_key() -> str:
    secret_path = ROOT / ".boviid" / "session.key"
    secret_path.parent.mkdir(parents=True, exist_ok=True)
    if not secret_path.exists():
        secret_path.write_text(secrets.token_urlsafe(48), encoding="ascii")
    return secret_path.read_text(encoding="ascii").strip()

SECRET_KEY = os.environ.get("BOVIID_SECRET_KEY") or local_secret_key()
BUILD_VERSION = os.environ.get("BOVIID_BUILD_VERSION") or os.environ.get("RENDER_GIT_COMMIT", "dev")
COOKIE_SECURE = ENVIRONMENT == "production" or os.environ.get("BOVIID_COOKIE_SECURE", "0").strip() == "1"
FULL_DEMO_CACHE: dict | None = None
FULL_DEMO_CONTENT_HASH = ""
IMPORT_CACHE: dict | None = None
IMPORT_CACHE_CONTENT_HASH = ""
PUBLIC_HITS: dict[str, deque] = defaultdict(deque)
LOGIN_FAILURES: dict[str, deque] = defaultdict(deque)
LOGIN_FAILURE_LOCK = Lock()
LOGIN_WINDOW_SECONDS = 600
LOGIN_FAILURE_LIMIT = 10

def session_hash(token: str) -> str:
    return hmac.new(SECRET_KEY.encode("utf-8"), token.encode("ascii", "ignore"), hashlib.sha256).hexdigest()

def session_cookie(token: str, max_age: int) -> str:
    secure = "; Secure" if COOKIE_SECURE else ""
    return f"boviid_session={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={max_age}{secure}"
DEMO_ACCOUNTS = [
    {"username": "zootech", "password": "boviid123", "display_name": "Айгерим К.", "role": "zootech"},
    {"username": "vet", "password": "boviid123", "display_name": "Ержан С.", "role": "vet"},
    {"username": "operator", "password": "boviid123", "display_name": "Дана М.", "role": "operator"},
    {"username": "manager", "password": "boviid123", "display_name": "Нурлан Б.", "role": "manager"},
]


def password_digest(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return f"pbkdf2_sha256$200000${salt.hex()}${digest.hex()}"


def password_matches(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt_hex, expected = encoded.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(rounds)).hex()
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def seed_demo_accounts(store: Store) -> None:
    store.seed_demo_users([{"username": user["username"], "display_name": user["display_name"], "role": user["role"],
                            "password_hash": password_digest(user["password"])} for user in DEMO_ACCOUNTS])

# These are demonstration workflows, not an authentication system. The server
# validates the selected demo role for each write; the app remains bound to localhost.
ROLE_TYPES = {
    "Зоотехник": {"insemination", "movement", "exit"},
    "Ветеринар": {"vet", "vaccine"},
    "Оператор": {"milk", "calving"},
    "Руководитель": set(),
}
ROLE_KEYS = {"zootech": "Зоотехник", "vet": "Ветеринар", "operator": "Оператор", "manager": "Руководитель"}
ROLE_CODES = {value: key for key, value in ROLE_KEYS.items()}
WRITE_ROLES = {"Зоотехник"}
RECORD_LABELS = {
    "insemination": "Осеменение", "calving": "Отёл", "milk": "Контрольная дойка",
    "vet": "Ветеринарная запись", "vaccine": "Ветмероприятие", "movement": "Перемещение", "exit": "Выбытие",
}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, fmt, *args):
        print("[BoviID] " + re.sub(r"/verify/[A-Za-z0-9_-]{43}(?:/qr)?", "/verify/[redacted]", fmt % args))

    def end_headers(self):
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' data:; connect-src 'self'; font-src 'self' data:")
        self.send_header("Cache-Control", getattr(self, "_cache_control", "no-store"))
        super().end_headers()

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/demo" and not self.check_same_origin():
            return
        if path in ("/", "/index.html", "/for-experts"):
            return self.send_index_html()
        if path in ("/app.js", "/styles.css"):
            asset_path = ROOT / path.lstrip("/")
            version = hashlib.sha256(asset_path.read_bytes()).hexdigest()[:16] if asset_path.is_file() else ""
            requested = parse_qs(urlparse(self.path).query).get("v", [""])[0]
            self._cache_control = "public, max-age=31536000, immutable" if requested == version else "no-store"
        if path == "/api/import/template":
            body = template_xlsx()
            self.send_download(200, body, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "boviid-template.xlsx")
            return
        if path == "/api/export.xlsx":
            if not self.current_user():
                self.send_json(401, {"error": "Войдите в систему"})
                return
            snapshot = get_import_data() or {}
            body = export_xlsx(snapshot, current_animals(), STORE.records())
            self.send_download(200, body, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "boviid-export.xlsx")
            return
        public_match = re.fullmatch(r"/verify/([A-Za-z0-9_-]{43})(/qr)?", path)
        if public_match:
            if not self.allow_public_request():
                self.send_json(429, {"error": "Too many requests"})
            elif public_match.group(2):
                self.handle_public_qr(public_match.group(1))
            else:
                self.handle_public_passport(public_match.group(1))
        elif path in ("/health", "/api/health"):
            try:
                from sqlalchemy import text
                with STORE.engine.connect() as connection:
                    connection.execute(text("SELECT 1"))
                    animal_count = STORE.count_animals()
                self.send_json(200, {"status": "ok", "service": "BoviID", "version": BUILD_VERSION,
                                     "database": "available", "animals": animal_count})
            except Exception:  # noqa: BLE001 - Database driver failures must produce a health 503.
                self.send_json(503, {"status": "error", "service": "BoviID", "version": BUILD_VERSION,
                                     "database": "unavailable"})
        elif path == "/api/config":
            profiles = [{"username": user["username"], "displayName": user["display_name"], "role": user["role"]}
                        for user in DEMO_ACCOUNTS] if DEMO_MODE else []
            self.send_json(200, {"demoMode": DEMO_MODE, "environment": ENVIRONMENT, "demoAccounts": profiles})
        elif path == "/api/analytics/reproduction":
            if not self.current_user():
                self.send_json(401, {"error": "Войдите в систему"})
                return
            query = parse_qs(urlparse(self.path).query)
            try:
                days = int(query.get("days", ["365"])[0])
                days = None if days <= 0 else min(days, 3650)
            except (TypeError, ValueError):
                days = 365
            try:
                rules = json.loads((ROOT / "data" / "rules.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                rules = {}
            histories = STORE.all_animal_histories()
            animals = [{**animal, "history": histories.get(animal.get("uid"), animal.get("history", []))} for animal in current_animals()]
            result = reproduction_analytics(
                animals, data_reference_date(get_import_data() or {}), days,
                int(rules.get("servicePeriodAlertDays", 90)),
                set(rules.get("servicePeriodGroups", [])) or None,
            )
            milk_alerts = []
            for animal in animals:
                groups = split_lactations(animal.get("milkRecords", []))
                if not groups:
                    continue
                fit = fit_wood_curve(groups[-1], max_kg=float(rules.get("milkMaxKg", 80)))
                deviation = lactation_deviation(groups[-1], fit, int(rules.get("lactationDeviationLastRecords", 2)), float(rules.get("lactationDeviationPercent", 20))) if fit else None
                if deviation:
                    milk_alerts.append({"uid": animal.get("uid"), "name": animal.get("name") or animal.get("id") or "", "inventory": animal.get("id") or "", **deviation})
            result["lactationAlerts"] = milk_alerts
            self.send_json(200, result)
        elif path == "/api/me":
            user = self.current_user()
            if not user:
                self.send_json(401, {"error": "\u0412\u043e\u0439\u0434\u0438\u0442\u0435 \u0432 \u0441\u0438\u0441\u0442\u0435\u043c\u0443"})
            else:
                self.send_json(200, self.user_view(user))
        elif path == "/api/audit/verify":
            if not self.current_user():
                self.send_json(401, {"error": "\u0412\u043e\u0439\u0434\u0438\u0442\u0435 \u0432 \u0441\u0438\u0441\u0442\u0435\u043c\u0443"})
                return
            self.send_json(200, STORE.verify_audit())
        elif path == "/api/demo":
            if not self.current_user():
                self.send_json(401, {"error": "\u0412\u043e\u0439\u0434\u0438\u0442\u0435 \u0432 \u0441\u0438\u0441\u0442\u0435\u043c\u0443"})
                return
            full_demo_active = (FULL_DEMO_CACHE is not None and
                                STORE.import_report().get("contentHash") == FULL_DEMO_CONTENT_HASH)
            result = get_import_data() if full_demo_active else demo_result()
            result["isDemo"] = True
            if not full_demo_active and STORE.save_import(result):
                STORE.clear_links()
            self.send_json(200, client_state(merge_persisted_state(result)))
        elif path == "/api/state":
            if not self.current_user():
                self.send_json(401, {"error": "\u0412\u043e\u0439\u0434\u0438\u0442\u0435 \u0432 \u0441\u0438\u0441\u0442\u0435\u043c\u0443"})
                return
            imported = get_import_data()
            self.send_json(200, client_state(merge_persisted_state(imported or {})))
        elif path.startswith("/api/animals/") and path.endswith("/history"):
            user = self.current_user()
            if not user:
                self.send_json(401, {"error": "\u0412\u043e\u0439\u0434\u0438\u0442\u0435 \u0432 \u0441\u0438\u0441\u0442\u0435\u043c\u0443"})
                return
            uid = unquote(path[len("/api/animals/"):-len("/history")].strip("/"))
            animal = next((item for item in current_animals() if item.get("uid") == uid), None) or STORE.animal(uid)
            if not animal:
                self.send_json(404, {"error": "\u0416\u0438\u0432\u043e\u0442\u043d\u043e\u0435 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u043e"})
                return
            history = STORE.animal_history(uid) or animal.get("history", [])
            linked_rows = STORE.animal_linked_sources(uid)
            existing_vet_rows = {event.get("row") for event in history if event.get("type") == "vet"}
            for linked in linked_rows:
                source = linked["data"]
                if linked["row"] in existing_vet_rows:
                    continue
                parsed_date = normalize_date(source.get("Дата"))
                history.append({"type": "vet", "date": parsed_date["value"] or str(source.get("Дата") or ""),
                                "diagnosis": str(source.get("Диагноз") or ""), "medicine": str(source.get("Препарат") or ""),
                                "dose": str(source.get("Доза") or ""), "courseDays": source.get("Курс, дн."),
                                "milkWaitDays": source.get("Ожидание по молоку, дн."),
                                "veterinarian": str(source.get("Ветврач") or ""), "row": linked["row"], "manuallyLinked": True})
            history.sort(key=lambda event: (event.get("date") or "", event.get("row") or event.get("recordId") or 0))
            rules = json.loads((ROOT / "data" / "rules.json").read_text(encoding="utf-8"))
            groups = split_lactations(animal.get("milkRecords", []))
            lactations = []
            for index, records in enumerate(groups, 1):
                fit = fit_wood_curve(records, max_kg=float(rules.get("milkMaxKg", 80)))
                deviation = lactation_deviation(records, fit, int(rules.get("lactationDeviationLastRecords", 2)), float(rules.get("lactationDeviationPercent", 20))) if fit else None
                lactations.append({"number": index, "model": fit, "deviation": deviation})
            fit = lactations[-1]["model"] if lactations else None
            deviation = lactations[-1]["deviation"] if lactations else None
            self.send_json(200, {"uid": uid, "history": history, "milkRecords": animal.get("milkRecords", []),
                                 "lactation": fit, "lactations": lactations, "lactationDeviation": deviation,
                                 "milkLimits": {"min": float(rules.get("milkMinKg", 0)), "max": float(rules.get("milkMaxKg", 80))}})
        elif path.startswith("/api/"):
            self.send_json(404, {"error": "Маршрут API не найден"})
        else:
            if path == "/":
                self.path = "/index.html"
            super().do_GET()

    def allow_public_request(self) -> bool:
        now = time.monotonic()
        hits = PUBLIC_HITS[self.client_address[0]]
        while hits and now - hits[0] > 60:
            hits.popleft()
        if len(hits) >= 30:
            return False
        hits.append(now)
        return True

    def handle_public_link(self, uid: str):
        user = self.current_user()
        if not user:
            self.send_json(401, {"error": "\u0412\u043e\u0439\u0434\u0438\u0442\u0435 \u0432 \u0441\u0438\u0441\u0442\u0435\u043c\u0443"})
            return
        if user.role == "manager":
            self.send_json(403, {"error": "\u0420\u0443\u043a\u043e\u0432\u043e\u0434\u0438\u0442\u0435\u043b\u044c \u043c\u043e\u0436\u0435\u0442 \u0442\u043e\u043b\u044c\u043a\u043e \u043f\u0440\u043e\u0441\u043c\u0430\u0442\u0440\u0438\u0432\u0430\u0442\u044c \u0434\u0430\u043d\u043d\u044b\u0435"})
            return
        if not any(item.get("uid") == uid for item in current_animals()):
            self.send_json(404, {"error": "\u041f\u0430\u0441\u043f\u043e\u0440\u0442 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d"})
            return
        token = secrets.token_urlsafe(32)
        STORE.replace_public_passport_link(uid, hashlib.sha256(token.encode("ascii")).hexdigest())
        self.send_json(201, {"url": f"/verify/{token}", "qrUrl": f"/verify/{token}/qr"})

    def public_passport_data(self, token: str) -> dict | None:
        uid = STORE.public_passport_uid(hashlib.sha256(token.encode("ascii")).hexdigest())
        animal = next((item for item in current_animals() if item.get("uid") == uid), None) if uid else None
        if not animal:
            return None
        history = animal.get("history") or STORE.animal_history(uid)
        try:
            validity = int(json.loads((ROOT / "data" / "rules.json").read_text(encoding="utf-8")).get("vaccinationValidityDays", 365))
        except (OSError, ValueError, TypeError):
            validity = 365
        today, vaccines = calendar_date.today(), []
        for event in history:
            if event.get("type") != "vaccine":
                continue
            normalized = normalize_date(event.get("date"))
            date_value = normalized.get("value") or ""
            try:
                active = 0 <= (today - calendar_date.fromisoformat(date_value)).days <= validity
            except ValueError:
                active = False
            vaccines.append({"date": date_value, "name": str(event.get("activity") or event.get("title") or "\u0412\u0430\u043a\u0446\u0438\u043d\u0430\u0446\u0438\u044f"), "active": active})
        vaccines.sort(key=lambda item: item["date"], reverse=True)
        payload = {"inj": animal.get("inj") or "", "breed": animal.get("breed") or "", "birth": animal.get("birth") or "",
                   "mother": animal.get("mother") or "", "father": animal.get("father") or "",
                   "vaccinations": vaccines, "status": animal.get("status") or ""}
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        payload["fingerprint"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return payload

    def handle_public_passport(self, token: str):
        data = self.public_passport_data(token)
        if not data:
            self.send_error(404)
            return
        esc = lambda value: html.escape(str(value or ""), quote=True)
        vaccine_rows = "".join(f"<li>{esc(item['date'])} · {esc(item['name'])} — {('\u0434\u0435\u0439\u0441\u0442\u0432\u0443\u0435\u0442' if item['active'] else '\u043d\u0435 \u043f\u043e\u0434\u0442\u0432\u0435\u0440\u0436\u0434\u0435\u043d\u0430')}</li>" for item in data["vaccinations"])
        labels = {"inj": "\u0418\u041d\u0416", "breed": "\u041f\u043e\u0440\u043e\u0434\u0430", "birth": "\u0414\u0430\u0442\u0430 \u0440\u043e\u0436\u0434\u0435\u043d\u0438\u044f", "mother": "\u041c\u0430\u0442\u044c", "father": "\u041e\u0442\u0435\u0446", "status": "\u0421\u0442\u0430\u0442\u0443\u0441"}
        rows = "".join(f"<dt>{labels[key]}</dt><dd>{esc(data[key]) or '—'}</dd>" for key in labels)
        title = "\u041f\u0443\u0431\u043b\u0438\u0447\u043d\u0430\u044f \u043f\u0440\u043e\u0432\u0435\u0440\u043a\u0430 \u043f\u0430\u0441\u043f\u043e\u0440\u0442\u0430 \u041a\u0420\u0421"
        document = f"<!doctype html><html lang='ru'><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{title}</title><style>body{{font:16px system-ui,sans-serif;background:#f4f7f2;color:#263b2d;margin:0;padding:24px}}main{{max-width:680px;margin:auto;background:white;padding:28px;border:1px solid #e1e9df;border-radius:16px}}h1{{font-size:24px}}dl{{display:grid;grid-template-columns:1fr 2fr;gap:12px}}dt{{color:#68796d}}dd{{margin:0;font-weight:600}}li{{margin:8px 0}}small{{color:#69786d;overflow-wrap:anywhere}}@media(max-width:500px){{body{{padding:10px}}main{{padding:18px}}dl{{grid-template-columns:1fr;gap:4px}}dd{{margin-bottom:12px}}}}</style><main><h1>{title}</h1><dl>{rows}</dl><h2>\u0412\u0430\u043a\u0446\u0438\u043d\u0430\u0446\u0438\u0438</h2><ul>{vaccine_rows or '<li>—</li>'}</ul><h2>\u0425\u044d\u0448-\u043e\u0442\u043f\u0435\u0447\u0430\u0442\u043e\u043a \u043f\u0430\u0441\u043f\u043e\u0440\u0442\u0430</h2><small>{data['fingerprint']}</small></main></html>".encode()
        self.send_bytes(200, document, "text/html; charset=utf-8")

    def handle_public_qr(self, token: str):
        if not self.public_passport_data(token):
            self.send_error(404)
            return
        base = (os.environ.get("BOVIID_PUBLIC_URL") or os.environ.get("RENDER_EXTERNAL_URL") or f"{'https' if COOKIE_SECURE else 'http'}://{self.headers.get('Host', 'localhost:8000')}").rstrip("/")
        try:
            import qrcode
            image = qrcode.make(f"{base}/verify/{token}")
            output = BytesIO()
            image.save(output, format="PNG")
        except ImportError:
            self.send_error(503, "QR encoder is unavailable")
            return
        self.send_bytes(200, output.getvalue(), "image/png")

    def send_bytes(self, status: int, body: bytes, content_type: str):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if not self.check_same_origin():
            return
        path = urlparse(self.path).path
        if path == "/api/login":
            self.handle_login()
        elif path == "/api/logout":
            self.handle_logout()
        elif path == "/api/switch-account":
            self.handle_switch_account()
        elif path == "/api/import":
            role = self.demo_role()
            if not role:
                self.send_json(401, {"error": "\u0412\u043e\u0439\u0434\u0438\u0442\u0435 \u0432 \u0441\u0438\u0441\u0442\u0435\u043c\u0443"})
            elif role == ROLE_KEYS["manager"]:
                self.send_json(403, {"error": "\u0420\u0443\u043a\u043e\u0432\u043e\u0434\u0438\u0442\u0435\u043b\u044c \u043c\u043e\u0436\u0435\u0442 \u0442\u043e\u043b\u044c\u043a\u043e \u043f\u0440\u043e\u0441\u043c\u0430\u0442\u0440\u0438\u0432\u0430\u0442\u044c \u0434\u0430\u043d\u043d\u044b\u0435"})
            else:
                self.handle_import()
        elif path == "/api/import/preview":
            role = self.demo_role()
            if not role:
                self.send_json(401, {"error": "Войдите в систему"})
            elif role == ROLE_KEYS["manager"]:
                self.send_json(403, {"error": "Руководитель может только просматривать данные"})
            else:
                self.handle_import_preview()
        elif path == "/api/import/rollback":
            role = self.demo_role()
            if not role:
                self.send_json(401, {"error": "Войдите в систему"})
            elif role == ROLE_KEYS["manager"]:
                self.send_json(403, {"error": "Руководитель может только просматривать данные"})
            elif STORE.rollback_import():
                STORE.clear_links()
                self.send_json(200, client_state(merge_persisted_state(get_import_data() or {})))
            else:
                self.send_json(409, {"error": "Предыдущий импорт отсутствует"})
        elif path == "/api/animals":
            self.handle_create_animal()
        elif re.fullmatch(r"/api/animals/.+/public-link", path):
            self.handle_public_link(unquote(path[len("/api/animals/"):-len("/public-link")].strip("/")))
        elif path == "/api/events":
            self.handle_create_event()
        elif path == "/api/links":
            self.handle_link_record()
        elif path == "/api/task-resolutions":
            self.handle_task_resolution()
        elif path == "/api/exit-check":
            self.handle_exit_check()
        else:
            self.send_json(404, {"error": "Маршрут API не найден"})

    def do_PUT(self):
        if not self.check_same_origin():
            return
        path = urlparse(self.path).path
        date_match = re.fullmatch(r"/api/animals/(.+)/registry-dates", path)
        match = re.fullmatch(r"/api/animals/(.+)", path)
        if date_match:
            self.handle_update_registry_dates(unquote(date_match.group(1)))
        elif match:
            self.handle_update_animal(unquote(match.group(1)))
        elif re.fullmatch(r"/api/records/\d+", path):
            self.handle_update_record(int(path.rsplit("/", 1)[1]))
        else:
            self.send_json(404, {"error": "Маршрут API не найден"})

    def handle_import(self):
        length = self.content_length(MAX_UPLOAD)
        if length is None:
            return
        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in content_type:
            self.send_json(400, {"error": "Выберите файл Excel или CSV"})
            return
        body = self.rfile.read(length)
        # The standard-library email parser handles multipart boundaries and quoted filenames.
        from email import policy
        from email.parser import BytesParser
        envelope = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode() + body
        try:
            message = BytesParser(policy=policy.default).parsebytes(envelope)
            upload = next((part for part in message.iter_parts() if part.get_filename()), None)
            if upload is None:
                raise ValueError("В запросе нет файла")
            filename = Path(upload.get_filename()).name
            payload = upload.get_payload(decode=True) or b""
            if not payload:
                raise ValueError("Файл пустой")
            suffix = Path(filename).suffix.lower()
            if suffix == ".xlsx":
                parsed = parse_xlsx(payload, filename)
            elif suffix == ".csv":
                parsed = parse_csv(payload, filename)
            else:
                self.send_json(415, {"error": "Поддерживаются файлы .xlsx и .csv"})
                return
            mapping_part = next((part for part in message.iter_parts() if part.get_param("name", header="content-disposition") == "mapping"), None)
            mapping = json.loads((mapping_part.get_payload(decode=True) or b"{}").decode("utf-8")) if mapping_part else None
            result = analyze_book(apply_mapping(parsed, mapping))
            canonical_import = json.dumps({"data": result, "mapping": mapping or {}}, ensure_ascii=False,
                                          sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
            digest = hashlib.sha256(canonical_import).hexdigest()
            if STORE.save_import(result, digest):
                STORE.clear_links()
            self.send_json(200, client_state(merge_persisted_state(result)))
        except (ValueError, KeyError, OSError) as exc:
            self.send_json(422, {"error": str(exc) or "Не удалось разобрать файл"})
        except Exception as exc:  # noqa: BLE001 - Malformed workbook errors must not crash the server.
            print(f"[BoviID] Ошибка импорта: {type(exc).__name__}: {exc}")
            self.send_json(500, {"error": "Не удалось обработать книгу. Проверьте формат и повторите импорт."})

    def handle_import_preview(self):
        length = self.content_length(MAX_UPLOAD)
        if length is None:
            return
        content_type = self.headers.get("Content-Type", "")
        if "multipart/form-data" not in content_type:
            self.send_json(400, {"error": "Выберите файл Excel или CSV"})
            return
        from email import policy
        from email.parser import BytesParser
        envelope = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode() + self.rfile.read(length)
        try:
            message = BytesParser(policy=policy.default).parsebytes(envelope)
            upload = next((part for part in message.iter_parts() if part.get_filename()), None)
            if upload is None:
                raise ValueError("В запросе нет файла")
            filename = Path(upload.get_filename()).name
            payload = upload.get_payload(decode=True) or b""
            parsed = parse_xlsx(payload, filename) if Path(filename).suffix.lower() == ".xlsx" else parse_csv(payload, filename)
            mapping_part = next((part for part in message.iter_parts() if part.get_param("name", header="content-disposition") == "mapping"), None)
            mapping = json.loads((mapping_part.get_payload(decode=True) or b"{}").decode("utf-8")) if mapping_part else None
            mode_part = next((part for part in message.iter_parts() if part.get_param("name", header="content-disposition") == "mode"), None)
            mapping_only = mode_part and (mode_part.get_payload(decode=True) or b"").decode("utf-8") == "mapping"
            self.send_json(200, mapping_preview(parsed) if mapping_only else analyze_preview(parsed, mapping))
        except (ValueError, KeyError, OSError) as exc:
            self.send_json(422, {"error": str(exc) or "Не удалось разобрать файл"})

    def send_download(self, status: int, body: bytes, content_type: str, filename: str):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def handle_create_animal(self):
        role = self.demo_role()
        if role not in WRITE_ROLES:
            self.send_json(403, {"error": "Создавать карточки может зоотехник"})
            return
        body = self.read_json()
        if body is None:
            return
        animal, error = validate_animal(body)
        if error:
            self.send_json(422, {"error": error})
            return
        existing = current_animals()
        collisions = [a for a in existing if animal["id"] and a.get("id") == animal["id"]]
        if collisions:
            self.send_json(409, {"error": "Такой инвентарный номер уже есть. Проверьте карточку и ИНЖ."})
            return
        animal["uid"] = "custom:" + uuid.uuid4().hex
        animal.setdefault("history", [])
        audit = STORE.save_animal(animal, role, "create")
        self.send_json(201, {"animal": animal, "audit": audit})

    def handle_update_animal(self, uid: str):
        role = self.demo_role()
        if role not in WRITE_ROLES:
            self.send_json(403, {"error": "Изменять основные сведения может зоотехник"})
            return
        body = self.read_json()
        if body is None:
            return
        animal = next((a for a in current_animals() if a.get("uid") == uid), None)
        if animal is None:
            self.send_json(404, {"error": "Карточка животного не найдена"})
            return
        before = dict(animal)
        merged, error = validate_animal({**animal, **body})
        if error:
            self.send_json(422, {"error": error})
            return
        merged["uid"] = uid
        merged["history"] = before.get("history", [])
        merged["milkRecords"] = before.get("milkRecords", [])
        changes = {k: {"before": before.get(k), "after": merged.get(k)} for k in ("name", "id", "inj", "breed", "group", "status", "mother", "father") if before.get(k) != merged.get(k)}
        audit = STORE.save_animal(merged, role, "update", changes)
        self.send_json(200, {"animal": merged, "audit": audit})

    def handle_update_registry_dates(self, uid: str):
        role = self.demo_role()
        if role != ROLE_KEYS["operator"]:
            self.send_json(403, {"error": "Даты паспорта по этой задаче может уточнить только оператор"})
            return
        body = self.read_json()
        if body is None:
            return
        if not body or set(body) - {"birth", "arrivalDate"}:
            self.send_json(422, {"error": "Передайте только дату рождения и/или дату поступления"})
            return
        imported = get_import_data() or {}
        animal = next((item for item in current_animals(imported) if item.get("uid") == uid), None)
        if not animal:
            self.send_json(404, {"error": "Карточка животного не найдена"})
            return
        finding = next((item for item in imported.get("diagnostics", {}).get("missingRegistryDates", [])
                        if item.get("uid") == uid), None)
        if not finding:
            self.send_json(409, {"error": "Для этого паспорта нет открытой задачи по датам"})
            return
        labels = {"birth": "Дата рождения", "arrivalDate": "Дата поступления"}
        for field, value in body.items():
            parsed = normalize_date(value)
            if parsed["status"] != "ok" or not parsed["value"]:
                self.send_json(422, {"error": f"Укажите корректную дату: {labels[field]}"})
                return
            if parsed["value"] > calendar_date.today().isoformat():
                self.send_json(422, {"error": f"Дата не может быть в будущем: {labels[field]}"})
                return
            animal[field] = parsed["value"]
            animal[field + "Status"] = "ok"
        if any(not animal.get(field) for field in finding.get("fields", [])):
            self.send_json(422, {"error": "Заполните все даты этой задачи или сверьте их с исходным документом"})
            return
        audit = STORE.save_animal(animal, role, "update_registry_dates",
                                  {field: {"after": animal.get(field)} for field in body})
        report = STORE.import_report()
        source_row = int(finding.get("row") or 0)
        if source_row and report.get("batchId"):
            task_key = json.dumps([report["batchId"], "registry", "Реестр", source_row],
                                  ensure_ascii=False, separators=(",", ":"))
            STORE.resolve_task(task_key, report["batchId"], "registry", "Реестр", source_row,
                               "Даты паспорта заполнены оператором", role)
        updated_state = client_state(merge_persisted_state(imported))
        self.send_json(200, {"state": updated_state, "audit": audit,
                             "taskResolutions": STORE.task_resolutions(report.get("batchId"))})

    def handle_create_event(self):
        role = self.demo_role()
        body = self.read_json()
        if body is None:
            return
        kind = str(body.get("type", ""))
        if kind not in ROLE_TYPES.get(role, set()):
            self.send_json(403, {"error": "Для этой записи выберите соответствующую роль"})
            return
        uid = str(body.get("uid", ""))
        animal = next((a for a in current_animals() if a.get("uid") == uid), None)
        if animal is None:
            self.send_json(404, {"error": "Выберите животное из реестра"})
            return
        date = normalize_date(body.get("date"))
        if date["status"] not in ("ok",):
            self.send_json(422, {"error": "Укажите корректную дату события"})
            return
        record = {key: safe_value(body.get(key)) for key in ("diagnosis", "medicine", "dose", "result", "activity", "method", "bull", "ultrasoundDate", "ultrasoundResult", "from", "to", "reason", "weight", "milk", "fat", "protein", "scc", "calfSex", "calfWeight", "calfId", "lactation", "calvingCourse", "act", "exitType", "courseDays", "milkWaitDays", "batch") if body.get(key) not in (None, "")}
        required = {"vet": ("diagnosis", "Диагноз"), "vaccine": ("activity", "Мероприятие"), "insemination": ("bull", "Бык"), "movement": ("to", "Новая группа"), "exit": ("reason", "Причина выбытия"), "milk": ("milk", "Удой"), "calving": ("calfSex", "Пол телёнка")}
        required_field, required_label = required[kind]
        if not record.get(required_field):
            self.send_json(422, {"error": f"Заполните поле «{required_label}»"})
            return
        if kind == "exit" and not body.get("confirmed"):
            self.send_json(409, {"error": "Сначала проверьте паспорт перед выбытием", "needsConfirmation": True, "readiness": self.exit_readiness(animal)})
            return
        record.update({"uid": uid, "type": kind, "date": date["value"], "animalName": animal.get("name", ""), "inventory": animal.get("id", "")})
        for field in ("milk", "fat", "protein", "scc", "weight", "calfWeight", "lactation", "courseDays", "milkWaitDays"):
            if field in record:
                try:
                    record[field] = float(str(record[field]).replace(",", "."))
                except (TypeError, ValueError):
                    self.send_json(422, {"error": f"Поле «{field}» должно быть числом"})
                    return
        item, audit = STORE.create_record(record, role)
        response = {"record": item, "audit": audit}
        if kind == "exit":
            old_status = animal.get("status", "")
            animal["status"] = "выбыла"
            response["animal"] = animal
            response["animalAudit"] = STORE.save_animal(animal, role, "update", {"status": {"before": old_status, "after": "выбыла"}})
        self.send_json(201, response)

    def handle_update_record(self, record_id: int):
        role = self.demo_role()
        body = self.read_json()
        if body is None:
            return
        old = STORE.get_record(record_id)
        if not old:
            self.send_json(404, {"error": "Запись не найдена или загружена только из исходной книги"})
            return
        if old.get("type") not in ROLE_TYPES.get(role, set()):
            self.send_json(403, {"error": "Эту запись может изменить сотрудник соответствующего профиля"})
            return
        date = normalize_date(body.get("date", old.get("date")))
        if date["status"] != "ok":
            self.send_json(422, {"error": "Укажите корректную дату события"})
            return
        allowed = ("diagnosis", "medicine", "dose", "result", "activity", "method", "bull", "ultrasoundDate", "ultrasoundResult", "from", "to", "reason", "weight", "milk", "fat", "protein", "scc", "calfSex", "calfWeight", "calfId", "lactation", "calvingCourse", "act", "exitType", "courseDays", "milkWaitDays", "batch")
        changes = {key: safe_value(body[key]) for key in allowed if key in body}
        changes["date"] = date["value"]
        for field in ("milk", "fat", "protein", "scc", "weight", "calfWeight", "lactation", "courseDays", "milkWaitDays"):
            if field in changes:
                try:
                    changes[field] = float(str(changes[field]).replace(",", "."))
                except (TypeError, ValueError):
                    self.send_json(422, {"error": f"Поле «{field}» должно быть числом"})
                    return
        result = STORE.update_record(record_id, changes, role)
        if not result:
            self.send_json(404, {"error": "Запись уже удалена"})
            return
        record, audit = result
        self.send_json(200, {"record": record, "audit": audit})

    def handle_exit_check(self):
        role = self.demo_role()
        if "exit" not in ROLE_TYPES.get(role, set()):
            self.send_json(403, {"error": "Проверку выбытия может начать зоотехник"})
            return
        body = self.read_json()
        if body is None:
            return
        animal = next((a for a in current_animals() if a.get("uid") == body.get("uid")), None)
        if animal is None:
            self.send_json(404, {"error": "Выберите животное из реестра"})
            return
        self.send_json(200, {"readiness": self.exit_readiness(animal)})

    def exit_readiness(self, animal: dict) -> dict:
        rules_path = ROOT / "data" / "rules.json"
        try:
            rules = json.loads(rules_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            rules = {"vaccinationValidityDays": 365}
        validity_days = max(1, int(rules.get("vaccinationValidityDays", 365)))
        today = calendar_date.today()
        vaccine_dates = []
        for item in animal.get("history", []):
            if item.get("type") != "vaccine" or not item.get("date"):
                continue
            parsed = normalize_date(item.get("date"))
            try:
                vaccine_dates.append(calendar_date.fromisoformat(parsed.get("value", "")))
            except (TypeError, ValueError):
                continue
        last_vaccine = max(vaccine_dates, default=None)
        vaccination_current = bool(last_vaccine and last_vaccine <= today and (today - last_vaccine).days <= validity_days)
        imported = get_import_data() or {}
        incomplete_uids = set(imported.get("diagnostics", {}).get("incompleteAnimals", []))
        batch_id = STORE.import_report().get("batchId")
        resolved = {item["taskKey"] for item in STORE.task_resolutions(batch_id)}
        task_types = {"missingUltrasound": "insemination", "unlinkedMovements": "movement", "unlinkedExits": "exit",
                      "vetAmbiguous": "vet", "milkAnomalies": "milk", "calvesMissingRegistry": "calving"}
        open_tasks = []
        for diagnostic, task_type in task_types.items():
            for item in imported.get("diagnostics", {}).get(diagnostic, []):
                candidates = item.get("candidates") or []
                candidate_match = any((candidate.get("uid") if isinstance(candidate, dict) else candidate) == animal.get("uid") for candidate in candidates)
                same_animal = item.get("uid") == animal.get("uid") or candidate_match or (
                    str(item.get("inventory") or "").removesuffix(".0") == str(animal.get("id") or "").removesuffix(".0") and bool(animal.get("id")))
                key = json.dumps([batch_id or "", task_type, item.get("sheet") or "", int(item.get("row") or 0)], ensure_ascii=False, separators=(",", ":"))
                if same_animal and key not in resolved and not item.get("resolved"):
                    open_tasks.append(item)
        exited = str(animal.get("status") or "").strip().casefold() in {"??????", "?????", "?????????????", "????????????"}
        checks = [
            {"label": "\u0418\u041d\u0416 \u0437\u0430\u043f\u043e\u043b\u043d\u0435\u043d \u0438 \u0440\u0430\u0441\u043f\u043e\u0437\u043d\u0430\u043d", "ok": animal.get("injStatus") in ("valid", "normalized")},
            {"label": "\u0423\u043a\u0430\u0437\u0430\u043d\u0430 \u0434\u0430\u0442\u0430 \u0440\u043e\u0436\u0434\u0435\u043d\u0438\u044f", "ok": animal.get("birthStatus") in ("ok", "review") and bool(animal.get("birth"))},
            {"label": "\u0423\u043a\u0430\u0437\u0430\u043d\u044b \u043c\u0430\u0442\u044c \u0438 \u043e\u0442\u0435\u0446", "ok": bool(animal.get("mother") and animal.get("father"))},
            {"label": f"\u0415\u0441\u0442\u044c \u0432\u0430\u043a\u0446\u0438\u043d\u0430\u0446\u0438\u044f \u0437\u0430 \u043f\u043e\u0441\u043b\u0435\u0434\u043d\u0438\u0435 {validity_days} \u0434\u043d\u0435\u0439", "ok": vaccination_current,
             "detail": last_vaccine.isoformat() if last_vaccine else "\u0414\u0430\u0442\u0430 \u0432\u0430\u043a\u0446\u0438\u043d\u0430\u0446\u0438\u0438 \u043d\u0435 \u043d\u0430\u0439\u0434\u0435\u043d\u0430"},
            {"label": "\u041d\u0435\u0442 \u043e\u0442\u043a\u0440\u044b\u0442\u044b\u0445 \u0437\u0430\u0434\u0430\u0447 \u043f\u043e \u0436\u0438\u0432\u043e\u0442\u043d\u043e\u043c\u0443", "ok": not open_tasks, "count": len(open_tasks)},
            {"label": "\u0418\u0441\u0442\u043e\u0440\u0438\u044f \u043f\u0430\u0441\u043f\u043e\u0440\u0442\u0430 \u043f\u043e\u043b\u043d\u0430 \u043f\u043e \u043f\u0440\u043e\u0432\u0435\u0440\u0435\u043d\u043d\u044b\u043c \u043f\u043e\u043b\u044f\u043c", "ok": bool(animal.get("history")) and animal.get("uid") not in incomplete_uids},
            {"label": "\u0416\u0438\u0432\u043e\u0442\u043d\u043e\u0435 \u0447\u0438\u0441\u043b\u0438\u0442\u0441\u044f \u0432 \u0441\u0442\u0430\u0434\u0435", "ok": not exited},
        ]
        return {"animal": animal.get("name") or animal.get("id"), "checks": checks, "ready": all(x["ok"] for x in checks),
                "requiresConfirmation": True, "ruleNote": rules.get("note", "")}

    def handle_link_record(self):
        role = self.demo_role()
        if role not in ("Зоотехник", "Ветеринар"):
            self.send_json(403, {"error": "Связывать записи с паспортом может зоотехник или ветеринар"})
            return
        body = self.read_json()
        if body is None:
            return
        sheet, source_row, uid = str(body.get("sheet", "")), body.get("row"), str(body.get("uid", ""))
        imported = get_import_data()
        diagnostic_rows = imported.get("diagnostics", {}).get("vetAmbiguous", []) if imported else []
        match = next((x for x in diagnostic_rows if str(x.get("row")) == str(source_row) and x.get("sheet") == sheet), None)
        if not match or uid not in {x.get("uid") for x in match.get("candidates", [])}:
            self.send_json(422, {"error": "Выберите одного из предложенных кандидатов для этой записи"})
            return
        audit = STORE.save_link(sheet, int(source_row), uid, role)
        self.send_json(200, {"state": client_state(merge_persisted_state(imported)), "audit": audit})

    def cookie_value(self, name: str) -> str:
        cookie = self.headers.get("Cookie", "")
        for part in cookie.split(";"):
            key, separator, value = part.strip().partition("=")
            if separator and key == name:
                return value
        return ""

    def current_user(self):
        token = self.cookie_value("boviid_session")
        if not token:
            return None
        return STORE.session_user(session_hash(token))

    def user_view(self, user) -> dict:
        return {"username": user.username, "displayName": user.display_name, "role": ROLE_KEYS.get(user.role, "")}

    def handle_login(self):
        if not DEMO_MODE:
            self.send_json(403, {"error": "Демо-вход отключён"})
            return
        client = self.client_address[0]
        if os.environ.get("RENDER"):
            forwarded = self.headers.get("X-Forwarded-For", "").split(",", 1)[0].strip()
            if forwarded:
                client = forwarded
        now = time.monotonic()
        with LOGIN_FAILURE_LOCK:
            failures = LOGIN_FAILURES[client]
            while failures and now - failures[0] > LOGIN_WINDOW_SECONDS:
                failures.popleft()
            if len(failures) >= LOGIN_FAILURE_LIMIT:
                self.send_json(429, {"error": "Слишком много попыток входа. Повторите через 10 минут."})
                return
        body = self.read_json()
        if body is None:
            return
        user = STORE.demo_user(str(body.get("username", "")).strip())
        if not user or not password_matches(str(body.get("password", "")), user.password_hash):
            with LOGIN_FAILURE_LOCK:
                LOGIN_FAILURES[client].append(now)
            self.send_json(401, {"error": "\u041d\u0435\u0432\u0435\u0440\u043d\u044b\u0439 \u043b\u043e\u0433\u0438\u043d \u0438\u043b\u0438 \u043f\u0430\u0440\u043e\u043b\u044c"})
            return
        with LOGIN_FAILURE_LOCK:
            LOGIN_FAILURES.pop(client, None)
        token = secrets.token_urlsafe(32)
        token_hash = session_hash(token)
        STORE.create_session(user.id, token_hash, __import__("datetime").datetime.now(__import__("datetime").timezone.utc) + timedelta(seconds=SESSION_SECONDS))
        self.send_json(200, self.user_view(user), cookie=session_cookie(token, SESSION_SECONDS))

    def check_same_origin(self) -> bool:
        """Reject browser writes initiated by a different origin."""
        if self.headers.get("Sec-Fetch-Site", "").casefold() == "cross-site":
            self.send_json(403, {"error": "Запрос с другого сайта заблокирован."})
            return False
        origin = self.headers.get("Origin")
        if origin:
            from urllib.parse import urlsplit
            if urlsplit(origin).netloc.casefold() != self.headers.get("Host", "").casefold():
                self.send_json(403, {"error": "Источник запроса не совпадает с BoviID."})
                return False
        return True

    def handle_switch_account(self):
        if not DEMO_MODE:
            self.send_json(403, {"error": "\u0421\u043c\u0435\u043d\u0430 \u0434\u0435\u043c\u043e-\u0430\u043a\u043a\u0430\u0443\u043d\u0442\u0430 \u043e\u0442\u043a\u043b\u044e\u0447\u0435\u043d\u0430"})
            return
        old_token = self.cookie_value("boviid_session")
        old_hash = session_hash(old_token) if old_token else ""
        current = STORE.session_user(old_hash) if old_hash else None
        if not current:
            self.send_json(401, {"error": "\u0412\u043e\u0439\u0434\u0438\u0442\u0435 \u0432 \u0441\u0438\u0441\u0442\u0435\u043c\u0443"})
            return
        body = self.read_json()
        if body is None:
            return
        user = STORE.demo_user(str(body.get("username", "")).strip())
        if not user or user.username not in {item["username"] for item in DEMO_ACCOUNTS}:
            self.send_json(422, {"error": "\u0412\u044b\u0431\u0435\u0440\u0438\u0442\u0435 \u043e\u0434\u0438\u043d \u0438\u0437 \u0447\u0435\u0442\u044b\u0440\u0451\u0445 \u0434\u0435\u043c\u043e-\u043f\u0440\u043e\u0444\u0438\u043b\u0435\u0439"})
            return
        token = secrets.token_urlsafe(32)
        token_hash = session_hash(token)
        expires_at = datetime.now(UTC) + timedelta(seconds=SESSION_SECONDS)
        if not STORE.replace_session(old_hash, user.id, token_hash, expires_at):
            self.send_json(401, {"error": "\u0421\u0435\u0441\u0441\u0438\u044f \u0437\u0430\u0432\u0435\u0440\u0448\u0438\u043b\u0430\u0441\u044c. \u0412\u043e\u0439\u0434\u0438\u0442\u0435 \u0441\u043d\u043e\u0432\u0430"})
            return
        self.send_json(200, self.user_view(user), cookie=session_cookie(token, SESSION_SECONDS))

    def handle_logout(self):
        token = self.cookie_value("boviid_session")
        if token:
            STORE.revoke_session(session_hash(token))
        self.send_json(200, {"ok": True}, cookie=session_cookie("", 0))

    def handle_task_resolution(self):
        role = self.demo_role()
        if not role:
            self.send_json(401, {"error": "\u0412\u043e\u0439\u0434\u0438\u0442\u0435 \u0432 \u0441\u0438\u0441\u0442\u0435\u043c\u0443"})
            return
        permissions = {"insemination": ROLE_KEYS["zootech"], "movement": ROLE_KEYS["zootech"],
                       "exit": ROLE_KEYS["zootech"], "vet": ROLE_KEYS["vet"],
                       "milk": ROLE_KEYS["operator"], "calving": ROLE_KEYS["operator"]}
        body = self.read_json()
        if body is None:
            return
        task_type, sheet, row = body.get("type"), body.get("sheet"), body.get("row")
        if not isinstance(task_type, str) or task_type not in permissions:
            self.send_json(422, {"error": "\u041d\u0435\u0438\u0437\u0432\u0435\u0441\u0442\u043d\u044b\u0439 \u0442\u0438\u043f \u0437\u0430\u0434\u0430\u0447\u0438"})
            return
        if role != permissions[task_type]:
            self.send_json(403, {"error": "\u0417\u0430\u043a\u0440\u044b\u0442\u044c \u044d\u0442\u0443 \u0437\u0430\u0434\u0430\u0447\u0443 \u043c\u043e\u0436\u0435\u0442 \u0442\u043e\u043b\u044c\u043a\u043e \u043e\u0442\u0432\u0435\u0442\u0441\u0442\u0432\u0435\u043d\u043d\u044b\u0439 \u0441\u043f\u0435\u0446\u0438\u0430\u043b\u0438\u0441\u0442"})
            return
        if not isinstance(sheet, str) or not 1 <= len(sheet) <= 120 or not isinstance(row, int) or isinstance(row, bool) or row < 1:
            self.send_json(422, {"error": "\u041b\u0438\u0441\u0442 \u0438 \u0441\u0442\u0440\u043e\u043a\u0430 \u0438\u0441\u0445\u043e\u0434\u043d\u043e\u0433\u043e \u0444\u0430\u0439\u043b\u0430 \u043d\u0435\u043a\u043e\u0440\u0440\u0435\u043a\u0442\u043d\u044b"})
            return
        report = STORE.import_report()
        batch_id = report.get("batchId")
        imported = get_import_data() or {}
        diagnostics = imported.get("diagnostics", {})
        diagnostic_key = {"insemination": "missingUltrasound", "movement": "unlinkedMovements",
                          "exit": "unlinkedExits", "vet": "vetAmbiguous",
                          "milk": "milkAnomalies", "calving": "calvesMissingRegistry"}[task_type]
        candidates = diagnostics.get(diagnostic_key, [])
        if task_type == "vet":
            candidates = [item for item in candidates if not item.get("resolved")]
        if not batch_id or not any(item.get("sheet") == sheet and item.get("row") == row for item in candidates):
            self.send_json(409, {"error": "\u0417\u0430\u0434\u0430\u0447\u0430 \u0443\u0436\u0435 \u043d\u0435 \u0430\u043a\u0442\u0443\u0430\u043b\u044c\u043d\u0430. \u041e\u0431\u043d\u043e\u0432\u0438\u0442\u0435 \u0441\u043f\u0438\u0441\u043e\u043a."})
            return
        task_key = json.dumps([batch_id, task_type, sheet, row], ensure_ascii=False, separators=(",", ":"))
        note = body.get("note", "")
        if not isinstance(note, str):
            self.send_json(422, {"error": "\u041f\u0440\u0438\u043c\u0435\u0447\u0430\u043d\u0438\u0435 \u0434\u043e\u043b\u0436\u043d\u043e \u0431\u044b\u0442\u044c \u0442\u0435\u043a\u0441\u0442\u043e\u043c"})
            return
        resolution = STORE.resolve_task(task_key, batch_id, task_type, sheet, row, note.strip()[:500], role)
        self.send_json(200, {"resolution": resolution, "taskResolutions": STORE.task_resolutions(batch_id), "audit": STORE.audit()})

    def demo_role(self) -> str:
        user = self.current_user()
        return ROLE_KEYS.get(user.role, "") if user else ""

    def content_length(self, limit: int) -> int | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_json(400, {"error": "Некорректный размер запроса"})
            return None
        if length <= 0:
            self.send_json(400, {"error": "Пустой запрос"})
            return None
        if length > limit:
            self.send_json(413, {"error": f"Размер файла превышает лимит {limit // (1024*1024)} МБ"})
            return None
        return length

    def read_json(self) -> dict | None:
        length = self.content_length(MAX_JSON)
        if length is None:
            return None
        try:
            value = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(value, dict):
                raise TypeError
            return value
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError):
            self.send_json(400, {"error": "Некорректный JSON"})
            return None

    def send_json(self, status: int, payload: dict, cookie: str | None = None):
        encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        compressed = "gzip" in self.headers.get("Accept-Encoding", "").casefold() and len(encoded) >= 512
        if compressed:
            encoded = gzip.compress(encoded, compresslevel=6, mtime=0)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.send_header("Vary", "Accept-Encoding")
        if compressed:
            self.send_header("Content-Encoding", "gzip")
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.end_headers()
        self.wfile.write(encoded)

    def send_index_html(self):
        page = (ROOT / "index.html").read_text(encoding="utf-8")
        for filename, placeholder in (("app.js", "__APP_HASH__"), ("styles.css", "__STYLES_HASH__")):
            digest = hashlib.sha256((ROOT / filename).read_bytes()).hexdigest()[:16]
            page = page.replace(placeholder, digest)
        body = page.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cache_control = "no-store"
        self.end_headers()
        self.wfile.write(body)


def safe_value(value):
    if isinstance(value, (dict, list)):
        return ""
    return str(value).strip()[:2000]


def validate_animal(value: dict) -> tuple[dict, str | None]:
    animal = {key: safe_value(value.get(key, "")) for key in ("id", "injOriginal", "name", "sex", "breed", "breedOriginal", "birth", "birthOriginal", "arrivalDate", "arrivalDateOriginal", "mother", "father", "origin", "group", "groupOriginal", "status", "note")}
    animal["id"] = animal["id"].removesuffix(".0")
    animal["name"] = animal["name"][:100]
    if not animal["id"]:
        return {}, "Укажите инвентарный номер"
    if len(animal["id"]) > 40:
        return {}, "Инвентарный номер слишком длинный"
    if not animal["name"]:
        return {}, "Укажите кличку животного"
    inj, inj_status = canonical_inj(animal["injOriginal"] or value.get("inj", ""))
    animal["inj"] = inj
    animal["injStatus"] = inj_status
    date = normalize_date(animal["birth"])
    if animal["birth"] and date["status"] not in ("ok", "review"):
        return {}, "Проверьте дату рождения"
    if date["value"]:
        animal["birth"] = date["value"]
    animal["birthStatus"] = date["status"]
    arrival = normalize_date(animal["arrivalDate"])
    if animal["arrivalDate"] and arrival["status"] not in ("ok", "review"):
        return {}, "Проверьте дату поступления"
    animal["arrivalDate"] = arrival["value"] or ""
    animal["arrivalDateStatus"] = arrival["status"]
    animal["uid"] = str(value.get("uid") or "")
    animal["history"] = value.get("history", []) if isinstance(value.get("history", []), list) else []
    animal["milkRecords"] = value.get("milkRecords", []) if isinstance(value.get("milkRecords", []), list) else []
    for key in ("milk", "fat", "protein", "scc", "avgMilk"):
        try:
            animal[key] = float(value.get(key) or 0)
        except (ValueError, TypeError):
            animal[key] = 0
    return animal, None


def current_animals(imported: dict | None = None) -> list[dict]:
    if imported is None:
        imported = get_import_data()
    base = list(imported.get("animals", [])) if imported else []
    overrides = STORE.animal_overrides()
    found = {a.get("uid") for a in base}
    merged = [{**a, "history": list(a.get("history", [])),
               "milkRecords": list(a.get("milkRecords", [])), **overrides[a["uid"]]}
              if a.get("uid") in overrides else {**a, "history": list(a.get("history", [])),
                                                   "milkRecords": list(a.get("milkRecords", []))}
              for a in base]
    merged.extend(a for uid, a in overrides.items() if uid not in found)
    return merged


def rank_vet_candidates(item: dict, source: dict, animals_by_uid: dict[str, dict]) -> dict:
    """Rank ambiguous links using only source facts; never select a passport automatically."""
    parsed_date = normalize_date(source.get("Дата", source.get("date", "")))
    event_date = parsed_date.get("value") or ""
    source_group = next((str(value).strip() for key, value in source.items()
                         if "group" in str(key).casefold() or "групп" in str(key).casefold()), "")
    source_inventory = next((str(value).strip().removesuffix(".0") for key, value in source.items()
                             if "inventory" in str(key).casefold() or "инв" in str(key).casefold()), "")
    ranked = []
    for candidate in item.get("candidates", []):
        animal = animals_by_uid.get(candidate.get("uid")) or {}
        score = 0
        reasons = []
        birth_date = str(animal.get("birth") or "")
        if event_date and birth_date:
            if birth_date <= event_date:
                score += 1
                reasons.append("родилась до даты ветзаписи")
            else:
                score -= 4
                reasons.append("дата ветзаписи раньше рождения")
        if source_group and animal.get("group"):
            if source_group.casefold() == str(animal["group"]).strip().casefold():
                score += 2
                reasons.append("совпадает группа")
            else:
                reasons.append("группа не совпадает")
        if source_inventory and animal.get("id"):
            if source_inventory == str(animal["id"]).removesuffix(".0"):
                score += 4
                reasons.append("совпадает инвентарный номер")
            else:
                reasons.append("инвентарный номер не совпадает")
        ranked.append({**candidate, "score": score, "reasons": reasons})
    ranked.sort(key=lambda value: (-value["score"], str(value.get("uid", ""))))
    clear_lead = bool(ranked and (len(ranked) == 1 or ranked[0]["score"] > ranked[1]["score"]))
    if clear_lead and ranked[0]["score"] >= 3:
        label = "высокая"
    elif clear_lead and ranked[0]["score"] > 0:
        label = "средняя"
    else:
        label = "низкая"
    for index, candidate in enumerate(ranked):
        candidate["confidence"] = label if index == 0 and clear_lead else "низкая"
        candidate["recommended"] = index == 0 and clear_lead and label != "низкая"
        candidate["confidenceReason"] = ", ".join(candidate["reasons"]) or "недостаточно различающих сведений в исходной строке"
    return {**item, "candidates": ranked,
            "recommendedUid": ranked[0]["uid"] if clear_lead and label != "низкая" else None,
            "recommendationConfidence": label,
            "recommendationReason": ranked[0]["confidenceReason"] if ranked else "кандидаты не найдены"}


def merge_persisted_state(imported: dict) -> dict:
    animals = current_animals(imported)
    links = STORE.links()
    diagnostics = {**imported.get("diagnostics", {}),
                   "summary": dict(imported.get("diagnostics", {}).get("summary", {}))}
    resolved_rows = []
    unresolved_rows = []
    animal_by_uid = {a.get("uid"): a for a in animals}
    vet_rows = {str(r.get("_row")): r for r in imported.get("sheets", {}).get("Ветжурнал", {}).get("rows", [])}
    for item in diagnostics.get("vetAmbiguous", []):
        resolved_uid = links.get(f"{item.get('sheet')}:{item.get('row')}")
        target = animal_by_uid.get(resolved_uid)
        source = vet_rows.get(str(item.get("row")))
        if not source:
            unresolved_rows.append(item)
            continue
        item = rank_vet_candidates(item, source, animal_by_uid)
        if not target:
            unresolved_rows.append(item)
            continue
        date = normalize_date(source.get("Дата"))
        event = {"type": "vet", "date": date["value"] or str(source.get("Дата") or ""), "diagnosis": str(source.get("Диагноз") or ""), "medicine": str(source.get("Препарат") or ""), "dose": str(source.get("Доза") or ""), "courseDays": source.get("Курс, дн."), "milkWaitDays": source.get("Ожидание по молоку, дн."), "veterinarian": str(source.get("Ветврач") or ""), "row": source.get("_row"), "manuallyLinked": True}
        if not any(x.get("type") == "vet" and x.get("row") == event["row"] for x in target.get("history", [])):
            target.setdefault("history", []).append(event)
        resolved_rows.append({**item, "resolvedUid": resolved_uid, "resolved": True})
    record_map = STORE.records()
    for animal in animals:
        extra = record_map.get(animal.get("uid", ""), [])
        if extra:
            animal["history"] = [*animal.get("history", []), *extra]
            animal["history"].sort(key=lambda x: (x.get("date") or "", x.get("row") or x.get("recordId") or 0))
    diagnostics = {**diagnostics, "vetAmbiguous": resolved_rows + unresolved_rows}
    diagnostics.setdefault("summary", {})["ambiguousVetLinks"] = len(unresolved_rows)
    diagnostics["summary"]["resolvedVetLinks"] = len(resolved_rows)
    diagnostics["summary"]["unresolvedVetLinks"] = len(unresolved_rows)
    date_gaps = []
    for animal in animals:
        fields = [field for field in ("birth", "arrivalDate") if not animal.get(field)]
        if fields:
            date_gaps.append({"uid": animal.get("uid"), "sheet": "Реестр", "row": animal.get("sourceRow"),
                              "inventory": animal.get("id"), "name": animal.get("name"), "fields": fields,
                              "type": "missing_registry_dates"})
    diagnostics["missingRegistryDates"] = date_gaps
    diagnostics.setdefault("summary", {})["missingRegistryDates"] = len(date_gaps)
    active = [a for a in animals if str(a.get("status") or "").strip().casefold() == "в стаде"]
    groups = {}
    for animal in active:
        group = str(animal.get("group") or "Без группы").strip() or "Без группы"
        groups[group] = groups.get(group, 0) + 1
    complete = sum(bool(a.get("inj") and a.get("birth") and a.get("breed") and a.get("history")) for a in animals)
    import_report = STORE.import_report()
    return {**imported, "imported": bool(imported.get("sheets")), "animals": animals, "records": record_map, "audit": STORE.audit(), "diagnostics": diagnostics, "importReport": import_report, "taskResolutions": STORE.task_resolutions(import_report.get("batchId")),
            "summary": {"animalsTotal": len(animals), "activeHerd": len(active), "groups": groups, "completePassports": complete,
                        "incompletePassports": len(animals) - complete, "passportCompletenessPercent": round(complete / len(animals) * 100) if animals else 0}}


def latest_event_date(value: dict) -> calendar_date | None:
    """Return the newest dated record, excluding static registry birth dates."""
    dates: list[calendar_date] = []

    def add(raw: object) -> None:
        parsed = normalize_date(raw)
        try:
            dates.append(calendar_date.fromisoformat(parsed.get("value") or ""))
        except (AttributeError, TypeError, ValueError):
            return

    for animal in value.get("animals", []):
        for event in animal.get("history", []) or []:
            add(event.get("date"))
        for record in animal.get("milkRecords", []) or []:
            add(record.get("date"))
    for name, sheet in (value.get("sheets", {}) or {}).items():
        if str(name).strip().casefold() in {"реестр", "быки"}:
            continue
        for row in (sheet or {}).get("rows", []) or []:
            for key, raw in row.items():
                header = str(key).strip().casefold()
                if "дат" in header or "date" in header:
                    add(raw)
    return max(dates, default=None)


def data_reference_date(value: dict, today: calendar_date | None = None) -> calendar_date:
    """Anchor stale-data calculations to the last recorded event."""
    current = today or calendar_date.today()
    latest = latest_event_date(value)
    return latest if latest and (current - latest).days > 30 else current


def build_event_calendar(value: dict, rules: dict | None = None) -> list[dict]:
    rules = rules or {}
    today = data_reference_date(value)
    horizon = today + timedelta(days=30)
    start_days = max(1, int(rules.get("ultrasoundWindowStartDays", 30)))
    end_days = max(start_days, int(rules.get("ultrasoundWindowEndDays", 35)))
    calving_days = max(1, int(rules.get("expectedCalvingDays", 280)))
    dry_off_days = max(1, int(rules.get("dryOffDaysBeforeCalving", 60)))
    events = []
    for animal in value.get("animals", []):
        history = animal.get("history", []) or []
        calvings = [str(item.get("date") or "") for item in history if item.get("type") == "calving"]
        for insemination in history:
            if insemination.get("type") != "insemination":
                continue
            raw_date = normalize_date(insemination.get("date"))
            try:
                inseminated = calendar_date.fromisoformat(raw_date.get("value", ""))
            except (TypeError, ValueError):
                continue
            result = str(insemination.get("ultrasoundResult") or "").casefold()
            if not insemination.get("ultrasoundDate") or not result:
                due = inseminated + timedelta(days=start_days)
                if today <= due <= horizon:
                    events.append({"uid": animal.get("uid"), "animal": animal.get("name") or animal.get("id"),
                                   "date": due.isoformat(), "type": "ultrasound", "calculated": True,
                                   "title": "Окно проверки УЗИ открывается",
                                   "detail": f"Расчётное окно: {due.isoformat()} — {(inseminated + timedelta(days=end_days)).isoformat()}",
                                   "sourceDate": inseminated.isoformat()})
                continue
            is_pregnant = any(term in result for term in ("стель", "берем", "preg"))
            if not is_pregnant:
                continue
            expected = inseminated + timedelta(days=calving_days)
            exists = any(calving >= inseminated.isoformat() for calving in calvings)
            if exists:
                continue
            if today <= expected <= horizon:
                events.append({"uid": animal.get("uid"), "animal": animal.get("name") or animal.get("id"),
                               "date": expected.isoformat(), "type": "calving", "calculated": True,
                               "title": "Ожидаемый отёл", "detail": f"Расчёт: {calving_days} дней после осеменения",
                               "sourceDate": inseminated.isoformat()})
            dry_off = expected - timedelta(days=dry_off_days)
            if today <= dry_off <= horizon:
                events.append({"uid": animal.get("uid"), "animal": animal.get("name") or animal.get("id"),
                               "date": dry_off.isoformat(), "type": "dry_off", "calculated": True,
                               "title": "Плановый запуск", "detail": f"Расчёт: за {dry_off_days} дней до ожидаемого отёла",
                               "sourceDate": inseminated.isoformat()})
    return sorted(events, key=lambda item: (item["date"], item["type"], item["uid"] or ""))


def client_state(value: dict) -> dict:
    """Keep the initial browser payload small; full animal timelines load on demand."""
    data = value
    try:
        rules = json.loads((ROOT / "data" / "rules.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        rules = {}
    last_event = latest_event_date(data)
    data["referenceDate"] = data_reference_date(data).isoformat()
    data["lastEventDate"] = last_event.isoformat() if last_event else None
    data["calendar"] = build_event_calendar(data, rules)
    milk_by_date: dict[str, list[dict]] = {}
    for animal in data.get("animals", []):
        history = animal.pop("history", []) or []
        milk_records = animal.pop("milkRecords", []) or []
        animal["historyCount"] = len(history)
        animal["historyLoaded"] = False
        for row in milk_records:
            date = str(row.get("date") or "")
            amount = row.get("milk")
            if not date or not isinstance(amount, (int, float)) or amount <= 0 or amount >= 80 or row.get("anomaly"):
                continue
            milk_by_date.setdefault(date, []).append(row)
    data["milkTrend"] = [{"date": date, **{key: round(sum(float(x[key]) for x in rows if isinstance(x.get(key), (int, float))) / max(1, sum(isinstance(x.get(key), (int, float)) for x in rows)), 2) for key in ("milk", "fat", "protein")}}
                         for date, rows in sorted(milk_by_date.items())]
    sheets = data.get("sheets", {})
    data["sheets"] = {name: {"headers": sheet.get("headers", []), "rows": []} for name, sheet in sheets.items()}
    diagnostics = data.get("diagnostics", {})
    for key, rows in list(diagnostics.items()):
        if isinstance(rows, list) and key not in {"summary", "missingRegistryDates"} and len(rows) > 1000:
            diagnostics.setdefault("resultCounts", {})[key] = len(rows)
            diagnostics[key] = rows[:1000]
    return data


def main():
    if ENVIRONMENT == "production" and (not os.environ.get("BOVIID_SECRET_KEY") or len(SECRET_KEY) < 32):
        raise SystemExit("BOVIID_SECRET_KEY must be set to at least 32 characters in production")
    if DEMO_MODE:
        seed_demo_accounts(STORE)
    seed_sample_if_empty()
    host = os.environ.get("BOVIID_HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"BoviID is running at http://{host}:{port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nBoviID stopped.")
    finally:
        server.server_close()


def seed_sample_if_empty():
    global FULL_DEMO_CACHE, FULL_DEMO_CONTENT_HASH
    existing = STORE.get_import()
    full_sample_path = ROOT / "data" / "sample" / "full_workbook.json.gz"
    use_full_sample = ENVIRONMENT == "production" and full_sample_path.exists()
    if existing and (not use_full_sample or not existing.get("isDemo")):
        return False
    sample_path = full_sample_path if use_full_sample else ROOT / "data" / "sample" / "workbook.json"
    if not sample_path.exists():
        print("BoviID sample data is missing; import an Excel workbook to continue.")
        return False
    if sample_path.suffix == ".gz":
        with gzip.open(sample_path, "rt", encoding="utf-8") as stream:
            book = json.load(stream)
    else:
        with sample_path.open("r", encoding="utf-8") as stream:
            book = json.load(stream)
    result = analyze_book(book)
    result["isDemo"] = True
    result["fileName"] = book.get("fileName", "Обезличенная демонстрационная выборка")
    content_hash = hashlib.sha256(sample_path.read_bytes()).hexdigest()
    if use_full_sample:
        # The bundled, read-only demo workbook is the canonical source. Keep
        # timelines and raw rows in memory from the compressed artifact; persist
        # only the searchable registry/index and a tiny import snapshot. This
        # avoids duplicating ~76k events and source rows in Render's small disk.
        compact = {**result,
                   "animals": [{**animal, "history": [], "milkRecords": []}
                               for animal in result.get("animals", [])],
                   "sheets": {name: {"headers": sheet.get("headers", []), "rows": []}
                              for name, sheet in result.get("sheets", {}).items()},
                   "diagnostics": {"summary": result.get("diagnostics", {}).get("summary", {}),
                                   "sheets": result.get("diagnostics", {}).get("sheets", {})}}
        created = STORE.save_import(compact, content_hash)
        FULL_DEMO_CACHE = result
        FULL_DEMO_CONTENT_HASH = content_hash
    else:
        created = STORE.save_import(result, content_hash)
    if created:
        print(f"Loaded {'full' if use_full_sample else 'anonymized'} demo sample: {len(result.get('animals', []))} animals.")
    return created


def get_import_data() -> dict | None:
    """Return the active import, using the bundled full demo as its canonical source."""
    global IMPORT_CACHE, IMPORT_CACHE_CONTENT_HASH
    active_hash = STORE.import_report().get("contentHash")
    if FULL_DEMO_CACHE is not None and active_hash == FULL_DEMO_CONTENT_HASH:
        return dict(FULL_DEMO_CACHE)
    if IMPORT_CACHE is not None and active_hash == IMPORT_CACHE_CONTENT_HASH:
        return dict(IMPORT_CACHE)
    IMPORT_CACHE = STORE.get_import()
    IMPORT_CACHE_CONTENT_HASH = active_hash
    return dict(IMPORT_CACHE) if IMPORT_CACHE is not None else None


if __name__ == "__main__":
    main()
