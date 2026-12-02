# Watchlist access: trusted devices

The Watchlist is read-open (anyone who can reach the portal can read lists and alerts) and write-protected on the server. Writes need either the
**workspace token** (Bearer, unchanged) or a **trusted-device session** that is only issued and honoured on the private Tailscale path.

## Why the prompt kept appearing
The token was kept in `localStorage`, which is per browser origin: every new origin (`127.0.0.1:8880`, the tailnet name, another device) or cleared
browser asked again, and any 401 wiped it. The token is no longer persisted anywhere in the page.

## How a trusted device works
1. Opening Watch calls `GET /api/watch/status`. If the request arrived over the private path, the page calls `POST /api/watch/session` and the server sets the
   `gdi_trust` cookie (HttpOnly, Secure, SameSite=Strict, path `/api/watch`, 1 year sliding). No password is shown.
2. Writes (`POST/PUT/DELETE /api/watch/*`) are authorised by the cookie **and** a fresh check of the private path on every request, plus a same-origin check.
3. The cookie is an HMAC-signed value (issue time, epoch, nonce) keyed from the workspace token. It contains no token or password.

## What counts as the private path
`Tailscale-User-Login` (set by `tailscale serve`, which overwrites any client-supplied value; verified live) must be on `GDI_TRUSTED_TAILSCALE_LOGINS`
(comma-separated; empty trusts nobody), the request must not be a Funnel request, **and** the TCP peer must be Tailscale's own proxy process
(`IPNExtension`, found with `lsof`), so another program on the Mac that copies the headers is rejected. For this the API runs with `--no-proxy-headers`.
A plain loopback browser is trusted only with `GDI_TRUST_LOOPBACK=true` (default off); on localhost use the token.

## Lock and revoke
* **Lock** (Watch panel): removes the cookie and puts that cookie on a server-side deny-list, so a copy stops working immediately. The lock persists across
  refreshes until you press *Unlock this device*.
* **Sign out all devices**: bumps a server epoch; every issued cookie becomes invalid (requires an authorised session or the token).
* Rotating `GDI_WORKSPACE_TOKEN` also invalidates every session.

## Limits
* Tailnet-only: the route stays tailnet-only (no Funnel). If Funnel is ever enabled, public requests have no user login and are refused.
* Another process running as the same macOS user can read `~/GDIState/gdi.env`; the design does not defend against that.
* The allow-list holds the owner's Tailscale login (not a secret) in `~/GDIState/gdi.env`.
