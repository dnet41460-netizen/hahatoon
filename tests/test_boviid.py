import gzip
import hashlib
import http.client
import json
import os
import re
import tempfile
import threading
import unittest
import uuid
import zipfile
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch
from urllib.parse import quote

import pandas as pd

import domain
import import_tools
import server
import storage
from db_models import AnimalEntity, AuditEntry
from demo_data import demo_result
from reproduction import (
    fit_wood_curve,
    lactation_deviation,
    reproduction_analytics,
    split_lactations,
)
from scripts.reconcile_workbook import compare_counts, reference_counts
from storage import Store

ROLE_USERS = {server.ROLE_KEYS[key]: key for key in ("zootech", "vet", "operator", "manager")}


class DateReferenceTests(unittest.TestCase):
    def test_stale_data_uses_latest_event_but_recent_data_uses_today(self):
        stale = {"animals": [{"history": [{"date": "2026-10-15"}]}]}
        self.assertEqual(server.data_reference_date(stale, date(2026, 11, 30)), date(2026, 10, 15))
        recent = {"animals": [{"history": [{"date": "2026-11-10"}]}]}
        self.assertEqual(server.data_reference_date(recent, date(2026, 11, 30)), date(2026, 11, 30))

    def test_registry_birth_dates_do_not_anchor_activity(self):
        data = {"sheets": {"\u0440\u0435\u0435\u0441\u0442\u0440": {"rows": [{"\u0414\u0430\u0442\u0430 \u0440\u043e\u0436\u0434\u0435\u043d\u0438\u044f": "2020-01-01"}]}}}
        self.assertIsNone(server.latest_event_date(data))


class ReferenceReconciliationTests(unittest.TestCase):
    def test_pandas_reference_counts_and_difference_report(self):
        registry = pd.DataFrame([
            [11, "KZT 123 456 789", "Thea", None, None, "2020-01-01", None,
             None, None, None, None, None, "В стаде"],
            [11, "bad-tag", "Zenzi", None, None, "2020-02-01", None,
             None, None, None, None, None, "В стаде"],
            [12, None, "Calf", None, None, "2021-01-01", None,
             None, None, None, None, None, "Выбыла"],
            [None] * 13,
        ])
        inseminations = pd.DataFrame([
            [None] * 6 + ["2020-01-01", ""],
            [None] * 6 + ["", "Стельная"],
            [None] * 8,
        ])
        reference = reference_counts(registry, inseminations)
        self.assertEqual(reference, {"animals": 3, "activeAnimals": 2, "injReview": 2,
                                     "inventoryCollisions": 1, "missingUltrasound": 2})
        self.assertEqual(compare_counts(reference, reference), {})
        self.assertEqual(compare_counts(reference, {**reference, "animals": 4}),
                         {"animals": {"pandas": 3, "application": 4}})


class DemoModeSecurityTests(unittest.TestCase):
    def test_demo_mode_defaults_on_only_outside_production(self):
        self.assertTrue(server.demo_mode_enabled("development", None))
        self.assertFalse(server.demo_mode_enabled("production", None))
        self.assertFalse(server.demo_mode_enabled("production", "0"))
        self.assertTrue(server.demo_mode_enabled("production", "1"))


class StorageUrlTests(unittest.TestCase):
    def test_render_demo_uses_ephemeral_sqlite_even_with_postgres_url(self):
        with patch.dict(os.environ, {
            "RENDER": "true",
            "BOVIID_DEMO": "1",
            "BOVIID_DATABASE_URL": "postgresql://unavailable.invalid/boviid",
        }):
            self.assertEqual(storage._default_database(), Path("/tmp/boviid.sqlite3"))

    def test_store_accepts_sqlalchemy_url_string(self):
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "url.sqlite3"
            with patch.dict(os.environ, {"BOVIID_DATABASE_URL": "postgresql+psycopg://unavailable.invalid/boviid"}):
                store = Store(f"sqlite:///{database_path.as_posix()}")
            try:
                self.assertEqual(store.engine.dialect.name, "sqlite")
                with store.engine.connect() as connection:
                    self.assertIn("demo_users", store.engine.dialect.get_table_names(connection))
            finally:
                store.close()


class ReproductionTests(unittest.TestCase):
    def test_reproduction_metrics_are_derived_from_calvings_and_ultrasound(self):
        animal = {"uid": "cow-1", "name": "Cow", "id": "1", "status": "\u0412 \u0441\u0442\u0430\u0434\u0435", "group": "\u0420\u0430\u0437\u0434\u043e\u0439", "history": [
            {"type": "calving", "date": "2022-10-01"},
            {"type": "insemination", "date": "2022-10-31", "ultrasoundDate": "2022-11-20", "ultrasoundResult": "not pregnant"},
            {"type": "insemination", "date": "2022-11-30", "ultrasoundDate": "2022-12-20", "ultrasoundResult": "стельная"},
            {"type": "calving", "date": "2023-08-01"},
        ]}
        result = reproduction_analytics([animal], date(2024, 1, 1), None, 90)
        self.assertEqual(result["daysToFirstService"], 30)
        self.assertEqual(result["servicePeriodDays"], 60)
        self.assertEqual(result["inseminationIndex"], 2)
        self.assertEqual(result["intercalvingDays"], 304)
        self.assertEqual(result["pregnancyRate"], 100)
        self.assertEqual(result["alerts"][0]["uid"], "cow-1")

    def test_service_alerts_only_include_eligible_active_groups(self):
        history = [{"type": "calving", "date": "2023-01-01"}]
        animals = [
            {"uid": "eligible", "status": "\u0412 \u0441\u0442\u0430\u0434\u0435", "group": "\u0420\u0430\u0437\u0434\u043e\u0439", "history": history},
            {"uid": "departed", "status": "\u0412\u044b\u0431\u044b\u043b\u0430", "group": "\u0420\u0430\u0437\u0434\u043e\u0439", "history": history},
            {"uid": "ungrouped", "status": "\u0412 \u0441\u0442\u0430\u0434\u0435", "group": "\u0411\u0435\u0437 \u0433\u0440\u0443\u043f\u043f\u044b", "history": history},
            {"uid": "other-group", "status": "\u0412 \u0441\u0442\u0430\u0434\u0435", "group": "\u0422\u0451\u043b\u043a\u0438", "history": history},
        ]
        result = reproduction_analytics(animals, date(2024, 1, 1), None, 90, {"\u0420\u0430\u0437\u0434\u043e\u0439"})
        self.assertEqual([row["uid"] for row in result["alerts"]], ["eligible"])
        self.assertEqual(result["alertReviewAudit"]["excluded"], {
            "notInHerd": 1, "noGroup": 1, "groupNotApplicable": 1, "confirmedPregnancy": 0,
        })

    def test_wood_curve_fits_synthetic_data_and_skips_small_samples(self):
        math = __import__("math")
        records = [{"dim": day, "milk": 32 * day ** 0.22 * math.exp(-0.003 * day)} for day in (10, 30, 50, 70, 100, 130)]
        result = fit_wood_curve(records)
        self.assertIsNotNone(result)
        self.assertGreater(result["rSquared"], 0.98)
        self.assertEqual(result["forecastDays"], 305)
        self.assertEqual(result["curve"][-1]["dim"], 305)
        self.assertIsNone(fit_wood_curve(records[:3]))

    def test_wood_curve_respects_configured_milk_range_including_boundary(self):
        records = [{"dim": day, "milk": milk} for day, milk in ((10, 20), (40, 30), (80, 40), (120, 80))]
        self.assertIsNotNone(fit_wood_curve(records, max_kg=80))
        self.assertIsNone(fit_wood_curve(records, max_kg=60))
        low_recent = records + [{"dim": 160, "milk": 5}, {"dim": 190, "milk": 4}]
        low_fit = fit_wood_curve(low_recent)
        self.assertIsNotNone(lactation_deviation(low_recent, low_fit, 2, 20))

    def test_milk_records_split_into_lactations_when_dim_resets(self):
        groups = split_lactations([{"date": "2023-01-01", "dim": 30, "milk": 20}, {"date": "2023-02-01", "dim": 60, "milk": 22},
                                   {"date": "2023-03-01", "dim": 5, "milk": 25}, {"date": "2023-04-01", "dim": 35, "milk": 24}])
        self.assertEqual([len(group) for group in groups], [2, 2])


