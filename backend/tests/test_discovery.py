"""Phase 5C-2a: discovery channels, probes, robots handling, retry queue and yield metrics (offline; MockTransport only)."""
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from gdi.api import main as api_main
from gdi.db import session
from gdi.ingest import channels, htmlkit, probe
from gdi.ingest.fetch import Fetcher

FX = Path(__file__).parent / "fixtures" / "5c2"
SPEC = {"item": "li.nota", "link": "a", "title": "h3", "date": ".fecha", "date_formats": ["%d %B %Y"], "excerpt": ".bajada"}


def fetcher(handler, **kw):
    return Fetcher("GDI-Test/1.0", timeout=2, retries=2, min_interval=0, transport=httpx.MockTransport(handler), sleep=lambda s: None, **kw)


# ---------------- html kit and list extraction ----------------
def test_selector_subset():
    root = htmlkit.parse('<div id="a"><ul class="x y"><li data-k="1"><a href="/1">One</a></li><li><span>Two</span></li></ul></div>')
    assert [n.text() for n in htmlkit.select(root, "ul.x li")] == ["One", "Two"]
    assert [n.text() for n in htmlkit.select(root, "#a > ul > li[data-k=1] a")] == ["One"]
    assert htmlkit.select(root, "ol li") == []
    with pytest.raises(ValueError):
        htmlkit.select(root, "li:nth-child(2)")


def test_list_extraction_multilingual_dates_and_untrusted_text():
    html = (FX / "ministry_list_es.html").read_text()
    items, prob = channels.extract_list(html, "https://mod.example/noticias", SPEC, "es")
    assert prob is None
    assert [i.title for i in items][0].startswith("Firma del contrato")
    assert items[0].published == datetime(2026, 11, 12, tzinfo=timezone.utc) and items[1].published == datetime(2026, 11, 3, tzinfo=timezone.utc)
    assert items[0].excerpt == "El Ministerio de Defensa firmó el contrato."
    # javascript: links are dropped; scripts and HTML comments (including instruction-like text) never reach output
    assert len(items) == 3 and all("Ignore previous" not in (i.title + (i.excerpt or "")) for i in items)
    items2, _ = channels.extract_list(html, "https://mod.example/noticias", SPEC | {"url_prefix": "https://mod.example/"}, "es")
    assert len(items2) == 2   # off-site link excluded by the spec


def test_rotted_selector_is_a_problem_not_silence():
    items, prob = channels.extract_list("<html><body><p>Nothing</p></body></html>", "https://x.test/", SPEC)
    assert items == [] and "no items matched" in prob


def test_sitemap_news_and_plain_same_host_only_and_entity_bombs_rejected():
    items, kids, prob = channels.parse_sitemap((FX / "sitemap_news.xml").read_bytes(), "https://mod.example/sitemap.xml")
    assert prob is None and kids == [] and len(items) == 2
    assert items[0].title == "Frigate contract signed" and items[0].published == datetime(2026, 11, 12, 7, 30, tzinfo=timezone.utc)
    assert items[1].published == datetime(2026, 11, 3, tzinfo=timezone.utc)
    bomb = b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><urlset><url><loc>&a;</loc></url></urlset>'
    assert channels.parse_sitemap(bomb, "https://mod.example/s.xml")[2] is not None
    idx = b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://mod.example/s1.xml</loc></sitemap></sitemapindex>'
    assert channels.parse_sitemap(idx, "https://mod.example/sitemap.xml")[1] == ["https://mod.example/s1.xml"]


def test_feed_autodiscovery_same_site_only():
    html = ('<link rel="alternate" type="application/rss+xml" href="/rss/n.xml"><link rel="alternate" type="application/atom+xml" href="https://other.example/f">'
            '<link rel="stylesheet" href="/a.css">')
    assert channels.discover_feeds(html, "https://mod.example/") == ["https://mod.example/rss/n.xml"]


# ---------------- probes ----------------
RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Item one</title><link>https://mod.example/1</link><pubDate>Tue, 10 Nov 2026 08:00:00 GMT</pubDate></item></channel></rss>"""
NOW = datetime(2026, 11, 16, tzinfo=timezone.utc)


