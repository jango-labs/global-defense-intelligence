"""Trusted-device sessions for the personal Watchlist (replaces re-entering the workspace token on every device/origin).

How it stays safe
* Authorization is still server-side. A cookie alone is never enough: every request must ALSO arrive over the private Tailscale path, verified per request.
* Private path = the request came through `tailscale serve` (the app listens only on 127.0.0.1, so that is the only way a remote request arrives) and
  Tailscale itself vouches for the caller: serve sets `Tailscale-User-Login` and `X-Forwarded-For` and OVERWRITES any client-supplied copies (verified
  live: forged values sent through the tailnet URL were replaced). The login must be on the allow-list GDI_TRUSTED_TAILSCALE_LOGINS (empty = nobody is
  trusted). Public Funnel requests carry no user login and are refused. The connection itself must come from Tailscale's own proxy process (checked with
  lsof, so another local program copying the headers is ignored); this needs uvicorn to run with --no-proxy-headers so the true peer port is visible.
  A plain loopback browser on the Mac is trusted only if GDI_TRUST_LOOPBACK=true (off by default).
* The cookie is HttpOnly, SameSite=Strict, Secure over https, scoped to /api/watch, signed (HMAC) with a key derived from the workspace token, and carries
  no password or token. Rotating the workspace token or calling revoke-all invalidates every device at once; "lock" removes this device's cookie.
* Cookie-authenticated writes also require a same-origin Origin header when one is sent (CSRF).
* The existing Bearer workspace token keeps working (scripts, tests, untrusted paths) and is unchanged.
"""
import hashlib
import hmac
import json
import secrets
import threading
import time
from datetime import datetime, timezone

from fastapi import HTTPException, Request, Response
from sqlalchemy import text

from ..config import settings
from ..db import session

COOKIE = "gdi_trust"
LIFETIME_S = 365 * 86400          # sliding: refreshed on use once older than a week
REFRESH_S = 7 * 86400
LOOPBACK = ("127.0.0.1", "::1")
PORT = 8880   # the app's listening port (scripts/install.sh)
LOOPBACK = ("127.0.0.1", "::1")
PORT = 8880   # the app's listening port (scripts/install.sh)
_lock = threading.Lock()
_cache: dict = {}


def _cached(key, ttl, fn):
    now = time.monotonic()
    with _lock:
        hit = _cache.get(key)
        if hit and now - hit[0] < ttl:
            return hit[1]
    val = fn()
    with _lock:
        _cache[key] = (now, val)
    return val


def _peer_process(port: int) -> str | None:
    """Executable path of the local process that owns the client end of the connection from 127.0.0.1:`port` to this server (via lsof), else None."""
    import os
    import subprocess
    try:
        out = subprocess.run(["/usr/sbin/lsof", "-nP", "-iTCP@127.0.0.1:%d" % PORT, "-sTCP:ESTABLISHED", "-Fpn"], capture_output=True, text=True, timeout=3).stdout
    except (subprocess.SubprocessError, OSError):
        return None
    pid = None
    for line in out.splitlines():
        if line.startswith("p"):
            pid = line[1:]
        elif line.startswith("n") and pid and line[1:].startswith(f"127.0.0.1:{port}->"):
            try:
                return subprocess.run(["/bin/ps", "-p", pid, "-o", "comm="], capture_output=True, text=True, timeout=3).stdout.strip() or None
            except (subprocess.SubprocessError, OSError):
                return None
    return None


TAILSCALE_PREFIXES = ("/Applications/Tailscale.app/", "/usr/local/bin/tailscaled", "/opt/homebrew/bin/tailscaled", "/usr/sbin/tailscaled")


def _peer_is_tailscale(port: int) -> bool:
    """True when the connection comes from Tailscale's own proxy process, not from some other local program that merely copies its headers."""
    exe = _cached(("peer", port), 15, lambda: _peer_process(port))
    return bool(exe) and exe.startswith(TAILSCALE_PREFIXES)


def allowed_logins() -> set[str]:
    return {x.strip().lower() for x in settings().trusted_tailscale_logins.split(",") if x.strip()}


