"""Read-only deployment smoke checks for a running BoviID instance."""
import json
import re
import sys
import urllib.error
import urllib.request

ACCOUNTS = {"zootech": "zootech", "vet": "vet", "operator": "operator", "manager": "manager"}
PASSWORD = "boviid123"


def call(base, path, method="GET", payload=None, cookie=None):
    data = json.dumps(payload).encode() if payload is not None else None
    headers = {"Content-Type": "application/json"} if data else {}
    if cookie:
        headers["Cookie"] = cookie
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=75) as response:
            return response.status, json.loads(response.read()), response.headers
    except urllib.error.HTTPError as error:
        body = error.read()
        return error.code, json.loads(body) if body else {}, error.headers


def main():
    base = sys.argv[1].rstrip("/")
    status, health, _ = call(base, "/health")
    assert status == 200 and health.get("status") == "ok", health
    assert "version" in health and "animals" in health, health
    print(f"health: ok, version={health['version']}, animals={health['animals']}")
    page_request = urllib.request.Request(base + "/for-experts")
    try:
        with urllib.request.urlopen(page_request, timeout=75) as response:
            html = response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        if error.code == 404:
            raise SystemExit("The live Render build is older than this code. Deploy the latest Git commit, then rerun this smoke test.") from error
        raise
    assert 'id="view-experts"' in html, "jury page is missing"
    assets = re.findall(r'(?:src|href)="(/(?:app\.js|styles\.css)\?v=([a-f0-9]{16}))"', html)
    assert len(assets) == 2, "hashed app.js and styles.css references are missing"
    for url, _digest in assets:
        with urllib.request.urlopen(base + url, timeout=30) as response:
            assert response.status == 200
            assert "immutable" in response.headers.get("Cache-Control", "")
    print("jury page and fingerprinted static assets: ok")
    for account, username in ACCOUNTS.items():
        status, user, headers = call(base, "/api/login", "POST", {"username": username, "password": PASSWORD})
        assert status == 200 and user["username"] == username, (account, status, user)
        cookie = headers.get("Set-Cookie", "").split(";", 1)[0]
        status, state, _ = call(base, "/api/state", cookie=cookie)
        assert status == 200 and state.get("animals"), (account, status)
        denied, _, _ = call(base, "/api/animals", "POST", {}, cookie)
        expected_write_status = 422 if account == "zootech" else 403
        assert denied == expected_write_status, (account, denied, expected_write_status)
        status, _, logout_headers = call(base, "/api/logout", "POST", {}, cookie)
        assert status == 200 and "Max-Age=0" in logout_headers.get("Set-Cookie", "")
        expired, _, _ = call(base, "/api/me", cookie=cookie)
        assert expired == 401, (account, expired)
        print(f"{account}: login, state, permissions, logout ok")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python scripts/smoke_test.py https://your-boviid-url")
    main()