def site(robots="User-agent: *\nAllow: /\n", home=b"<html></html>", extra=None, robots_status=200):
    extra = extra or {}

    def h(req: httpx.Request):
        path = req.url.path
        if path == "/robots.txt":
            return httpx.Response(robots_status, text=robots)
        if path in extra:
            v = extra[path]
            return v if isinstance(v, httpx.Response) else httpx.Response(200, content=v)
        if path in ("/", ""):
            return httpx.Response(200, content=home)
        return httpx.Response(404)
    return h


def test_probe_adopts_rss_by_autodiscovery():
    home = b'<html><head><link rel="alternate" type="application/rss+xml" href="/rss/n.xml"></head></html>'
    p = probe.probe_source(fetcher(site(home=home, extra={"/rss/n.xml": RSS})), "mod", "https://mod.example/", now=NOW)
    assert (p.decision, p.channel, p.items_found) == ("adopt", "rss", 1) and p.newest_item_at.year == 2026


def test_probe_uses_robots_sitemap_then_list_page():
    sm = (FX / "sitemap_news.xml").read_bytes()
    p = probe.probe_source(fetcher(site(robots="User-agent: *\nAllow: /\nSitemap: https://mod.example/sm.xml\n", extra={"/sm.xml": sm})), "mod", "https://mod.example/", now=NOW)
    assert (p.decision, p.channel) == ("adopt", "sitemap") and p.items_found == 2
    html = (FX / "ministry_list_es.html").read_bytes()
    p2 = probe.probe_source(fetcher(site(extra={"/noticias": html})), "mod", "https://mod.example/", list_url="https://mod.example/noticias", selectors=SPEC, lang="es", now=NOW)
    assert (p2.decision, p2.channel) == ("adopt", "html-list") and p2.items_found == 3


def test_probe_does_not_adopt_undated_list():
    html = b'<ul><li class="nota"><a href="/a"><h3>Title</h3></a></li></ul>'
    p = probe.probe_source(fetcher(site(extra={"/n": html})), "mod", "https://mod.example/", list_url="https://mod.example/n", selectors=SPEC, now=NOW)
    assert p.decision == "reject" and "no dates" in p.reason


def test_probe_robots_disallow_and_unreachable_and_403():
    p = probe.probe_source(fetcher(site(robots="User-agent: *\nDisallow: /\n")), "a", "https://mod.example/", now=NOW)
    assert (p.decision, p.robots_state) == ("reject", "disallowed")
    calls = []

    def boom(req):
        calls.append(str(req.url))
        raise httpx.ConnectError("down")
    p = probe.probe_source(fetcher(boom), "b", "https://mod.example/", now=NOW)
    assert (p.decision, p.robots_state) == ("retry", "unreachable") and p.retry_after == NOW + timedelta(days=1)
    assert all(u.endswith("/robots.txt") for u in calls)          # no request to the site itself while robots.txt is unreachable
    p = probe.probe_source(fetcher(site(robots_status=503)), "c", "https://mod.example/", prior_retries=2, now=NOW)
    assert (p.decision, p.robots_state, p.retry_after) == ("retry", "error-5xx", NOW + timedelta(days=4))
    p = probe.probe_source(fetcher(site(home=b"", extra={"/": httpx.Response(403)})), "d", "https://mod.example/", now=NOW)
    assert p.decision == "reject" and "403" in p.reason and "not circumvented" in p.reason


def test_crawl_delay_is_honoured_and_capped():
    f = fetcher(site(robots="User-agent: *\nCrawl-delay: 7\n"))
    f.fetch("https://mod.example/")
    assert f.limiter._host_interval["mod.example"] == 7
    f2 = fetcher(site(robots="User-agent: *\nCrawl-delay: 600\n"))
    f2.fetch("https://mod.example/")
    assert f2.limiter._host_interval["mod.example"] == 30


def test_retry_queue_and_latest_probes(clean_db):
    past, future = datetime.now(timezone.utc) - timedelta(hours=1), datetime.now(timezone.utc) + timedelta(days=3)
    with session() as s:
        probe.record(s, probe.Probe("due", robots_state="unreachable", decision="retry", reason="x", retry_after=past))
        probe.record(s, probe.Probe("later", robots_state="unreachable", decision="retry", reason="x", retry_after=future))
        probe.record(s, probe.Probe("done", robots_state="unreachable", decision="retry", reason="x", retry_after=past))
        probe.record(s, probe.Probe("done", channel="rss", decision="adopt", reason="now reachable"))
    with session() as s:
        assert probe.retries_due(s) == [("due", 1)]
        assert probe.latest_probes(s)["done"]["decision"] == "adopt"


