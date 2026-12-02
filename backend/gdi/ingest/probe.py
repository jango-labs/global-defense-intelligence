"""Discovery probes (Phase 5C-2a). A probe asks, politely and read-only, which permitted channel a site offers: robots.txt state, feed autodiscovery,
sitemaps and a declared announcement list page. Every probe is recorded in `source_probes` with a decision and a reason. Nothing is worked around:
a 401/403/429, a robots disallow or an unreachable robots.txt ends the probe for that channel; unreachable robots.txt is queued for retry with backoff."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import feedparser
from sqlalchemy import text

from . import channels
from .fetch import Fetcher
from .normalize import parse_entry_date

RETRY_DAYS = (1, 2, 4, 7, 14)
SITEMAP_MAX = 6 * 1048576


@dataclass
class Probe:
    source_key: str
    channel: str = "none"
    url: str | None = None
    robots_state: str = "allowed"
    http_status: int | None = None
    items_found: int | None = None
    newest_item_at: datetime | None = None
    decision: str = "reject"
    reason: str = ""
    retry_after: datetime | None = None
    sitemap_url: str | None = None
    feed_urls: list[str] = field(default_factory=list)


def _origin(url: str) -> str:
    p = urlsplit(url)
    return f"{p.scheme}://{p.netloc}"


def robots_state(f: Fetcher, url: str) -> tuple[str, str | None]:
    """('allowed'|'disallowed'|'unreachable'|'error-5xx'|'unavailable-4xx', reason)."""
    ok = f.robots.allowed(f.client, url, f.ua)
    st = f.robots.state.get(_origin(url), "allowed")
    if st in ("unreachable", "error-5xx"):
        return st, f.robots.reason.get(_origin(url))
    if not ok:
        return "disallowed", f.robots.reason.get(_origin(url))
    return st, None


def _retry_after(prior_retries: int, now: datetime) -> datetime:
    return now + timedelta(days=RETRY_DAYS[min(prior_retries, len(RETRY_DAYS) - 1)])


def probe_source(f: Fetcher, key: str, homepage: str, *, feeds: list[str] | None = None, sitemap_url: str | None = None,
                 list_url: str | None = None, selectors: dict | None = None, lang: str = "en", prior_retries: int = 0,
                 now: datetime | None = None) -> Probe:
    now = now or datetime.now(timezone.utc)
    p = Probe(key)
    st, why = robots_state(f, homepage)
    p.robots_state = st
    if st in ("unreachable", "error-5xx"):
        p.decision, p.reason, p.retry_after = "retry", f"{why}; no request made, will retry", _retry_after(prior_retries, now)
        return p
    if st == "disallowed":
        p.decision, p.reason = "reject", "robots.txt disallows automated access to the site's pages"
        return p
    tried: list[str] = []

    # 1. feeds: declared guesses, then <link rel=alternate> on the homepage
    cands = list(feeds or [])
    home = f.fetch(homepage, accept="text/html,application/xhtml+xml;q=0.9,*/*;q=0.3", max_bytes=2 * 1048576)
    p.http_status = home.status
    if home.error_kind == "http" and home.status in (401, 403, 429):
        p.decision, p.reason = "reject", f"HTTP {home.status}: access denied or rate-limited for automated clients (bot protection or authentication); not circumvented"
        return p
    if home.content:
        try:
            cands += [u for u in channels.discover_feeds(home.content.decode("utf-8", "replace"), homepage) if u not in cands]
        except Exception as e:  # noqa: BLE001 - a broken page must not break the probe
            tried.append(f"autodiscovery failed: {type(e).__name__}")
    for u in cands[:6]:
        r = f.fetch(u)
        if r.content:
            fp = feedparser.parse(r.content)
            if fp.entries:
                dates = [parse_entry_date(e, now)[0] for e in fp.entries if not parse_entry_date(e, now)[1]]
                p.channel, p.url, p.items_found, p.http_status = "rss", u, len(fp.entries), r.status
                p.newest_item_at = max(dates) if dates else None
                p.decision, p.reason = "adopt", f"RSS/Atom feed with {len(fp.entries)} items" + ("" if dates else " (no usable dates)")
                p.feed_urls = [u]
                return p
        tried.append(f"feed {u}: {r.error or 'no entries'}")

    # 2. sitemap (declared, listed in robots.txt, or /sitemap.xml)
    sm_cands = [sitemap_url] if sitemap_url else (f.robots.sitemaps.get(_origin(homepage)) or [])[:2] + [_origin(homepage) + "/sitemap.xml"]
    for u in [c for c in sm_cands if c][:3]:
        r = f.fetch(u, max_bytes=SITEMAP_MAX)
        if not r.content:
            tried.append(f"sitemap {u}: {r.error or 'empty'}")
            continue
        items, kids, prob = channels.parse_sitemap(r.content, u)
        if kids and not items:     # an index: look at the newest-named child sitemaps (at most 2)
            for kid in sorted(kids, reverse=True)[:2]:
                rk = f.fetch(kid, max_bytes=SITEMAP_MAX)
                if rk.content:
                    more, _, _ = channels.parse_sitemap(rk.content, kid)
                    items += more
                    u = kid if more else u
            if not items:
                tried.append(f"sitemap index {u}: {len(kids)} child sitemaps, none readable")
                continue
        dated = [i.published for i in items if i.published]
        if items and dated:
            p.channel, p.url, p.items_found, p.newest_item_at, p.http_status, p.sitemap_url = "sitemap", u, len(items), max(dated), r.status, u
            p.decision, p.reason = "adopt", f"sitemap with {len(items)} URLs, {len(dated)} dated"
            return p
        tried.append(f"sitemap {u}: {prob or 'no dated entries'}")

    # 3. declared announcement list page
    if list_url and selectors:
        st2, _ = robots_state(f, list_url)
        if st2 != "allowed" and st2 != "unavailable-4xx":
            tried.append(f"list page {list_url}: robots {st2}")
        else:
            r = f.fetch(list_url, accept="text/html,application/xhtml+xml;q=0.9,*/*;q=0.3", max_bytes=2 * 1048576)
            if r.content:
                items, prob = channels.extract_list(r.content.decode("utf-8", "replace"), list_url, selectors, lang)
                if items:
                    dated = [i.published for i in items if i.published]
                    p.channel, p.url, p.items_found, p.http_status = "html-list", list_url, len(items), r.status
                    p.newest_item_at = max(dated) if dated else None
                    p.decision = "adopt" if dated else "reject"
                    p.reason = f"announcement list: {len(items)} items, {len(dated)} dated" + ("" if dated else "; no dates parsed, not adopted")
                    return p
                tried.append(f"list page {list_url}: {prob}")
            else:
                tried.append(f"list page {list_url}: {r.error}")
    p.decision = "reject"
    p.reason = "no permitted automated channel found: " + ("; ".join(tried)[:600] if tried else "no feed, sitemap or declared list page")
    return p


def record(s, p: Probe) -> None:
    s.execute(text("""insert into source_probes (source_key, at, channel, url, robots_state, http_status, items_found, newest_item_at, decision, reason, retry_after)
                      values (:k, clock_timestamp(), :c, :u, :r, :h, :n, :nw, :d, :why, :ra)"""),
              {"k": p.source_key, "c": p.channel, "u": p.url, "r": p.robots_state, "h": p.http_status, "n": p.items_found, "nw": p.newest_item_at,
               "d": p.decision, "why": p.reason[:1000], "ra": p.retry_after})
    s.execute(text("update sources set robots_checked_at = now() where key = :k"), {"k": p.source_key})


def retries_due(s, now: datetime | None = None) -> list[tuple[str, int]]:
    """Sources whose latest probe was a 'retry' (robots unreachable) and is now due, with the number of earlier retries (for backoff)."""
    now = now or datetime.now(timezone.utc)
    rows = s.execute(text("""select source_key, count(*) filter (where decision = 'retry') n,
                                    (array_agg(decision order by at desc, id desc))[1] latest, (array_agg(retry_after order by at desc, id desc))[1] ra
                             from source_probes group by 1""")).all()
    return [(r.source_key, r.n) for r in rows if r.latest == "retry" and r.ra and r.ra <= now]


def latest_probes(s) -> dict[str, dict]:
    rows = s.execute(text("""select distinct on (source_key) source_key, at, channel, url, robots_state, http_status, items_found, decision, reason, retry_after
                             from source_probes order by source_key, at desc, id desc""")).mappings().all()
    return {r["source_key"]: dict(r) for r in rows}
