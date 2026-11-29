"""Exercise the import and primary screens with a synthetic scale workbook."""
from __future__ import annotations

import http.cookiejar
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.generate_scale_workbook import build_workbook


def request(opener, url: str, data: bytes | None = None, headers: dict | None = None, timeout: int = 300):
    req = urllib.request.Request(url, data=data, headers=headers or {}, method="POST" if data is not None else "GET")
    with opener.open(req, timeout=timeout) as response:
        return response.status, response.read(), response.headers


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="boviid-scale-") as temp_dir:
        folder = Path(temp_dir)
        workbook_path = folder / "scale-2255.xlsx"
        workbook_path.write_bytes(build_workbook())
        database = (folder / "scale.sqlite3").as_posix()
        db_url = f"sqlite:///{database}"
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        base = f"http://127.0.0.1:{port}"
        environment = os.environ.copy()
        environment.update({"BOVIID_DATABASE_URL": db_url, "BOVIID_DEMO": "1", "BOVIID_ENV": "development",
                            "BOVIID_SECRET_KEY": "scale-test-key-with-no-production-value-2026",
                            "BOVIID_HOST": "127.0.0.1", "PORT": str(port)})
        process = subprocess.Popen([sys.executable, str(ROOT / "server.py")], cwd=ROOT, env=environment,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(60):
                if process.poll() is not None:
                    raise RuntimeError(f"Local BoviID server exited with {process.returncode}")
                try:
                    request(urllib.request.build_opener(), base + "/health", timeout=2)
                    break
                except OSError:
                    time.sleep(0.5)
            else:
                raise TimeoutError("Local BoviID server did not start")

            jar = http.cookiejar.CookieJar()
            opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
            status, _, _ = request(opener, base + "/api/login",
                                   json.dumps({"username": "zootech", "password": "boviid123"}).encode(),
                                   {"Content-Type": "application/json"})
            assert status == 200

            boundary = "----BoviIDScaleCheck"
            body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{workbook_path.name}"\r\n'
                    "Content-Type: application/vnd.openxmlformats-officedocument.spreadsheetml.sheet\r\n\r\n").encode() + workbook_path.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
            started = time.perf_counter()
            status, payload, _ = request(opener, base + "/api/import", body,
                                         {"Content-Type": f"multipart/form-data; boundary={boundary}"}, timeout=300)
            import_seconds = time.perf_counter() - started
            imported = json.loads(payload)
            assert status == 200 and len(imported.get("animals", [])) == 2_255, (status, len(imported.get("animals", [])))

            started = time.perf_counter()
            status, state_payload, _ = request(opener, base + "/api/state")
            state_seconds = time.perf_counter() - started
            started = time.perf_counter()
            status, cached_state_payload, _ = request(opener, base + "/api/state")
            cached_state_seconds = time.perf_counter() - started
            state = json.loads(state_payload)
            assert status == 200 and len(state.get("animals", [])) == 2_255
            uid = state["animals"][0]["uid"]
            largest = sorted(((key, len(json.dumps(value, ensure_ascii=False).encode("utf-8")))
                              for key, value in state.items()), key=lambda row: row[1], reverse=True)[:5]

            started = time.perf_counter()
            status, history_payload, _ = request(opener, base + f"/api/animals/{quote(uid, safe='')}/history")
            history_seconds = time.perf_counter() - started
            assert status == 200 and json.loads(history_payload).get("history") is not None

            print(f"Import API (parse + normalize + persist + response): {import_seconds:.2f}s")
            print(f"First-screen state API (cold snapshot load): {state_seconds:.2f}s; payload={len(state_payload):,} bytes")
            print(f"First-screen state API (cached): {cached_state_seconds:.2f}s; payload={len(cached_state_payload):,} bytes")
            print(f"Animal history API: {history_seconds:.2f}s; payload={len(history_payload):,} bytes")
            print("Largest state fields: " + ", ".join(f"{key}={size:,} B" for key, size in largest))

            from playwright.sync_api import sync_playwright

            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(channel="chrome", headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 900})
                page.goto(base, wait_until="domcontentloaded", timeout=30_000)
                started = time.perf_counter()
                page.locator('[data-login="zootech"]').click()
                page.locator("#loginScreen").wait_for(state="hidden", timeout=60_000)
                page.locator("#datasetBadge").filter(has_text="scale-2255.xlsx").wait_for(timeout=60_000)
                print(f"Dashboard first view (browser, login click to rendered screen): {time.perf_counter() - started:.2f}s")
                screenshot = ROOT / ".boviid" / "scale-check-overview.png"
                screenshot.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(screenshot), full_page=True)

                started = time.perf_counter()
                page.locator('.nav-item[data-view="animals"]').click()
                page.locator("#animalRows tr").first.wait_for()
                print(f"Animal list render (browser, 15 visible rows): {time.perf_counter() - started:.2f}s")

                started = time.perf_counter()
                with page.expect_response(lambda response: "/history" in response.url, timeout=30_000):
                    page.locator("#animalRows tr").first.click()
                page.locator("#modalBackdrop:not(.hidden)").wait_for()
                print(f"Animal timeline (browser): {time.perf_counter() - started:.2f}s")
                page.locator("#modalClose").click()

                started = time.perf_counter()
                page.locator('.nav-item[data-view="quality"]').click()
                page.locator("#qualityRows").wait_for()
                print(f"Data quality view (browser): {time.perf_counter() - started:.2f}s")

                started = time.perf_counter()
                page.locator('.nav-item[data-view="calendar"]').click()
                page.locator("#calendarList").wait_for()
                print(f"Calendar view (browser): {time.perf_counter() - started:.2f}s")
                browser.close()
        finally:
            process.terminate()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    main()
