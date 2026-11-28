"""Read-only deployment smoke checks for a running BoviID instance."""
import json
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
        with urllib.request.urlopen(request, timeout=15) as response:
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
