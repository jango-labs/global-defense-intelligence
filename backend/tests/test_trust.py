"""Trusted-device Watchlist session: private-path verification, cookie properties, revocation, CSRF, and that the Bearer token path is unchanged."""
import pytest
from fastapi.testclient import TestClient

from gdi.api import main as api_main
from gdi.api import trust
from gdi.config import settings

TOKEN = {"Authorization": "Bearer test-workspace-token-not-secret"}
BODY = {"name": "Trust test", "items": [{"target_type": "country", "target_ref": "tr"}]}


def proxy(ip="100.64.0.77", login="me@example.test", **kw):
    """A client that looks like the local Tailscale proxy forwarding a request from tailnet address `ip`."""
    c = TestClient(api_main.app, client=("127.0.0.1", 50000), base_url="https://gdi.example.ts.net:8880", **kw)   # the local Tailscale proxy connection
    c.headers.update({"x-forwarded-for": ip, "x-forwarded-proto": "https"})
    if login:
        c.headers["tailscale-user-login"] = login
    return c


@pytest.fixture(autouse=True)
def owner_nodes(monkeypatch, clean_db):
    monkeypatch.setattr(settings(), "trusted_tailscale_logins", "Me@Example.test")      # allow-list (case-insensitive)
    monkeypatch.setattr(trust, "_peer_is_tailscale", lambda port: port == 50000)         # stands in for the lsof check of the connecting process
    api_main.limiter._b.clear()
    trust._cache.clear()


def test_untrusted_requests_are_rejected():
    c = TestClient(api_main.app)
    assert c.post("/api/watch/lists", json=BODY).status_code == 401
    assert c.post("/api/watch/session").status_code == 403           # not the private path
    assert c.get("/api/watch/status").json()["trusted_session"] is False


def test_private_path_session_unlocks_without_a_password():
    c = proxy()
    r = c.post("/api/watch/session", headers={"origin": "https://gdi.example.ts.net:8880"})
    assert r.status_code == 200 and r.json()["private_path"] == "tailscale"
    sc = r.headers["set-cookie"].lower()
    assert "httponly" in sc and "samesite=strict" in sc and "secure" in sc and "path=/api/watch" in sc and "max-age=" in sc
    assert "test-workspace-token" not in r.headers["set-cookie"]               # no token or password in the cookie
    assert c.get("/api/watch/status").json() == {"writable": True, "private_path": "tailscale", "trusted_session": True}
    r2 = c.post("/api/watch/lists", json=BODY, headers={"origin": "https://gdi.example.ts.net:8880"})   # cookie only, no Authorization header
    assert r2.status_code == 201, r2.text
    assert c.get("/api/watch/lists").json()["lists"][0]["name"] == "Trust test"


def test_cookie_alone_is_not_enough_and_forwarded_headers_are_not_trusted():
    c = proxy(); c.post("/api/watch/session"); cookie = c.cookies.get("gdi_trust")
    assert cookie
    # same valid cookie from a public/non-proxy peer carrying forged forwarding headers
    pub = TestClient(api_main.app, client=("203.0.113.9", 4444), cookies={"gdi_trust": cookie}, headers={"x-forwarded-for": "100.64.0.77"})
    assert pub.post("/api/watch/lists", json=BODY).status_code == 401
    assert pub.post("/api/watch/session").status_code == 403
    # valid cookie but Tailscale vouches for a different user (or for no user, as on Funnel)
    other = proxy(login="stranger@example.test"); other.cookies.set("gdi_trust", cookie)
    assert other.post("/api/watch/lists", json=BODY).status_code == 401
    assert other.post("/api/watch/session").status_code == 403
    # Funnel (public) requests are never trusted
    assert proxy(login=None).post("/api/watch/session").status_code == 403
    assert proxy(headers={"tailscale-funnel-request": "?1"}).post("/api/watch/session").status_code == 403


def test_loopback_browser_trusted_only_when_enabled(monkeypatch):
    c = TestClient(api_main.app, client=("127.0.0.1", 5), base_url="http://127.0.0.1:8880")
    assert c.post("/api/watch/session").status_code == 403
    monkeypatch.setattr(settings(), "trust_loopback", True)
    r = c.post("/api/watch/session"); assert r.status_code == 200 and r.json()["private_path"] == "loopback"
    assert "secure" not in r.headers["set-cookie"].lower()                     # plain http on loopback


def test_tampered_or_foreign_cookies_and_csrf_are_rejected():
    c = proxy(); c.post("/api/watch/session"); good = c.cookies.get("gdi_trust")
    for bad in (good[:-3] + "abc", "v1.1.0.aa.bb", "garbage", ""):
        d = proxy(); d.cookies.set("gdi_trust", bad); assert d.post("/api/watch/lists", json=BODY).status_code == 401
    assert c.post("/api/watch/lists", json=BODY, headers={"origin": "https://evil.example"}).status_code == 401    # CSRF: foreign Origin
    assert c.post("/api/watch/session", headers={"origin": "https://evil.example"}).status_code == 403
    assert c.post("/api/watch/lists", json=BODY, headers={"origin": "https://gdi.example.ts.net:8880"}).status_code == 201


