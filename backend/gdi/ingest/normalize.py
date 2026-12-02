"""Pure normalization helpers for feed items (no I/O; unit-tested)."""
import calendar
import hashlib
import html
import re
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = re.compile(r"^(utm_[a-z]+|fbclid|gclid|mc_cid|mc_eid|ref|ref_src|cmpid|campaign|source|src|igshid|spm|_hsenc|_hsmi|oref)$", re.I)
TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
BOILERPLATE = re.compile(r"(This article was originally published on \S+\.?)|(The post .{1,300}? appeared first on .{1,120}?\.?$)|(\[(?:…|\.\.\.)\]\s*$)|(Continue reading.*$)|(Read more.*$)", re.I | re.S)


def canonical_url(url: str) -> str:
    """Lower-case scheme/host, drop fragments, default ports, tracking parameters and trailing slashes; force https."""
    url = (url or "").strip()
    p = urlsplit(url)
    if not p.scheme or not p.netloc:
        raise ValueError(f"not an absolute URL: {url!r}")
    scheme = "https" if p.scheme.lower() in ("http", "https") else p.scheme.lower()
    host = p.hostname.lower() if p.hostname else ""
    if host.startswith("www."):
        host = host[4:]
    port = f":{p.port}" if p.port and p.port not in (80, 443) else ""
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=False) if not TRACKING_PARAMS.match(k)]
    q.sort()
    path = re.sub(r"/{2,}", "/", p.path or "/")
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    return urlunsplit((scheme, host + port, path, urlencode(q), ""))


def clean_text(s: str | None, max_chars: int | None = None) -> str | None:
    if not s:
        return None
    s = html.unescape(TAG_RE.sub(" ", s))
    s = WS_RE.sub(" ", s).strip()
    s = BOILERPLATE.sub("", s).strip()
    if not s:
        return None
    if max_chars and len(s) > max_chars:
        cut = s[:max_chars]
        # prefer ending at a sentence boundary
        dot = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
        s = cut[: dot + 1] if dot > max_chars * 0.5 else cut.rsplit(" ", 1)[0] + "…"
    return s


def title_key(title: str) -> str:
    t = html.unescape(title or "").lower()
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = WS_RE.sub(" ", t).strip()
    return hashlib.sha256(t.encode()).hexdigest()


def parse_entry_date(entry: dict, now: datetime | None = None) -> tuple[datetime, bool]:
    """Return (UTC datetime, estimated). Prefers published, then updated; rejects dates far in the future;
    falls back to `now` (first-seen time) and marks it as estimated."""
    now = now or datetime.now(timezone.utc)
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        st = entry.get(key)
        if st:
            try:
                dt = datetime.fromtimestamp(calendar.timegm(st), tz=timezone.utc)
            except (OverflowError, ValueError, TypeError):
                continue
            if dt > now + timedelta(hours=6):  # clock skew / bogus future dates
                continue
            if dt.year < 1995:
                continue
            return dt, False
    for key in ("published", "updated"):
        raw = entry.get(key)
        if raw:
            try:
                dt = parsedate_to_datetime(raw)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                dt = dt.astimezone(timezone.utc)
                if dt <= now + timedelta(hours=6):
                    return dt, False
            except (TypeError, ValueError):
                pass
    return now, True


def entry_image(entry: dict) -> str | None:
    for key in ("media_content", "media_thumbnail"):
        for m in entry.get(key) or []:
            u = m.get("url")
            if u and u.startswith("https://") and (m.get("medium") in (None, "image") or re.search(r"\.(jpe?g|png|webp)(\?|$)", u, re.I)):
                return u
    for l in entry.get("links") or []:
        if l.get("rel") == "enclosure" and str(l.get("type", "")).startswith("image") and str(l.get("href", "")).startswith("https://"):
            return l["href"]
    return None


def content_hash(*parts: str | None) -> str:
    return hashlib.sha256("\x1f".join(p or "" for p in parts).encode()).hexdigest()