class ExportTests(unittest.TestCase):
    def test_export_round_trip_preserves_animals_and_source_events(self):
        original = demo_result()
        original_animals = {animal["uid"]: len(animal.get("history", [])) for animal in original["animals"]}
        extra = {original["animals"][0]["uid"]: [{"type": "insemination", "date": "2026-10-01",
                "bull": "B-TEST", "ultrasoundDate": "2026-10-20", "ultrasoundResult": "not pregnant"}]}
        workbook = import_tools.export_xlsx(original, original["animals"], extra)
        parsed = domain.analyze_book(domain.parse_xlsx(workbook, "round-trip.xlsx"))
        exported_animals = {animal["uid"]: len(animal.get("history", [])) for animal in parsed["animals"]}
        original_animals[next(iter(extra))] += 1
        self.assertEqual(exported_animals, original_animals)
        self.assertEqual(set(parsed["diagnostics"]["sheets"]), set(domain.EXPECTED_SHEETS))


def minimal_xlsx():
    """Create a tiny standards-shaped XLSX registry without third-party packages."""
    headers = ["Инв. №", "ИНЖ", "Кличка", "Порода", "Дата рождения", "Группа", "Статус"]
    values = ["9001", "KZ T1 98581599", "Тестовая", "голшт.", "23.04.22", "дойн.1", "в стаде"]
    def inline(row, col, value):
        return f'<c r="{col}{row}" t="inlineStr"><is><t>{value}</t></is></c>'
    letters = "ABCDEFG"
    cells = "".join(inline(1, letters[i], value) for i, value in enumerate(headers))
    cells += "".join(inline(2, letters[i], value) for i, value in enumerate(values))
    sheet = f'<?xml version="1.0" encoding="UTF-8"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1">{"".join(inline(1,letters[i],v) for i,v in enumerate(headers))}</row><row r="2">{"".join(inline(2,letters[i],v) for i,v in enumerate(values))}</row></sheetData></worksheet>'
    out = __import__("io").BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/></Types>')
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Реестр" sheetId="1" r:id="rId1"/></sheets></workbook>')
        z.writestr("xl/_rels/workbook.xml.rels", '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>')
        z.writestr("xl/worksheets/sheet1.xml", sheet)
    return out.getvalue()