def test_lock_and_revoke_all():
    c = proxy(); c.post("/api/watch/session"); cookie = c.cookies.get("gdi_trust")
    assert c.post("/api/watch/lists", json=BODY).status_code == 201
    r = c.post("/api/watch/session/lock"); assert r.status_code == 200 and 'gdi_trust=""' in r.headers["set-cookie"] or "max-age=0" in r.headers["set-cookie"].lower()
    assert c.post("/api/watch/lists", json=BODY).status_code == 401            # this device is locked
    stolen = proxy(); stolen.cookies.set("gdi_trust", cookie)
    assert stolen.post("/api/watch/lists", json=BODY).status_code == 401       # a copy of the locked cookie is dead server-side too
    # another trusted device, then revoke everything
    c2 = proxy(); c2.post("/api/watch/session"); cookie = c2.cookies.get("gdi_trust")      # a second, still-trusted device
    d = proxy(); d.cookies.set("gdi_trust", cookie)
    assert d.post("/api/watch/lists", json=dict(BODY, name="Second device")).status_code == 201
    assert d.post("/api/watch/session/revoke-all").status_code == 200
    e = proxy(); e.cookies.set("gdi_trust", cookie)
    assert e.post("/api/watch/lists", json=BODY).status_code == 401            # old cookie is dead everywhere
    assert proxy().post("/api/watch/session").status_code == 200               # a device can be trusted again afterwards
    assert TestClient(api_main.app).post("/api/watch/session/revoke-all").status_code == 401   # revoking needs authorization


def test_bearer_token_path_and_rate_limit_still_work():
    c = TestClient(api_main.app)
    assert c.post("/api/watch/lists", json=BODY, headers=TOKEN).status_code == 201
    assert c.post("/api/watch/lists", json=BODY, headers={"Authorization": "Bearer wrong"}).status_code == 401
    codes = [proxy().post("/api/watch/session").status_code for _ in range(70)]
    assert 429 in codes                                                          # the write bucket applies to the new endpoints too


def test_allow_list_is_required_and_peer_must_be_tailscale(monkeypatch):
    assert proxy(login="stranger@example.test").post("/api/watch/session").status_code == 403
    monkeypatch.setattr(settings(), "trusted_tailscale_logins", "")
    assert proxy().post("/api/watch/session").status_code == 403                    # empty allow-list: nobody trusted
    monkeypatch.setattr(settings(), "trusted_tailscale_logins", "me@example.test")
    assert proxy().post("/api/watch/session").status_code == 200
    hdrs = {"x-forwarded-for": "100.64.0.77", "tailscale-user-login": "me@example.test"}
    # another local program on 127.0.0.1 (not Tailscale's proxy) copying the headers
    local = TestClient(api_main.app, client=("127.0.0.1", 61000), base_url="https://gdi.example.ts.net:8880", headers=hdrs)
    assert local.post("/api/watch/session").status_code == 403 and local.get("/api/watch/status").json()["private_path"] is None
    # a public peer with forged headers
    liar = TestClient(api_main.app, client=("203.0.113.9", 50000), base_url="https://gdi.example.ts.net:8880", headers=hdrs)
    assert liar.post("/api/watch/session").status_code == 403


def test_peer_process_lookup_parses_lsof(monkeypatch):
    import subprocess
    class R:  # lsof -Fpn output: process 1 owns the client end 127.0.0.1:63348->...:8880, process 2 the server end
        stdout = "p111\nn127.0.0.1:63348->127.0.0.1:8880\np222\nn127.0.0.1:8880->127.0.0.1:63348\n"
    calls = []
    def fake(cmd, **kw):
        calls.append(cmd[0]); r = R()
        if cmd[0].endswith("ps"): r.stdout = "/Applications/Tailscale.app/Contents/PlugIns/IPNExtension.appex/Contents/MacOS/IPNExtension\n" if cmd[2] == "111" else "/usr/bin/curl\n"
        return r
    monkeypatch.undo(); monkeypatch.setattr(subprocess, "run", fake)
    assert trust._peer_process(63348).endswith("IPNExtension") and trust._peer_process(1) is None
    trust._cache.clear(); monkeypatch.setattr(trust, "_peer_process", lambda port: "/usr/bin/curl")
    assert trust._peer_is_tailscale(9) is False
    trust._cache.clear(); monkeypatch.setattr(trust, "_peer_process", lambda port: "/Applications/Tailscale.app/Contents/PlugIns/IPNExtension.appex/Contents/MacOS/IPNExtension")
    assert trust._peer_is_tailscale(9) is True
