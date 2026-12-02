"""Permitted discovery/ingestion channels beyond RSS: sitemaps, announcement list pages (declarative selector spec) and feed autodiscovery.
Everything here is pure parsing of already-fetched bytes (the Fetcher enforces robots.txt, rate limits and size caps), so it can be tested offline.
Page text is untrusted data: it is parsed, never executed, and instruction-like text in it has no effect."""
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit

from . import htmlkit
from .normalize import clean_text

MONTHS = {  # month names (lowercase, accents kept) -> English, so spec formats can use %B / %b
    "es": "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre",
    "fr": "janvier février mars avril mai juin juillet août septembre octobre novembre décembre",
    "de": "januar februar märz april mai juni juli august september oktober november dezember",
    "pt": "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro",
    "it": "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre",
    "nl": "januari februari maart april mei juni juli augustus september oktober november december",
    "pl": "stycznia lutego marca kwietnia maja czerwca lipca sierpnia września października listopada grudnia",
    "sv": "januari februari mars april maj juni juli augusti september oktober november december",
    "no": "januar februar mars april mai juni juli august september oktober november desember",
    "fi": "tammikuuta helmikuuta maaliskuuta huhtikuuta toukokuuta kesäkuuta heinäkuuta elokuuta syyskuuta lokakuuta marraskuuta joulukuuta",
    "tr": "ocak şubat mart nisan mayıs haziran temmuz ağustos eylül ekim kasım aralık",
    "id": "januari februari maret april mei juni juli agustus september oktober november desember",
}
EN = "January February March April May June July August September October November December".split()
_MONTH_MAP: dict[str, str] = {}
for _l, _names in MONTHS.items():
    for _i, _n in enumerate(_names.split()):
        _MONTH_MAP.setdefault(_n, EN[_i])
_MONTH_MAP["setiembre"] = "September"


def parse_when(raw: str | None, formats: list[str] | None = None) -> datetime | None:
    """ISO first, then the spec's strptime formats after translating month names to English. Returns aware UTC or None (never guesses a date)."""
    if not raw:
        return None
    t = raw.strip()
    try:
        if re.match(r"^\d{4}-\d{2}-\d{2}", t):
            if "T" in t:
                d = datetime.fromisoformat(t.replace("Z", "+00:00"))
                return d.astimezone(timezone.utc) if d.tzinfo else d.replace(tzinfo=timezone.utc)
            return datetime.fromisoformat(t[:10]).replace(tzinfo=timezone.utc)
    except ValueError:
        pass
    low = t.lower()
    for k in sorted(_MONTH_MAP, key=len, reverse=True):
        if k in low:
            low = re.sub(rf"\b{re.escape(k)}\b", _MONTH_MAP[k], low)
            break
    low = re.sub(r"\b(de|del|of|den|der|um|am|le|el|em|à|às|a las|o|r\.)\b", " ", low)
    low = re.sub(r"\s+", " ", low).strip().title()
    for f in formats or []:
        try:
            return datetime.strptime(low, f).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


@dataclass
class Item:
    url: str
    title: str
    published: datetime | None
    excerpt: str | None = None
    meta: dict = field(default_factory=dict)


# ---------------- sitemaps ----------------
def _gunzip(content: bytes, cap: int = 12 * 1048576) -> bytes | None:
    import gzip
    import zlib
    if content[:2] != b"\x1f\x8b":
        return content
    try:
        d = zlib.decompressobj(16 + zlib.MAX_WBITS)
        out = d.decompress(content, cap)
        return out if not d.unconsumed_tail else None    # larger than the cap after inflation: refuse (decompression bomb)
    except (zlib.error, OSError):
        return None