def trusted_via(request: Request) -> str | None:
    """'tailscale' | 'loopback' | None (see module docstring)."""
    if request.headers.get("tailscale-funnel-request"):
        return None
    host = request.client.host if request.client else ""
    xff = request.headers.get("x-forwarded-for")
    if not xff:
        return "loopback" if host in LOOPBACK and settings().trust_loopback else None
    if host not in LOOPBACK or not request.client or not _peer_is_tailscale(request.client.port):
        return None                                   # not the local Tailscale proxy: copied headers from any other program or host are ignored
    login = (request.headers.get("tailscale-user-login") or "").strip().lower()
    return "tailscale" if login and login in allowed_logins() else None


# ---- signed session cookie (stateless; revocation by epoch) ----
def _key() -> bytes | None:
    tok = settings().workspace_token
    return hashlib.sha256(b"gdi-trust-v1|" + tok.encode()).digest() if tok else None


def _epoch() -> int:
    def read():
        with session() as s:
            v = s.execute(text("select value from settings where key = 'trust.epoch'")).scalar()
        return int(v["n"]) if v else 0
    return _cached("epoch", 20, read)


def bump_epoch() -> None:
    with session() as s:
        s.execute(text("""insert into settings (key, value) values ('trust.epoch', cast(:v as jsonb))
                          on conflict (key) do update set value = jsonb_build_object('n', coalesce((settings.value->>'n')::int, 0) + 1), updated_at = now()"""), {"v": json.dumps({"n": 1})})
    with _lock:
        _cache.pop("epoch", None)


def _revoked() -> set[str]:
    def read():
        with session() as s:
            v = s.execute(text("select value from settings where key = 'trust.revoked'")).scalar()
        return set(v["n"]) if v else set()
    return _cached("revoked", 5, read)


def revoke_cookie(value: str | None) -> None:
    """Server-side revoke of one device's cookie (Lock): its nonce goes on a deny-list, so a copied cookie stops working immediately."""
    ok, _ = cookie_valid(value)
    if not ok:
        return
    nonce = value.split(".")[3]
    with session() as s:
        cur = s.execute(text("select value from settings where key = 'trust.revoked'")).scalar()
        items = ((cur or {}).get("n") or [])[-199:] + [nonce]      # old entries age out together with the cookie lifetime; epoch bump clears the rest
        s.execute(text("""insert into settings (key, value) values ('trust.revoked', cast(:v as jsonb))
                          on conflict (key) do update set value = excluded.value, updated_at = now()"""), {"v": json.dumps({"n": items})})
    with _lock:
        _cache.pop("revoked", None)


def make_cookie() -> str:
    key = _key()
    assert key
    body = f"{int(time.time())}.{_epoch()}.{secrets.token_hex(12)}"
    return f"v1.{body}.{hmac.new(key, body.encode(), hashlib.sha256).hexdigest()}"


def cookie_valid(value: str | None) -> tuple[bool, bool]:
    """(valid, should_refresh)"""
    key = _key()
    if not value or not key:
        return False, False
    try:
        v, issued, epoch, nonce, sig = value.split(".")
        body = f"{issued}.{epoch}.{nonce}"
        if v != "v1" or not hmac.compare_digest(sig, hmac.new(key, body.encode(), hashlib.sha256).hexdigest()):
            return False, False
        age = time.time() - int(issued)
        if age < 0 or age > LIFETIME_S or int(epoch) != _epoch() or nonce in _revoked():
            return False, False
        return True, age > REFRESH_S
    except ValueError:
        return False, False


def set_cookie(resp: Response, request: Request) -> None:
    secure = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    resp.set_cookie(COOKIE, make_cookie(), max_age=LIFETIME_S, path="/api/watch", httponly=True, samesite="strict", secure=secure)


def clear_cookie(resp: Response) -> None:
    resp.delete_cookie(COOKIE, path="/api/watch")


def same_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    if not origin or origin == "null":
        return origin is None
    host = request.headers.get("host", "")
    return origin.split("://", 1)[-1] == host


def session_ok(request: Request) -> bool:
    """A valid signed cookie AND a verified private path (AND same-origin for state-changing calls)."""
    ok, _ = cookie_valid(request.cookies.get(COOKIE))
    if not ok or trusted_via(request) is None:
        return False
    return request.method in ("GET", "HEAD") or same_origin(request)


def require_private_path(request: Request) -> str:
    via = trusted_via(request)
    if via is None:
        raise HTTPException(403, "This device is not on the private access path, so it cannot be trusted automatically. Use the workspace token.")
    return via
