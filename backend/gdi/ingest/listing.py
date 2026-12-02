"""Turn fetched sitemap / announcement-list pages into feed-like entries for the existing article store (title, link, date, snippet only).
Sitemap entries without a title get one small page fetch each (head metadata only: <title>, og:title, og:description, article:published_time),
newest first, capped per cycle, through the same Fetcher (robots.txt, per-host interval, size cap). Pages are untrusted data."""
import re
from datetime import datetime, timezone
from urllib.parse import urlsplit

from . import channels, htmlkit
from .normalize import canonical_url, clean_text

PAGE_FETCH_CAP = 10          # page fetches per sitemap source per cycle
PAGE_MAX_BYTES = 1048576
_META = re.compile(r"<meta\s+[^>]*>", re.I)
_ATTR = re.compile(r'([\w:-]+)\s*=\s*("([^"]*)"|\'([^\']*)\')')


def to_entry(item: channels.Item) -> dict:
    e = {"link": item.url, "title": item.title, "summary": item.excerpt, "id": item.url}
    if item.published:
        e["published_parsed"] = item.published.astimezone(timezone.utc).utctimetuple()
    return e


def page_meta(html: str) -> dict:
    """Head metadata only (first 200 kB): title, description, published time. No body text is kept."""
    head = html[:200_000]
    out: dict = {}
    m = re.search(r"<title[^>]*>(.*?)</title>", head, re.I | re.S)
    if m:
        out["title"] = clean_text(m.group(1), 400)
    for tag in _META.findall(head):
        a = {k.lower(): (v1 or v2) for k, _, v1, v2 in _ATTR.findall(tag)}
        key = (a.get("property") or a.get("name") or "").lower()
        val = a.get("content")
        if not val:
            continue
        if key == "og:title":
            out["title"] = clean_text(val, 400)
        elif key in ("og:description", "description") and "desc" not in out:
            out["desc"] = clean_text(val, 700)
        elif key in ("article:published_time", "date", "dc.date", "og:updated_time") and "when" not in out:
            out["when"] = channels.parse_when(val)
    return out


def list_entries(content: bytes, url: str, spec: dict, lang: str) -> tuple[list[dict], str | None]:
    items, prob = channels.extract_list(content.decode("utf-8", "replace"), url, spec, lang)
    return [to_entry(i) for i in items], prob


def sitemap_entries(content: bytes, url: str, spec: dict, fetcher, known: set[str], *, cap: int = PAGE_FETCH_CAP) -> tuple[list[dict], str | None]:
    """spec: {url_include: regex (only matching URLs), max_age_days}. Child sitemaps of an index are followed (at most 2, newest names first)."""
    items, kids, prob = channels.parse_sitemap(content, url)
    for kid in sorted(kids, reverse=True)[:2]:
        r = fetcher.fetch(kid, max_bytes=6 * 1048576)
        if r.content:
            more, _, _ = channels.parse_sitemap(r.content, kid)
            items += more
    if not items and prob:
        return [], prob
    inc = re.compile(spec["url_include"]) if spec.get("url_include") else None
    exc = re.compile(spec["url_exclude"]) if spec.get("url_exclude") else None
    keep = [i for i in items if (not inc or inc.search(i.url)) and (not exc or not exc.search(i.url))]
    if not keep:
        return [], "sitemap parsed but no URL matched url_include (site structure changed?)"
    keep.sort(key=lambda i: i.published or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
    out, fetched = [], 0
    for i in keep[:60]:
        try:
            if canonical_url(i.url) in known:
                continue
        except ValueError:
            continue
        if not i.title:
            if fetched >= cap:
                continue
            fetched += 1
            r = fetcher.fetch(i.url, accept="text/html,application/xhtml+xml;q=0.9,*/*;q=0.3", max_bytes=PAGE_MAX_BYTES)
            if not r.content:
                continue
            m = page_meta(r.content.decode("utf-8", "replace"))
            if not m.get("title"):
                continue
            i.title, i.excerpt = m["title"], m.get("desc")
            i.published = m.get("when") or i.published     # the page's own publication time beats sitemap <lastmod> (which tracks edits)
        if i.title and i.published:      # never invent a date: an undated sitemap entry is skipped, not stored as "now"
            out.append(to_entry(i))
    return out, None