def test_yield_metrics_in_coverage_api(clean_db):
    from gdi.api.coverage import source_yield
    from gdi.models import Article, Source
    from sqlalchemy import select
    now = datetime.now(timezone.utc)
    with session() as s:
        src = s.scalar(select(Source).where(Source.key == "uk_des"))
        for i, st in enumerate(["classified", "classified", "uncertain", "pending"]):
            s.add(Article(canonical_url=f"https://x.test/{i}", source_id=src.id, guid=str(i), title=f"t{i}", title_key=f"k{i}", published_at=now - timedelta(days=2, hours=1),
                          fetched_at=now - timedelta(days=2), classification_status=st))
        probe.record(s, probe.Probe("uk_des", robots_state="allowed", decision="adopt", reason="ok"))
    with session() as s:
        y = source_yield(s)["uk_des"]
    assert y["items_30d"] == 4 and y["yield"] == 0.5 and y["items_per_day"] == 0.13 and y["robots_state"] == "allowed"
    c = TestClient(api_main.app).get("/api/coverage").json()
    assert "yield" in c and "languages" in c and "us_share_of_items_30d" in c


def test_probes_endpoint(clean_db):
    with session() as s:
        probe.record(s, probe.Probe("x1", decision="reject", reason="HTTP 403", robots_state="allowed"))
        probe.record(s, probe.Probe("x2", channel="rss", decision="adopt", reason="feed", robots_state="allowed"))
    r = TestClient(api_main.app).get("/api/coverage/probes").json()
    assert r["probed"] == 2 and r["by_decision"] == {"reject": 1, "adopt": 1}


# ---------------- listing / sitemap ingestion into articles ----------------
def _src(s, key, access, spec, url, lang="es", cadence=None):
    from gdi.models import Source, SourceFeed
    from sqlalchemy import select
    src = s.scalar(select(Source).where(Source.key == "uk_dio"))   # reuse a seeded row, then reshape it
    src.key, src.access, src.enabled, src.channel_spec, src.language, src.cadence_h = key, access, True, spec, lang, cadence
    for f in list(src.feeds):
        s.delete(f)
    s.flush()
    s.flush()
    s.execute(text("update source_feeds set enabled = false"))
    s.add(SourceFeed(source_id=src.id, url=url, enabled=True))
    s.flush()
    return src


def test_html_list_source_ingests_with_original_language_and_real_dates(clean_db):
    from gdi.ingest.runner import run_ingestion
    from gdi.models import Article
    from sqlalchemy import select
    html = (FX / "ministry_list_es.html").read_bytes()
    with session() as s:
        _src(s, "es_test", "html-list", SPEC | {"url": "https://mod.example/noticias"}, "https://mod.example/noticias")
    f = fetcher(site(extra={"/noticias": html}))
    res = run_ingestion("test", fetcher=f)
    assert res["feeds"] == 1 and res["ok"] == 1 and res["new"] == 3
    with session() as s:
        arts = s.scalars(select(Article).order_by(Article.published_at.desc())).all()
        assert arts[0].title.startswith("Firma del contrato") and arts[0].language == "es" and arts[0].published_at.date().isoformat() == "2026-11-12"
        assert all(not a.published_estimated for a in arts)
    assert run_ingestion("test", fetcher=fetcher(site(extra={"/noticias": html})))["new"] == 0       # idempotent


def test_rotted_list_page_marks_feed_failing_not_empty(clean_db):
    from gdi.ingest.runner import run_ingestion
    from gdi.models import SourceFeed
    from sqlalchemy import select
    with session() as s:
        _src(s, "es_test", "html-list", SPEC | {"url": "https://mod.example/n"}, "https://mod.example/n")
    res = run_ingestion("test", fetcher=fetcher(site(extra={"/n": b"<html><body>JS app</body></html>"})))
    assert res["failed"] == 1
    with session() as s:
        f = s.scalar(select(SourceFeed).where(SourceFeed.enabled))
        assert f.consecutive_failures == 1 and "no items matched" in f.last_error