def _safe_xml(content: bytes) -> ET.Element | None:
    content = _gunzip(content)
    if content is None:
        return None
    if b"<!ENTITY" in content[:4096] or b"<!DOCTYPE" in content[:4096] and b"ENTITY" in content:
        return None   # entity expansion is never needed for a sitemap
    try:
        return ET.fromstring(content)
    except ET.ParseError:
        return None


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_sitemap(content: bytes, base: str) -> tuple[list[Item], list[str], str | None]:
    """Returns (items, child_sitemaps, problem). Only URLs on the sitemap's own host are kept. News sitemaps supply title and date; plain ones lastmod."""
    root = _safe_xml(content)
    if root is None:
        return [], [], "unparseable or unsafe sitemap xml"
    host = urlsplit(base).netloc.lower().removeprefix("www.")
    items: list[Item] = []
    kids: list[str] = []
    kind = _local(root.tag)
    for el in root:
        loc = None
        lastmod = None
        title = None
        pub = None
        for c in el.iter():
            n = _local(c.tag)
            if n == "loc" and c.text and loc is None:
                loc = c.text.strip()
            elif n == "lastmod" and c.text:
                lastmod = c.text
            elif n == "publication_date" and c.text:
                pub = c.text
            elif n == "title" and c.text:
                title = c.text
        if not loc:
            continue
        url = urljoin(base, loc)
        if urlsplit(url).netloc.lower().removeprefix("www.") != host or not url.startswith("https://") and not url.startswith("http://"):
            continue
        if kind == "sitemapindex":
            kids.append(url)
        else:
            items.append(Item(url=url, title=clean_text(title, 400) if title else "", published=parse_when(pub or lastmod), meta={"lastmod": lastmod}))
    return items, kids, None


# ---------------- announcement list pages ----------------
def extract_list(html: str, base_url: str, spec: dict, lang: str = "en", limit: int = 50) -> tuple[list[Item], str | None]:
    """spec: {item: css, link: css (default 'a'), title: css (default link), date: css, date_attr: attr or null, date_formats: [strptime...], excerpt: css, url_prefix: str}
    A page that yields no items is reported as a problem (the selectors rotted), never silently as 'no news'."""
    try:
        root = htmlkit.parse(html)
        nodes = htmlkit.select(root, spec["item"], limit * 2)
    except (ValueError, KeyError) as e:
        return [], f"bad selector spec: {e}"
    out: list[Item] = []
    seen: set[str] = set()
    for n in nodes:
        a = htmlkit.select_one(n, spec.get("link", "a")) or (n if n.tag == "a" else None)
        href = a.attrs.get("href") if a else None
        if not href or href.startswith(("#", "javascript:", "mailto:")):
            continue
        url = urljoin(base_url, href)
        if spec.get("url_prefix") and not url.startswith(spec["url_prefix"]):
            continue
        if urlsplit(url).scheme not in ("http", "https") or url in seen:
            continue
        tn = htmlkit.select_one(n, spec["title"]) if spec.get("title") else a
        title = clean_text((tn.text() if tn else "") or (a.attrs.get("title") if a else ""), 400)
        if not title:
            continue
        pub = None
        if spec.get("date"):
            dn = htmlkit.select_one(n, spec["date"])
            if dn:
                raw = dn.attrs.get(spec["date_attr"]) if spec.get("date_attr") else (dn.attrs.get("datetime") or dn.text())
                pub = parse_when(raw, spec.get("date_formats"))
        ex = None
        if spec.get("excerpt"):
            en = htmlkit.select_one(n, spec["excerpt"])
            ex = clean_text(en.text(), 700) if en else None
        seen.add(url)
        out.append(Item(url=url, title=title, published=pub, excerpt=ex))
        if len(out) >= limit:
            break
    if not out:
        return [], f"no items matched selector {spec.get('item')!r} (page changed, blocked or JavaScript-rendered?)"
    return out, None


# ---------------- feed autodiscovery ----------------
def discover_feeds(html: str, base_url: str) -> list[str]:
    """<link rel=alternate type=rss/atom> entries on the same site."""
    root = htmlkit.parse(html)
    host = urlsplit(base_url).netloc.lower().removeprefix("www.")
    out = []
    for n in htmlkit.select(root, "link", 200):
        t = (n.attrs.get("type") or "").lower()
        if "alternate" in (n.attrs.get("rel") or "").lower() and ("rss" in t or "atom" in t) and n.attrs.get("href"):
            u = urljoin(base_url, n.attrs["href"])
            if urlsplit(u).netloc.lower().removeprefix("www.") == host and u not in out:
                out.append(u)
    return out