class DomainTests(unittest.TestCase):
    def test_mapping_preview_skips_full_workbook_analysis(self):
        book = {"fileName": "custom.xlsx", "sheets": {"Реестр": {
            "headers": ["Инв. №", "Кличка"], "rows": [{"_row": 2, "Инв. №": "T1", "Кличка": "Корова"}]}}}
        with patch("import_tools.analyze_book", side_effect=AssertionError("full analysis should wait for dry run")):
            preview = import_tools.mapping_preview(book)
        self.assertEqual(preview["mapping"]["Реестр"]["sheet"], "Реестр")
        self.assertEqual(preview["mappingSuggestions"][0]["preview"][0]["Инв. №"], "T1")
        self.assertNotIn("animalsToCreate", preview)

    def test_column_mapping_recognizes_custom_headers_and_template_has_ten_sheets(self):
        book = {"fileName": "custom.xlsx", "sheets": {"Herd": {"headers": ["Inventory ID", "Name", "Breed", "Group"],
                 "rows": [{"_row": 2, "Inventory ID": "T1", "Name": "Cow", "Breed": "Holstein", "Group": "Lactating"}]}}}
        suggested = import_tools.suggest_mapping(book)
        mapped = import_tools.apply_mapping(book, suggested["mapping"])
        registry = mapped["sheets"][domain.EXPECTED_SHEETS[0]]["rows"][0]
        self.assertIn("T1", registry.values())
        self.assertIn("Cow", registry.values())
        template = domain.parse_xlsx(import_tools.template_xlsx(), "template.xlsx")
        self.assertEqual(len(template["sheets"]), 10)
        self.assertIn("Инструкция", template["sheets"])
        for sheet_name in domain.EXPECTED_SHEETS:
            sheet = template["sheets"][sheet_name]
            self.assertEqual(len(sheet["headers"]), len([key for key in sheet["rows"][0] if key != "_row"]))

    def test_vet_link_recommendation_uses_timeline_and_group_without_auto_linking(self):
        item = {"candidates": [{"uid":"late"}, {"uid":"match"}]}
        animals = {"late":{"uid":"late", "birth":"2025-01-01", "group":"B", "id":"2"},
                   "match":{"uid":"match", "birth":"2020-01-01", "group":"A", "id":"1"}}
        ranked = server.rank_vet_candidates(item, {"date":"2024-05-01", "group":"A"}, animals)
        self.assertEqual(ranked["recommendedUid"], "match")
        self.assertEqual(ranked["candidates"][0]["confidence"], "высокая")
        self.assertIn("родилась до даты ветзаписи", ranked["candidates"][0]["confidenceReason"])
        tied = server.rank_vet_candidates(item, {"date":"", "group":""}, animals)
        self.assertIsNone(tied["recommendedUid"])
        self.assertEqual(tied["recommendationConfidence"], "низкая")

    def test_calculated_calendar_events_follow_configured_rules(self):
        today = date.today()
        result = {"animals": [{"uid":"cow-1", "name":"Cow 1", "history":[
            {"type":"insemination", "date":(today - timedelta(days=30)).isoformat()},
            {"type":"insemination", "date":(today - timedelta(days=280)).isoformat(),
             "ultrasoundDate":(today - timedelta(days=250)).isoformat(), "ultrasoundResult":"pregnant"}]}]}
        events = server.build_event_calendar(result, {"ultrasoundWindowStartDays":30, "ultrasoundWindowEndDays":35,
                                                      "expectedCalvingDays":280, "dryOffDaysBeforeCalving":60})
        self.assertEqual({event["type"] for event in events}, {"ultrasound", "calving"})
        self.assertTrue(all(event["calculated"] for event in events))
        self.assertTrue(all(event["date"] == today.isoformat() for event in events))

    def test_date_normalization_and_review(self):
        self.assertEqual(domain.normalize_date("2022-06-07")["value"], "2022-06-07")
        self.assertEqual(domain.normalize_date("08.06.2022")["value"], "2022-06-08")
        self.assertEqual(domain.normalize_date("23.04.22")["value"], "2022-04-23")
        self.assertEqual(domain.normalize_date("14/07/2026")["value"], "2026-07-14")
        self.assertEqual(domain.normalize_date("06/07/2022")["status"], "review")
        self.assertEqual(domain.normalize_date("31.02.2022")["status"], "invalid")

    def test_inj_cleaning_keeps_review_state(self):
        self.assertEqual(domain.canonical_inj("KZ T1 98581599"), ("KZT198581599", "normalized"))
        self.assertEqual(domain.canonical_inj("kzt143738613"), ("KZT143738613", "normalized"))
        self.assertEqual(domain.canonical_inj("T126346630"), ("T126346630", "valid"))
        self.assertEqual(domain.canonical_inj("not-an-inj")[1], "requires_review")

    def test_demo_diagnostics_do_not_merge_inventory_collisions(self):
        data = demo_result()
        self.assertEqual(len(data["animals"]), 5)
        self.assertEqual(data["diagnostics"]["summary"]["inventoryCollisions"], 1)
        collisions = [a for a in data["animals"] if a["id"] == "1027"]
        self.assertEqual(len({a["uid"] for a in collisions}), 2)
        self.assertEqual(data["diagnostics"]["summary"]["ambiguousVetLinks"], 2)
        self.assertEqual(data["diagnostics"]["summary"]["missingUltrasound"], 1)
        self.assertEqual(data["diagnostics"]["summary"]["calvesMissingRegistry"], 2)
        self.assertGreaterEqual(data["diagnostics"]["summary"]["milkAnomalies"], 3)

    def test_xlsx_and_csv_parsing(self):
        result = domain.analyze_book(domain.parse_xlsx(minimal_xlsx(), "sample.xlsx"))
        self.assertEqual(len(result["animals"]), 1)
        self.assertEqual(result["animals"][0]["inj"], "KZT198581599")
        self.assertEqual(result["animals"][0]["breed"], "Голштинская")
        csv_result = domain.parse_csv("Инв. №;ИНЖ;Кличка\n9002;T126346630;CSV-корова\n".encode(), "registry.csv")
        self.assertEqual(csv_result["sheets"]["Реестр"]["rows"][0]["Кличка"], "CSV-корова")

    def test_publishable_sample_has_300_anonymized_animals_and_provenance(self):
        sample_path = Path(__file__).resolve().parents[1] / "data" / "sample" / "workbook.json"
        book = json.loads(sample_path.read_text(encoding="utf-8"))
        self.assertEqual(len(book["sheets"]), 9)
        self.assertEqual(len(book["sheets"]["Реестр"]["rows"]), 300)
        self.assertNotIn("Описание", book["sheets"])
        self.assertTrue(all(not row.get("Кличка") or re.fullmatch(r"КРС-\d{4}", row["Кличка"]) for row in book["sheets"]["Реестр"]["rows"]))
        result = domain.analyze_book(book)
        uids = [animal["uid"] for animal in result["animals"]]
        self.assertEqual(len(uids), len(set(uids)))
        self.assertGreater(result["normalizationReport"]["normalizedRows"], 0)
        history = [entry for animal in result["animals"] for entry in animal["history"]]
        self.assertTrue(history)
        self.assertTrue(all(entry.get("sourceSheet") and entry.get("sourceRow") for entry in history))
        self.assertTrue(any(record.get("dim") is not None for animal in result["animals"] for record in animal.get("milkRecords", [])))


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()
        cls.port = cls.httpd.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join(timeout=3)

    def setUp(self):
        if getattr(server, "STORE", None):
            server.STORE.close()
        self.db_path = Path(__file__).resolve().parents[1] / ("boviid-test-" + uuid.uuid4().hex + ".sqlite3")
        server.STORE = Store(self.db_path)
        server.seed_demo_accounts(server.STORE)
        self.active_user = None
        self.session_cookie = ""
        server.FULL_DEMO_CACHE = None
        server.FULL_DEMO_CONTENT_HASH = ""
        server.IMPORT_CACHE = None
        server.IMPORT_CACHE_CONTENT_HASH = ""

    def tearDown(self):
        server.STORE.close()
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(self.db_path) + suffix)
            if path.exists():
                path.unlink()

    def call(self, method, path, payload=None, role="", headers=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        request_headers = dict(headers or {})
        body = None
        if payload is not None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            request_headers["Content-Type"] = "application/json"
        if role and self.active_user != ROLE_USERS[role]:
            login_body = json.dumps({"username": ROLE_USERS[role], "password": "boviid123"}).encode("utf-8")
            connection.request("POST", "/api/login", body=login_body, headers={"Content-Type": "application/json"})
            login_response = connection.getresponse()
            login_response.read()
            self.assertEqual(login_response.status, 200)
            self.session_cookie = login_response.getheader("Set-Cookie", "").split(";", 1)[0]
            self.active_user = ROLE_USERS[role]
        if self.session_cookie:
            request_headers["Cookie"] = self.session_cookie
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        data = json.loads(response.read().decode("utf-8"))
        status = response.status
        connection.close()
        return status, data

    def test_export_xlsx_requires_login_and_returns_download(self):
        status, _ = self.call("GET", "/api/export.xlsx")
        self.assertEqual(status, 401)
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        body = json.dumps({"username": "manager", "password": "boviid123"}).encode()
        connection.request("POST", "/api/login", body=body, headers={"Content-Type": "application/json"})
        login = connection.getresponse()
        login.read()
        cookie = login.getheader("Set-Cookie", "").split(";", 1)[0]
        connection.request("GET", "/api/export.xlsx", headers={"Cookie": cookie})
        response = connection.getresponse()
        body = response.read()
        self.assertEqual(response.status, 200)
        self.assertIn("spreadsheetml", response.getheader("Content-Type", ""))
        self.assertIn("boviid-export.xlsx", response.getheader("Content-Disposition", ""))
        self.assertEqual(len(domain.parse_xlsx(body, "boviid-export.xlsx")["sheets"]), 9)
        connection.close()

    def test_for_experts_route_serves_app_shell_and_jury_view(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        connection.request("GET", "/for-experts")
        response = connection.getresponse()
        body = response.read()
        self.assertEqual(response.status, 200)
        self.assertIn(b'id="view-experts"', body)
        connection.close()

    def test_html_assets_are_hash_versioned_and_api_can_be_gzipped(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        connection.request("GET", "/")
        response = connection.getresponse()
        page = response.read().decode("utf-8")
        self.assertEqual(response.status, 200)
        app_hash = hashlib.sha256((server.ROOT / "app.js").read_bytes()).hexdigest()[:16]
        styles_hash = hashlib.sha256((server.ROOT / "styles.css").read_bytes()).hexdigest()[:16]
        self.assertIn(f"/app.js?v={app_hash}", page)
        self.assertIn(f"/styles.css?v={styles_hash}", page)
        connection.request("GET", f"/app.js?v={app_hash}")
        asset = connection.getresponse()
        self.assertIn("immutable", asset.getheader("Cache-Control", ""))
        script = asset.read()
        lactation = script.split(b"function renderLactationChart", 1)[1].split(b"\nfunction ", 1)[0]
        self.assertNotIn(b"\\u04", lactation)
        self.assertNotIn(b"R?", lactation)
        connection.close()

        server.seed_sample_if_empty()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        body = json.dumps({"username": "zootech", "password": "boviid123"}).encode()
        connection.request("POST", "/api/login", body=body, headers={"Content-Type": "application/json"})
        login = connection.getresponse()
        login.read()
        cookie = login.getheader("Set-Cookie", "").split(";", 1)[0]
        connection.request("GET", "/api/state", headers={"Cookie": cookie, "Accept-Encoding": "gzip"})
        compressed = connection.getresponse()
        self.assertEqual(compressed.getheader("Content-Encoding"), "gzip")
        state = json.loads(gzip.decompress(compressed.read()).decode("utf-8"))
        self.assertTrue(state["animals"])
        connection.close()

    def test_server_session_overrides_role_header_and_manager_is_read_only(self):
        unauthenticated, _ = self.call("GET", "/api/state", headers={"X-Demo-Role": "zootech"})
        self.assertEqual(unauthenticated, 401)
        bad, _ = self.call("POST", "/api/login", {"username": "manager", "password": "wrong"})
        self.assertEqual(bad, 401)
        login_status, user = self.call("POST", "/api/login", {"username": "manager", "password": "boviid123"})
        self.assertEqual(login_status, 200)
        self.assertEqual(user["role"], server.ROLE_KEYS["manager"])
        status, _ = self.call("POST", "/api/animals", {"id":"9123","name":"????"}, headers={"X-Demo-Role":"zootech"})
        self.assertEqual(status, 403)

    def test_every_role_is_checked_against_every_write_endpoint(self):
        """Exercise every mutating route with each session role over HTTP."""
        server.seed_sample_if_empty()
        animal_uid = server.get_import_data()["animals"][0]["uid"]
        roles = {key: server.ROLE_KEYS[key] for key in server.ROLE_KEYS}

        # Endpoints with a single role policy. For permitted profiles, deliberately
        # reach a harmless validation/not-found result; forbidden profiles must stop
        # at the server-side role check.
        common_cases = [
            ("POST", "/api/import", {}, {"zootech", "vet", "operator"}, 400),
            ("POST", "/api/import/preview", {}, {"zootech", "vet", "operator"}, 400),
            ("POST", "/api/animals", {"id": "matrix-unique", "name": "Matrix", "injOriginal": "T123456789",
                                       "birth": "2020-01-01", "breed": "Проверка", "group": "Тест", "status": "в стаде"},
             {"zootech"}, 201),
            ("PUT", f"/api/animals/{quote(animal_uid, safe='')}", {"name": "Проверка доступа"}, {"zootech"}, 200),
            ("PUT", f"/api/animals/{quote(animal_uid, safe='')}/registry-dates", {"birth": "2020-01-01"},
             {"operator"}, {404, 409, 422}),
            ("POST", f"/api/animals/{quote(animal_uid, safe='')}/public-link", {}, {"zootech", "vet", "operator"}, 201),
            ("POST", "/api/links", {"sheet": "неизвестный лист", "row": 1, "uid": animal_uid},
             {"zootech", "vet"}, 422),
            ("POST", "/api/exit-check", {"uid": animal_uid}, {"zootech"}, 200),
        ]
        for role_key, role_name in roles.items():
            for method, path, payload, permitted, allowed_status in common_cases:
                with self.subTest(role=role_key, method=method, path=path):
                    status, _ = self.call(method, path, payload, role=role_name)
                    if role_key in permitted:
                        expected = allowed_status if isinstance(allowed_status, set) else {allowed_status}
                        self.assertIn(status, expected)
                    else:
                        self.assertEqual(status, 403)

        # The event endpoints share a route but each event type has its own owner.
        event_fields = {"vet": {"diagnosis": "Осмотр"}, "vaccine": {"activity": "Вакцинация"},
                        "insemination": {"bull": "Бык-тест"}, "movement": {"to": "Группа-тест"},
                        "exit": {"reason": "Проверка"}, "milk": {"milk": 31}, "calving": {"calfSex": "тёлка"}}
        event_owner = {"vet": "vet", "vaccine": "vet", "insemination": "zootech", "movement": "zootech",
                       "exit": "zootech", "milk": "operator", "calving": "operator"}
        for role_key, role_name in roles.items():
            for event_type, fields in event_fields.items():
                payload = {"uid": animal_uid, "type": event_type, "date": "2026-11-29", **fields}
                if event_type == "exit":
                    payload["confirmed"] = True
                with self.subTest(role=role_key, event=event_type):
                    status, _ = self.call("POST", "/api/events", payload, role=role_name)
                    self.assertEqual(status, 201 if event_owner[event_type] == role_key else 403)

        # Record updates must enforce the same ownership as record creation.
        record_ids = {}
        for event_type, fields in event_fields.items():
            record, _ = server.STORE.create_record({"uid": animal_uid, "type": event_type,
                                                    "date": "2026-11-29", **fields}, roles[event_owner[event_type]])
            record_ids[event_type] = record["recordId"]
        for role_key, role_name in roles.items():
            for event_type, record_id in record_ids.items():
                with self.subTest(role=role_key, update_event=event_type):
                    status, _ = self.call("PUT", f"/api/records/{record_id}", {"date": "2026-11-28"}, role=role_name)
                    self.assertEqual(status, 200 if event_owner[event_type] == role_key else 403)

        task_owner = {"insemination": "zootech", "movement": "zootech", "exit": "zootech",
                      "vet": "vet", "milk": "operator", "calving": "operator"}
        for role_key, role_name in roles.items():
            for task_type, owner in task_owner.items():
                payload = {"type": task_type, "sheet": "нет такого листа", "row": 1}
                with self.subTest(role=role_key, task=task_type):
                    status, _ = self.call("POST", "/api/task-resolutions", payload, role=role_name)
                    self.assertEqual(status, 409 if role_key == owner else 403)

        # This route is destructive by design; stub the storage operation so the
        # policy matrix cannot discard even the isolated test fixture's import.
        with patch.object(server.STORE, "rollback_import", return_value=False):
            for role_key, role_name in roles.items():
                with self.subTest(role=role_key, endpoint="rollback"):
                    status, _ = self.call("POST", "/api/import/rollback", {}, role=role_name)
                    self.assertEqual(status, 409 if role_key != "manager" else 403)

    def test_empty_database_returns_valid_empty_state(self):
        status, state = self.call("GET", "/api/state", role=server.ROLE_KEYS["manager"])
        self.assertEqual(status, 200)
        self.assertEqual(state.get("animals"), [])

    def test_two_roles_can_write_concurrently_without_session_cross_talk(self):
        server.seed_sample_if_empty()
        uid = server.get_import_data()["animals"][0]["uid"]
        cookies = {}
        for username in ("zootech", "vet"):
            connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
            payload = json.dumps({"username": username, "password": "boviid123"}).encode()
            connection.request("POST", "/api/login", payload, {"Content-Type": "application/json"})
            response = connection.getresponse()
            response.read()
            self.assertEqual(response.status, 200)
            cookies[username] = response.getheader("Set-Cookie").split(";", 1)[0]
            connection.close()

        barrier = threading.Barrier(2)
        outcomes = {}
        payloads = {"zootech": {"uid": uid, "type": "insemination", "date": "2026-11-29", "bull": "Тестовый бык"},
                    "vet": {"uid": uid, "type": "vet", "date": "2026-11-29", "diagnosis": "Контрольный осмотр"}}

        def write_as(username):
            connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
            body = json.dumps(payloads[username], ensure_ascii=False).encode()
            barrier.wait(timeout=10)
            connection.request("POST", "/api/events", body,
                               {"Content-Type": "application/json", "Cookie": cookies[username]})
            response = connection.getresponse()
            outcomes[username] = (response.status, json.loads(response.read().decode("utf-8")))
            connection.close()

        workers = [threading.Thread(target=write_as, args=(username,)) for username in payloads]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(timeout=35)
        self.assertFalse(any(worker.is_alive() for worker in workers))
        self.assertEqual({name: result[0] for name, result in outcomes.items()}, {"zootech": 201, "vet": 201})
        roles_written = {entry["role"] for entry in server.STORE.audit() if entry["action"] == "create"}
        self.assertTrue({server.ROLE_KEYS["zootech"], server.ROLE_KEYS["vet"]}.issubset(roles_written))

    def test_bad_uploads_and_persistence_errors_return_json_without_stopping_server(self):
        self.call("GET", "/api/state", role=server.ROLE_KEYS["zootech"])

        def upload(filename, payload):
            boundary = "BOVIID-ERROR-TEST"
            body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
                    "Content-Type: application/octet-stream\r\n\r\n").encode() + payload + f"\r\n--{boundary}--\r\n".encode()
            connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
            connection.request("POST", "/api/import", body,
                               {"Content-Type": f"multipart/form-data; boundary={boundary}", "Cookie": self.session_cookie})
            response = connection.getresponse()
            result = (response.status, json.loads(response.read().decode("utf-8")))
            connection.close()
            return result

        status, error = upload("wrong.txt", b"not an Excel workbook")
        self.assertEqual(status, 415)
        self.assertIn("error", error)
        status, error = upload("broken.xlsx", b"not a zip workbook")
        self.assertIn(status, {422, 500})
        self.assertIn("error", error)
        with patch.object(server.STORE, "save_import", side_effect=RuntimeError("database write failed")):
            status, error = upload("valid.xlsx", minimal_xlsx())
        self.assertEqual(status, 500)
        self.assertIn("error", error)
        health, _ = self.call("GET", "/health")
        self.assertEqual(health, 200)

    def test_upload_size_limit_is_enforced_before_reading_body(self):
        self.call("GET", "/api/state", role=server.ROLE_KEYS["zootech"])
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        connection.putrequest("POST", "/api/import")
        connection.putheader("Content-Type", "multipart/form-data; boundary=too-large")
        connection.putheader("Content-Length", str(server.MAX_UPLOAD + 1))
        connection.putheader("Cookie", self.session_cookie)
        connection.endheaders()
        response = connection.getresponse()
        result = json.loads(response.read().decode("utf-8"))
        self.assertEqual(response.status, 413)
        self.assertIn("error", result)
        connection.close()

    def test_task_closure_is_role_checked_idempotent_and_persisted(self):
        status, data = self.call("GET", "/api/demo", role=server.ROLE_KEYS["zootech"])
        self.assertEqual(status, 200)
        item = data["diagnostics"]["missingUltrasound"][0]
        payload = {"type": "insemination", "sheet": item["sheet"], "row": item["row"], "note": "Проверено"}
        denied, _ = self.call("POST", "/api/task-resolutions", payload, role=server.ROLE_KEYS["vet"])
        self.assertEqual(denied, 403)
        denied_manager, _ = self.call("POST", "/api/task-resolutions", payload, role=server.ROLE_KEYS["manager"])
        self.assertEqual(denied_manager, 403)
        closed, result = self.call("POST", "/api/task-resolutions", payload, role=server.ROLE_KEYS["zootech"])
        self.assertEqual(closed, 200)
        self.assertEqual(len(result["taskResolutions"]), 1)
        resolution = result["resolution"]
        self.assertEqual(resolution["role"], server.ROLE_KEYS["zootech"])
        self.assertEqual(resolution["note"], "Проверено")
        again, duplicate = self.call("POST", "/api/task-resolutions", payload)
        self.assertEqual(again, 200)
        self.assertEqual(len(duplicate["taskResolutions"]), 1)
        persisted, state = self.call("GET", "/api/state")
        self.assertEqual(persisted, 200)
        self.assertEqual(state["taskResolutions"][0]["taskKey"], resolution["taskKey"])

    def test_task_resolutions_are_scoped_to_import_batch(self):
        store = Store(self.db_path)
        try:
            store.resolve_task("same-row", "batch-1", "milk", "Дойки", 7, "done", server.ROLE_KEYS["operator"])
            store.resolve_task("same-row-new-batch", "batch-2", "milk", "Дойки", 7, "", server.ROLE_KEYS["operator"])
            self.assertEqual(len(store.task_resolutions("batch-1")), 1)
            self.assertEqual(len(store.task_resolutions("batch-2")), 1)
            self.assertEqual(len(store.task_resolutions()), 2)
        finally:
            store.close()

    def test_missing_registry_date_stays_blank_and_operator_can_complete_task(self):
        result = domain.analyze_book(domain.parse_xlsx(minimal_xlsx(), "dates.xlsx"))
        animal = result["animals"][0]
        self.assertEqual(domain.normalize_date(43935)["value"], "2020-04-14")
        self.assertEqual(animal["birth"], "2022-04-23")
        self.assertEqual(animal["arrivalDate"], "")
        self.assertEqual(result["diagnostics"]["summary"]["missingRegistryDates"], 1)
        server.STORE.save_import(result)

        denied, _ = self.call("PUT", f"/api/animals/{quote(animal['uid'], safe='')}/registry-dates",
                              {"arrivalDate": "2020-03-14"}, role=server.ROLE_KEYS["manager"])
        self.assertEqual(denied, 403)
        updated, response = self.call("PUT", f"/api/animals/{quote(animal['uid'], safe='')}/registry-dates",
                                      {"arrivalDate": "2020-03-14"}, role=server.ROLE_KEYS["operator"])
        self.assertEqual(updated, 200)
        self.assertEqual(response["state"]["animals"][0]["arrivalDate"], "2020-03-14")
        self.assertEqual(response["state"]["diagnostics"]["summary"]["missingRegistryDates"], 0)
        self.assertEqual(response["taskResolutions"][0]["role"], server.ROLE_KEYS["operator"])

    def test_demo_roles_events_edit_audit_and_exit_check(self):
        status, data = self.call("GET", "/api/demo", role=server.ROLE_KEYS["zootech"])
        self.assertEqual(status, 200)
        self.assertEqual(data["diagnostics"]["summary"]["inventoryCollisions"], 1)
        summary = data["summary"]
        self.assertEqual(summary["animalsTotal"], len(data["animals"]))
        self.assertEqual(sum(summary["groups"].values()), summary["activeHerd"])
        complete = sum(bool(a.get("inj") and a.get("birth") and a.get("breed") and a.get("historyCount", len(a.get("history", [])))) for a in data["animals"])
        self.assertEqual(summary["completePassports"], complete)
        self.assertEqual(summary["incompletePassports"] + summary["completePassports"], summary["animalsTotal"])
        uid = data["animals"][0]["uid"]

        denied, _ = self.call("POST", "/api/animals", {"id":"9100","name":"Отказ"}, role="Ветеринар")
        self.assertEqual(denied, 403)
        created, animal = self.call("POST", "/api/animals", {"id":"9100","name":"Новая корова","injOriginal":"KZ T1 98581599","birth":"2022-06-07","breed":"голшт.","group":"Дойное 1","status":"в стаде"}, role="Зоотехник")
        self.assertEqual(created, 201)
        animal_uid = animal["animal"]["uid"]
        updated, result = self.call("PUT", f"/api/animals/{quote(animal_uid,safe='')}", {"name":"Новая корова 2","id":"9100","status":"карантин"}, role="Зоотехник")
        self.assertEqual(updated, 200)
        self.assertEqual(result["animal"]["name"], "Новая корова 2")

        forbidden, _ = self.call("POST", "/api/events", {"uid":uid,"type":"vet","date":"2026-07-14","diagnosis":"Осмотр"}, role="Руководитель")
        self.assertEqual(forbidden, 403)
        added, event = self.call("POST", "/api/events", {"uid":uid,"type":"milk","date":"2026-07-14","milk":32.5,"fat":3.8,"protein":3.2}, role="Оператор")
        self.assertEqual(added, 201)
        record_id = event["record"]["recordId"]
        edited, event2 = self.call("PUT", f"/api/records/{record_id}", {"date":"2026-07-15","milk":33.1}, role="Оператор")
        self.assertEqual(edited, 200)
        self.assertEqual(event2["record"]["milk"], 33.1)

        linked_item = next(x for x in data["diagnostics"]["vetAmbiguous"] if x["candidates"])
        candidate = linked_item["candidates"][0]
        linked, linked_data = self.call("POST", "/api/links", {"sheet":"Ветжурнал","row":linked_item["row"],"uid":candidate["uid"]}, role="Ветеринар")
        self.assertEqual(linked, 200)
        linked_state=linked_data["state"]
        self.assertTrue(next(x for x in linked_state["diagnostics"]["vetAmbiguous"] if x["row"]==linked_item["row"])["resolved"])
        self.assertEqual(linked_state["diagnostics"]["summary"]["resolvedVetLinks"], 1)

        check, readiness = self.call("POST", "/api/exit-check", {"uid":uid}, role="Зоотехник")
        self.assertEqual(check, 200)
        self.assertIn("checks", readiness["readiness"])
        self.assertEqual(len(readiness["readiness"]["checks"]), 7)
        self.assertTrue(readiness["readiness"]["requiresConfirmation"])
        self.assertIn("ruleNote", readiness["readiness"])
        pending, blocked = self.call("POST", "/api/events", {"uid":uid,"type":"exit","date":"2026-07-16","reason":"Выбраковка"}, role="Зоотехник")
        self.assertEqual(pending, 409)
        self.assertTrue(blocked["needsConfirmation"])
        confirmed, exit_result = self.call("POST", "/api/events", {"uid":uid,"type":"exit","date":"2026-07-16","reason":"Выбраковка","confirmed":True}, role="Зоотехник")
        self.assertEqual(confirmed, 201)
        self.assertEqual(exit_result["animal"]["status"], "выбыла")
        persisted, final_state = self.call("GET", "/api/state")
        self.assertEqual(persisted, 200)
        exited = next(a for a in final_state["animals"] if a["uid"] == uid)
        self.assertEqual(exited["status"], "выбыла")
        self.assertGreater(len(linked_state["audit"]), 0)

    def test_multipart_xlsx_and_csv_import(self):
        self.call("GET", "/api/state", role=server.ROLE_KEYS["zootech"])
        boundary="BOVIID-UNIT-TEST"
        def upload(filename, content, content_type):
            body=(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\nContent-Type: {content_type}\r\n\r\n").encode()+content+f"\r\n--{boundary}--\r\n".encode()
            connection=http.client.HTTPConnection("127.0.0.1",self.port,timeout=20)
            connection.request("POST","/api/import",body=body,headers={"Content-Type":f"multipart/form-data; boundary={boundary}","Cookie":self.session_cookie})
            response=connection.getresponse();data=json.loads(response.read().decode("utf-8"));status=response.status;connection.close();return status,data
        status, data=upload("sample.xlsx",minimal_xlsx(),"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertEqual(status,200)
        self.assertEqual(len(data["animals"]),1)
        self.assertTrue(data["imported"])
        self.assertEqual(data["importReport"]["summary"]["animals"], 1)
        batch_id=data["importReport"]["batchId"]
        status,repeated=upload("sample.xlsx",minimal_xlsx(),"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        self.assertEqual(status,200)
        self.assertEqual(repeated["importReport"]["batchId"],batch_id)
        status,csv_data=upload("registry.csv","Инв. №;ИНЖ;Кличка\n9003;T126346630;CSV-ветка\n".encode(),"text/csv")
        self.assertEqual(status,200)
        self.assertEqual(csv_data["animals"][0]["name"],"CSV-ветка")

    def test_preview_does_not_write_and_import_can_roll_back(self):
        self.call("GET", "/api/state", role=server.ROLE_KEYS["zootech"])
        before = len((server.STORE.get_import() or {}).get("animals", []))
        boundary="BOVIID-PREVIEW"
        body=(f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"registry.xlsx\"\r\nContent-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\r\n\r\n".encode()+minimal_xlsx()+f"\r\n--{boundary}--\r\n".encode())
        connection=http.client.HTTPConnection("127.0.0.1",self.port,timeout=20)
        connection.request("POST","/api/import/preview",body=body,headers={"Content-Type":f"multipart/form-data; boundary={boundary}","Cookie":self.session_cookie})
        response=connection.getresponse(); preview=json.loads(response.read().decode("utf-8")); connection.close()
        self.assertEqual(response.status,200)
        self.assertEqual(preview["animalsToCreate"],1)
        self.assertEqual(len((server.STORE.get_import() or {}).get("animals", [])),before)
        first=demo_result();server.STORE.save_import(first,"batch-one")
        second={**first,"fileName":"second.xlsx"};server.STORE.save_import(second,"batch-two")
        self.assertTrue(server.STORE.rollback_import())
        self.assertEqual(server.STORE.import_report()["fileName"],first["fileName"])

    def test_reproduction_endpoint_exposes_data_derived_metrics_and_lactation_fit(self):
        server.seed_sample_if_empty()
        status, _ = self.call("GET", "/api/state", role=server.ROLE_KEYS["zootech"])
        self.assertEqual(status, 200)
        status, result = self.call("GET", "/api/analytics/reproduction?days=365", role=server.ROLE_KEYS["zootech"])
        self.assertEqual(status, 200)
        self.assertIn("intercalvingDays", result)
        self.assertIn("lactationAlerts", result)
        animal = next(item for item in server.STORE.get_import()["animals"] if len(item.get("milkRecords", [])) >= 4)
        status, history = self.call("GET", f"/api/animals/{quote(animal['uid'], safe='')}/history", role=server.ROLE_KEYS["zootech"])
        self.assertEqual(status, 200)
        self.assertTrue(any(item["model"] and item["model"]["forecastDays"] == 305 for item in history["lactations"]))
        self.assertEqual(history["milkLimits"], {"min": 0.0, "max": 80.0})

    def test_state_keeps_timeline_lazy_and_loads_it_by_animal(self):
        status, data = self.call("GET", "/api/demo", role=server.ROLE_KEYS["zootech"])
        self.assertEqual(status, 200)
        animal = next(item for item in data["animals"] if item["historyCount"] > 0)
        self.assertNotIn("history", animal)
        self.assertGreater(animal["historyCount"], 0)
        history_status, history = self.call("GET", f"/api/animals/{quote(animal['uid'], safe='')}/history")
        self.assertEqual(history_status, 200)
        self.assertEqual(len(history["history"]), animal["historyCount"])
        self.assertIn("milkTrend", data)

    def test_audit_hash_chain_detects_changed_entry(self):
        status, result = self.call("POST", "/api/animals", {"id":"9301", "name":"Hash test"}, role=server.ROLE_KEYS["zootech"])
        self.assertEqual(status, 201)
        verified, integrity = self.call("GET", "/api/audit/verify")
        self.assertEqual(verified, 200)
        self.assertTrue(integrity["valid"])
        with server.STORE.Session.begin() as db:
            entry = db.get(AuditEntry, result["audit"]["id"])
            entry.changes = {"tampered": True}
        verified, integrity = self.call("GET", "/api/audit/verify")
        self.assertEqual(verified, 200)
        self.assertFalse(integrity["valid"])
        self.assertEqual(integrity["firstInvalidId"], result["audit"]["id"])

    def test_upgrade_from_0001_adds_and_backfills_birth_date(self):
        store = Store(self.db_path)
        with store.Session.begin() as db:
            db.add(AnimalEntity(uid="legacy-birth", payload={"uid": "legacy-birth", "birth": "2024-03-12"}))
        try:
            with store.engine.begin() as connection:
                connection.exec_driver_sql("DROP INDEX IF EXISTS ix_animals_birth_date")
                connection.exec_driver_sql("ALTER TABLE animals DROP COLUMN birth_date")
                connection.exec_driver_sql("UPDATE alembic_version SET version_num='0001_relational_core'")
        finally:
            store.close()
        migrated = Store(self.db_path)
        try:
            with migrated.engine.connect() as connection:
                value = connection.exec_driver_sql("SELECT birth_date FROM animals WHERE uid='legacy-birth'").scalar_one()
            self.assertEqual(value, "2024-03-12")
        finally:
            migrated.close()

    def test_demo_account_switch_rotates_and_revokes_session(self):
        self.call("GET", "/api/state", role=server.ROLE_KEYS["zootech"])
        old_cookie = self.session_cookie
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request("POST", "/api/switch-account", body=json.dumps({"username":"manager"}), headers={"Content-Type":"application/json", "Cookie":old_cookie})
        response = connection.getresponse()
        result = json.loads(response.read().decode("utf-8"))
        self.assertEqual(response.status, 200)
        new_cookie = response.getheader("Set-Cookie", "").split(";", 1)[0]
        connection.close()
        self.assertNotEqual(old_cookie, new_cookie)
        self.assertEqual(result["role"], server.ROLE_KEYS["manager"])
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request("GET", "/api/me", headers={"Cookie":new_cookie})
        me = connection.getresponse()
        self.assertEqual(me.status, 200)
        me.read()
        connection.close()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request("GET", "/api/me", headers={"Cookie":old_cookie})
        revoked = connection.getresponse()
        self.assertEqual(revoked.status, 401)
        revoked.read()
        connection.close()
        status, _ = self.call("POST", "/api/logout", {}, headers={"Cookie":new_cookie})
        self.assertEqual(status, 200)
        status, _ = self.call("GET", "/api/me", headers={"Cookie":new_cookie})
        self.assertEqual(status, 401)

    def test_demo_account_switch_keeps_state_across_five_role_cycles(self):
        status, demo_data = self.call("GET", "/api/demo", role=server.ROLE_KEYS["zootech"])
        self.assertEqual(status, 200)
        cookie = self.session_cookie
        animal_count = len(demo_data["animals"])
        self.assertGreater(animal_count, 0)
        usernames = ["zootech", "vet", "operator", "manager"]
        for _ in range(5):
            for username in usernames:
                connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
                connection.request("POST", "/api/switch-account", body=json.dumps({"username":username}), headers={"Content-Type":"application/json", "Cookie":cookie})
                response = connection.getresponse()
                response.read()
                self.assertEqual(response.status, 200)
                cookie = response.getheader("Set-Cookie", "").split(";", 1)[0]
                connection.close()
                role_connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
                role_connection.request("GET", "/api/me", headers={"Cookie":cookie})
                role_response = role_connection.getresponse()
                user = json.loads(role_response.read().decode("utf-8"))
                self.assertEqual(role_response.status, 200)
                self.assertEqual(user["role"], server.ROLE_KEYS[username])
                role_connection.request("GET", "/api/state", headers={"Cookie":cookie})
                state_response = role_connection.getresponse()
                state = json.loads(state_response.read().decode("utf-8"))
                self.assertEqual(state_response.status, 200)
                self.assertEqual(len(state["animals"]), animal_count)
                role_connection.close()

    def test_production_startup_requires_secret(self):
        with (patch.object(server, "ENVIRONMENT", "production"),
              patch.dict(os.environ, {}, clear=True), self.assertRaises(SystemExit)):
            server.main()

    def test_login_refuses_demo_accounts_when_demo_flag_is_disabled(self):
        with patch.object(server, "DEMO_MODE", False):
            status, result = self.call("POST", "/api/login", {"username": "zootech", "password": "boviid123"})
        self.assertEqual(status, 403)
        self.assertEqual(result["error"], "Демо-вход отключён")

    def test_session_cookie_security_flags(self):
        original = server.COOKIE_SECURE
        try:
            server.COOKIE_SECURE = False
            cookie = server.session_cookie("token", 60)
            self.assertIn("HttpOnly", cookie)
            self.assertIn("SameSite=Lax", cookie)
            self.assertNotIn("Secure", cookie)
            server.COOKIE_SECURE = True
            self.assertIn("; Secure", server.session_cookie("token", 60))
        finally:
            server.COOKIE_SECURE = original

    def test_cross_origin_writes_are_rejected_and_login_attempts_are_limited(self):
        server.LOGIN_FAILURES.clear()
        for _ in range(server.LOGIN_FAILURE_LIMIT):
            status, _ = self.call("POST", "/api/login", {"username": "missing", "password": "wrong"})
            self.assertEqual(status, 401)
        status, _ = self.call("POST", "/api/login", {"username": "missing", "password": "wrong"})
        self.assertEqual(status, 429)
        server.LOGIN_FAILURES.clear()
        status, _ = self.call("GET", "/api/state", role=server.ROLE_KEYS["zootech"])
        self.assertEqual(status, 200)
        denied, _ = self.call("POST", "/api/animals", {"name": "Cross-site"},
                              headers={"Origin": "https://attacker.example", "Sec-Fetch-Site": "cross-site"})
        self.assertEqual(denied, 403)

    def test_config_and_no_store_headers(self):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request("GET", "/api/config")
        response = connection.getresponse()
        config = json.loads(response.read().decode("utf-8"))
        self.assertEqual(response.status, 200)
        self.assertTrue(config["demoMode"])
        self.assertIn("environment", config)
        self.assertEqual(len(config["demoAccounts"]), 4)
        self.assertIn("no-store", response.getheader("Cache-Control", ""))
        connection.close()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request("GET", "/health")
        response = connection.getresponse()
        health = json.loads(response.read().decode("utf-8"))
        self.assertEqual(response.status, 200)
        self.assertEqual(health["status"], "ok")
        self.assertIn("version", health)
        self.assertEqual(health["animals"], 0)
        connection.close()

    def test_public_passport_link_is_random_read_only_and_revocable(self):
        self.assertTrue(server.seed_sample_if_empty())
        animal = server.STORE.get_import()["animals"][0]
        status, link = self.call("POST", f"/api/animals/{animal['uid']}/public-link", {}, role=server.ROLE_KEYS["zootech"])
        self.assertEqual(status, 201)
        token = link["url"].split("/")[-1]
        self.assertEqual(len(token), 43)
        self.assertIsNone(server.STORE.public_passport_uid(token))
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request("GET", link["url"])
        response = connection.getresponse()
        page = response.read().decode("utf-8")
        self.assertEqual(response.status, 200)
        self.assertIn("<html lang='ru'>", page)
        self.assertRegex(page, r"[a-f0-9]{64}")
        self.assertNotIn("veterinarian", page)
        self.assertNotIn("note", page)
        connection.close()
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request("GET", link["qrUrl"])
        qr_response = connection.getresponse()
        qr_image = qr_response.read()
        self.assertEqual(qr_response.status, 200)
        self.assertEqual(qr_response.getheader("Content-Type"), "image/png")
        self.assertTrue(qr_image.startswith(b"\x89PNG\r\n\x1a\n"))
        connection.close()
        status, _ = self.call("POST", f"/api/animals/{animal['uid']}/public-link", {}, role=server.ROLE_KEYS["manager"])
        self.assertEqual(status, 403)
        status, second = self.call("POST", f"/api/animals/{animal['uid']}/public-link", {}, role=server.ROLE_KEYS["zootech"])
        self.assertEqual(status, 201)
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        connection.request("GET", link["url"])
        self.assertEqual(connection.getresponse().status, 404)
        connection.close()
        self.assertNotEqual(link["url"], second["url"])
        qr_connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        qr_connection.request("GET", second["qrUrl"])
        qr_response = qr_connection.getresponse()
        self.assertEqual(qr_response.status, 200)
        self.assertEqual(qr_response.getheader("Content-Type"), "image/png")
        self.assertTrue(qr_response.read().startswith(b"\x89PNG\r\n\x1a\n"))
        qr_connection.close()

    def test_first_start_seeds_sample_idempotently(self):
        self.assertTrue(server.seed_sample_if_empty())
        report = server.STORE.import_report()
        self.assertFalse(server.seed_sample_if_empty())
        self.assertEqual(server.STORE.import_report()["batchId"], report["batchId"])
        imported = server.STORE.get_import()
        self.assertEqual(len(imported["animals"]), 300)
        self.assertEqual(len(imported["sheets"]), 9)

    def test_import_snapshot_is_cached_after_first_database_read(self):
        server.seed_sample_if_empty()
        with patch.object(server.STORE, "get_import", wraps=server.STORE.get_import) as load_snapshot:
            first = server.get_import_data()
            second = server.get_import_data()
        original_name = first["animals"][0]["name"]
        server.client_state(server.merge_persisted_state(second))
        third = server.get_import_data()
        self.assertEqual(len(first["animals"]), 300)
        self.assertEqual(third["animals"][0]["name"], original_name)
        self.assertEqual(load_snapshot.call_count, 1)

    def test_production_seeds_all_animals_from_compact_full_demo(self):
        with patch.object(server, "ENVIRONMENT", "production"):
            self.assertTrue(server.seed_sample_if_empty())
        imported = server.get_import_data()
        compact = server.STORE.get_import()
        self.assertEqual(len(imported["animals"]), 2255)
        self.assertEqual(imported["animals"][0]["name"], "Thea")
        self.assertEqual(sum(len(animal["history"]) for animal in imported["animals"]), 75984)
        self.assertEqual(imported["diagnostics"]["summary"]["missingRegistryDates"], 1794)
        self.assertEqual(sum(len(sheet["rows"]) for sheet in compact["sheets"].values()), 0)
        self.assertEqual(len(compact["animals"]), 2255)
        self.assertEqual(server.STORE.count_animals(), 2255)


if __name__ == "__main__":
    unittest.main(verbosity=2)