def test_sitemap_source_fetches_titles_within_cap_and_skips_undated(clean_db):
    from gdi.ingest import listing
    from gdi.ingest.runner import run_ingestion
    from gdi.models import Article
    from sqlalchemy import select
    page = b'<html><head><title>x</title><meta property="og:title" content="Frigate contract signed"><meta property="og:description" content="Ministry signs."></head></html>'
    sm = (FX / "sitemap_news.xml").read_bytes()
    with session() as s:
        _src(s, "sm_test", "sitemap", {"url": "https://mod.example/sitemap.xml", "url_include": "/press/"}, "https://mod.example/sitemap.xml", lang="en")
    pages = {"/press/2026/11/frigates": page, "/press/2026/11/exercise": b"<html><head><title>Exercise</title></head></html>"}
    res = run_ingestion("test", fetcher=fetcher(site(extra={"/sitemap.xml": sm} | pages)))
    assert res["ok"] == 1 and res["new"] == 2
    with session() as s:
        t = {a.title: a for a in s.scalars(select(Article))}
        assert set(t) == {"Frigate contract signed", "Exercise"}          # title from the news sitemap; the other from page metadata
        assert "https://evil.example/off-site" not in {a.canonical_url for a in t.values()}
    assert listing.page_meta('<meta name="description" content="d"><title> T </title>') == {"title": "T", "desc": "d"}


def test_cadence_skips_recently_fetched_source(clean_db):
    from gdi.ingest.runner import run_ingestion
    from gdi.models import SourceFeed
    from sqlalchemy import select
    html = (FX / "ministry_list_es.html").read_bytes()
    with session() as s:
        src = _src(s, "es_test", "html-list", SPEC | {"url": "https://mod.example/noticias"}, "https://mod.example/noticias", cadence=6)
        s.scalar(select(SourceFeed).where(SourceFeed.enabled)).last_fetch_at = datetime.now(timezone.utc) - timedelta(hours=1)
    assert run_ingestion("test", fetcher=fetcher(site(extra={"/noticias": html})))["feeds"] == 0
    assert run_ingestion("test", full=True, fetcher=fetcher(site(extra={"/noticias": html})))["feeds"] == 1


def test_gzip_sitemap_and_index_following_and_bomb_cap():
    import gzip
    sm = (FX / "sitemap_news.xml").read_bytes()
    items, _, prob = channels.parse_sitemap(gzip.compress(sm), "https://mod.example/sitemap.xml.gz")
    assert prob is None and len(items) == 2
    assert channels.parse_sitemap(gzip.compress(b"<urlset>" + b"<url><loc>https://mod.example/x</loc></url>" * 400000 + b"</urlset>"), "https://mod.example/s.xml")[2]   # inflates past the cap
    idx = b'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><sitemap><loc>https://mod.example/s-2026.xml</loc></sitemap></sitemapindex>'
    p = probe.probe_source(fetcher(site(robots="User-agent: *\nSitemap: https://mod.example/index.xml\n", extra={"/index.xml": idx, "/s-2026.xml": sm})), "m", "https://mod.example/", now=NOW)
    assert (p.decision, p.channel, p.items_found) == ("adopt", "sitemap", 2)


def test_page_publication_time_beats_sitemap_lastmod(clean_db):
    from gdi.ingest.runner import run_ingestion
    from gdi.models import Article
    from sqlalchemy import select
    sm = b'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://mod.example/press/a</loc><lastmod>2026-11-15</lastmod></url></urlset>'
    page = b'<html><head><title>Original release</title><meta property="article:published_time" content="2026-10-02T08:00:00Z"></head></html>'
    with session() as s:
        _src(s, "sm_test", "sitemap", {"url": "https://mod.example/sitemap.xml", "url_include": "/press/"}, "https://mod.example/sitemap.xml", lang="en")
    run_ingestion("test", fetcher=fetcher(site(extra={"/sitemap.xml": sm, "/press/a": page})))
    with session() as s:
        a = s.scalar(select(Article))
        assert a.title == "Original release" and a.published_at.date().isoformat() == "2026-10-02"
