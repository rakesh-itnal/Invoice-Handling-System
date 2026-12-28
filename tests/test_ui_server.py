"""The web screen's server: serves the built app and forwards only the screen's endpoints to the API."""

from __future__ import annotations

import base64

import httpx
import pytest
from starlette.testclient import TestClient

from app.ingestion.readers import spreadsheet_rows
from app.ui import server
from app.ui.auth import Auth, parse_users


@pytest.fixture
def web(tmp_path, monkeypatch):
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>crossexam</html>")
    (tmp_path / "assets" / "index-abc123.js").write_text("console.log('hi')")
    (tmp_path / "assets" / "font.woff2").write_bytes(b"wOF2")
    seen: list[httpx.Request] = []

    def api(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"ok": True}, headers={"X-Export-Rows": "3", "Set-Cookie": "session=leak"})

    monkeypatch.setattr(server, "DIST", tmp_path.resolve())
    monkeypatch.setattr(server, "client", httpx.AsyncClient(transport=httpx.MockTransport(api)))
    with TestClient(server.app) as client:
        yield client, seen


def test_router_paths_get_the_app_and_assets_are_cached(web):
    client, _ = web
    page = client.get("/review/some-pack-id")
    assert page.status_code == 200 and "crossexam" in page.text
    assert page.headers["cache-control"] == "no-cache"
    asset = client.get("/assets/index-abc123.js")
    assert asset.status_code == 200 and "immutable" in asset.headers["cache-control"]
    assert client.get("/assets/font.woff2").headers["content-type"] == "font/woff2"
    assert client.get("/assets/missing.js").status_code == 404


def test_proxy_forwards_identity_query_and_body(web):
    client, seen = web
    r = client.post("/api/packs/p1/decisions?dry=1", json={"decisions": []},
                    headers={"X-User": "meena", "X-Role": "finance_manager", "Cookie": "private=1"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert r.headers["x-export-rows"] == "3" and "set-cookie" not in r.headers
    sent = seen[0]
    assert sent.method == "POST" and sent.url.path == "/packs/p1/decisions" and sent.url.query == b"dry=1"
    assert sent.headers["x-user"] == "meena" and sent.headers["x-role"] == "finance_manager"
    assert "cookie" not in sent.headers and "authorization" not in sent.headers
    assert sent.content == b'{"decisions":[]}'


@pytest.mark.parametrize("path", ["/api/admin/reap-stale", "/api/metrics", "/api/readyz"])
def test_internal_endpoints_are_not_reachable_from_the_browser(web, path):
    client, seen = web
    assert client.post(path).status_code == 404
    assert seen == []


def test_api_down_is_a_clear_502(web, monkeypatch):
    client, _ = web

    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    monkeypatch.setattr(server, "client", httpx.AsyncClient(transport=httpx.MockTransport(down)))
    r = client.get("/api/batches")
    assert r.status_code == 502 and "unreachable" in r.json()["detail"]


def test_spreadsheet_rows_for_the_screen():
    sheets = spreadsheet_rows("packing.csv", b"sku,qty\nSKU-1,250\nSKU-2,\n", max_rows=2)
    assert sheets == [{"name": "Sheet1", "rows": [["sku", "qty"], ["SKU-1", "250"]], "truncated": True}]


# --- sign-in (WEB_USERS) ------------------------------------------------------------------
USERS = "asha:pw-one:ap_executive,ravi:pw-two:finance_manager"


@pytest.fixture
def signed(web, monkeypatch):
    client, seen = web
    monkeypatch.setattr(server, "auth", Auth(parse_users(USERS)))
    client.follow_redirects = False
    return client, seen


def sign_in(client, name="asha", password="pw-one"):
    return client.post("/login", data={"name": name, "password": password})


def test_without_a_sign_in_nothing_is_reachable(signed):
    client, seen = signed
    assert client.get("/review").headers["location"] == "/login"
    assert client.get("/assets/index-abc123.js").status_code == 303
    assert client.get("/api/me").status_code == 401
    assert client.get("/api/batches", headers={"X-Role": "finance_manager"}).status_code == 401
    assert client.get("/healthz").status_code == 200 and seen == []


def test_the_role_comes_from_the_server_not_the_browser(signed):
    client, seen = signed
    r = sign_in(client)
    assert r.status_code == 303 and "httponly" in r.headers["set-cookie"].lower()
    assert client.get("/api/me").json() == {"managed": True, "name": "asha", "role": "ap_executive"}
    client.post("/api/packs/p1/decisions", json={}, headers={"X-User": "ravi", "X-Role": "finance_manager"})
    assert seen[0].headers.get_list("x-role") == ["ap_executive"] and seen[0].headers.get_list("x-user") == ["asha"]


def test_wrong_passwords_are_refused_and_then_locked(signed):
    client, _ = signed
    assert sign_in(client, "nobody", "x").status_code == 401
    assert [sign_in(client, password="no").status_code for _ in range(11)] == [401] * 10 + [429]
    assert sign_in(client).status_code == 429  # the right password has to wait too
    assert sign_in(client, "ravi", "pw-two").status_code == 303


def test_changed_expired_and_foreign_cookies_do_not_work(signed, monkeypatch):
    client, _ = signed
    sign_in(client)
    good = client.cookies["session"]
    forged = base64.urlsafe_b64encode(b"ravi|99999999999").decode() + "." + good.split(".")[1]
    foreign = Auth(parse_users(USERS)).token(server.auth.users["ravi"])
    for bad in (forged, foreign, "", ".", "x.y"):
        client.cookies.clear()
        client.cookies.set("session", bad)
        assert client.get("/api/me").status_code == 401
    client.cookies.clear()
    client.cookies.set("session", good)
    assert client.get("/api/me").status_code == 200
    monkeypatch.setattr("app.ui.auth.time.time", lambda: 99999999999)
    assert client.get("/api/me").status_code == 401


def test_the_cookie_is_https_only_behind_https_and_sign_out_works(signed):
    client, _ = signed
    r = client.post("/login", data={"name": "asha", "password": "pw-one"}, headers={"X-Forwarded-Proto": "https"})
    assert "secure" in r.headers["set-cookie"].lower()
    sign_in(client)
    client.post("/logout")
    assert client.get("/api/me").status_code == 401


@pytest.mark.parametrize("text", ["asha", "asha:pw", "asha:pw:boss", "asha::ap_executive", " , ", "a b:pw:ap_executive",
                                  "asha:pw:ap_executive,asha:pw2:finance_manager"])
def test_a_mistake_in_web_users_stops_the_server(text):
    with pytest.raises(ValueError):
        parse_users(text)


def test_without_web_users_the_screen_stays_open_for_local_use(web):
    client, _ = web
    assert client.get("/api/me").json() == {"managed": False}
