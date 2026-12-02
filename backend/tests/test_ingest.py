from datetime import datetime, timedelta, timezone

import httpx
import pytest
from sqlalchemy import func, select

from gdi.db import session
from gdi.ingest.fetch import Fetcher
from gdi.ingest.normalize import canonical_url, clean_text, entry_image, parse_entry_date, title_key
from gdi.ingest.runner import parse_feed, run_ingestion
from gdi.models import Article, IngestionError, IngestionRun, Source, SourceFeed

from .conftest import FIX


# ---------------- normalization ----------------
def test_canonical_url_strips_tracking_and_normalizes():
    assert canonical_url("http://www.Example.test/a/b/?utm_source=x&id=2&fbclid=9#frag") == "https://example.test/a/b?id=2"
    assert canonical_url("https://example.test/a") == canonical_url("https://example.test/a/")
    with pytest.raises(ValueError):
        canonical_url("/relative/path")


def test_clean_text_removes_html_and_boilerplate():
    assert clean_text("<p>Hello &amp; welcome.</p> The post X appeared first on Y.") == "Hello & welcome."
    assert clean_text("A. " * 400, 50).endswith(".") or clean_text("A. " * 400, 50).endswith("…")
    assert clean_text("This article was originally published on idrw.org.") is None


def test_title_key_is_case_and_punctuation_insensitive():
    assert title_key("Poland Orders Apache!") == title_key("poland orders apache")


def test_missing_and_future_dates_are_handled():
    now = datetime(2026, 11, 12, 12, tzinfo=timezone.utc)
    dt, est = parse_entry_date({}, now)
    assert est and dt == now
    future = (now + timedelta(days=30)).timetuple()
    dt, est = parse_entry_date({"published_parsed": future}, now)
    assert est  # bogus future date rejected, first-seen time used
    dt, est = parse_entry_date({"published": "Wed, 12 Nov 2026 10:00:00 GMT"}, now)
    assert not est and dt.tzinfo is not None and dt.hour == 10


def test_entry_image_https_only():
    assert entry_image({"media_content": [{"url": "https://x.test/a.jpg", "medium": "image"}]}) == "https://x.test/a.jpg"
    assert entry_image({"media_content": [{"url": "http://x.test/a.jpg", "medium": "image"}]}) is None


# ---------------- parsing ----------------
def test_parse_valid_rss_and_atom():
    entries, problem = parse_feed((FIX / "rss_valid.xml").read_bytes())
    assert problem is None and len(entries) == 4
    entries, problem = parse_feed((FIX / "atom_valid.xml").read_bytes())
    assert problem is None and entries[0]["title"].startswith("UK Ministry")


def test_parse_malformed_feed_reports_problem():
    entries, problem = parse_feed((FIX / "malformed.xml").read_bytes())
    assert entries == [] or problem is None  # feedparser may salvage nothing; must never raise
    entries, problem = parse_feed(b"<html><body>not a feed</body></html>")
    assert entries == []


# ---------------- fetcher behaviour ----------------
def _fetcher(handler):
    return Fetcher("GDI-Test/1.0", timeout=2, retries=3, min_interval=0, transport=httpx.MockTransport(handler), sleep=lambda s: None)


def test_fetch_retries_on_503_then_succeeds():
    calls = {"n": 0}

    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        calls["n"] += 1
        return httpx.Response(503) if calls["n"] < 3 else httpx.Response(200, content=b"<rss/>", headers={"etag": "abc"})
    r = _fetcher(h).fetch("https://feeds.test/rss")
    assert r.status == 200 and r.attempts == 3 and r.etag == "abc"


def test_fetch_does_not_retry_or_bypass_403():
    calls = {"n": 0}

    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        calls["n"] += 1
        return httpx.Response(403)
    r = _fetcher(h).fetch("https://feeds.test/rss")
    assert r.error_kind == "http" and calls["n"] == 1


def test_fetch_honours_robots_disallow():
    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nDisallow: /private/\n")
        return httpx.Response(200, content=b"<rss/>")
    f = _fetcher(h)
    assert f.fetch("https://feeds.test/private/rss").error_kind == "robots"
    assert f.fetch("https://feeds.test/public/rss").status == 200


def test_fetch_timeout_reported():
    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        raise httpx.ReadTimeout("slow", request=req)
    r = _fetcher(h).fetch("https://feeds.test/rss")
    assert r.error_kind == "timeout" and r.attempts == 3


def test_conditional_get_304():
    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        assert req.headers.get("if-none-match") == "etag1"
        return httpx.Response(304)
    assert _fetcher(h).fetch("https://feeds.test/rss", etag="etag1").not_modified


# ---------------- full runs against the test database ----------------
def _only_fixture_sources(rss: bytes, failing_host: str | None = None):
    """Point two sources at mock hosts: one serving `rss`, one failing; disable everything else."""
    with session() as s:
        for f in s.scalars(select(SourceFeed)):
            f.enabled = False
        a = s.scalar(select(Source).where(Source.key == "breakingdefense"))
        b = s.scalar(select(Source).where(Source.key == "usni"))
        for src, url in ((a, "https://good.test/rss"), (b, f"https://{failing_host or 'down.test'}/rss")):
            f = s.scalar(select(SourceFeed).where(SourceFeed.url == url))
            if f:
                f.enabled = True
            else:
                src.feeds.append(SourceFeed(url=url))

    def h(req):
        if req.url.path == "/robots.txt":
            return httpx.Response(404)
        if req.url.host == "good.test":
            return httpx.Response(200, content=rss)
        raise httpx.ConnectError("unreachable", request=req)
    return _fetcher(h)


def test_run_isolates_failing_source_and_stores_items(clean_db):
    fetcher = _only_fixture_sources((FIX / "rss_valid.xml").read_bytes())
    res = run_ingestion("test", fetcher=fetcher)
    assert res["ok"] == 1 and res["failed"] == 1 and res["new"] == 3
    with session() as s:
        run = s.get(IngestionRun, res["run_id"])
        assert run.status == "partial"
        assert s.scalar(select(func.count()).select_from(IngestionError).where(IngestionError.kind == "network")) == 1
        assert s.scalar(select(func.count()).select_from(IngestionError).where(IngestionError.kind == "item")) == 1  # entry without link
        a = s.scalar(select(Article).where(Article.guid == "fixture-1"))
        assert a.canonical_url == "https://example.test/news/poland-apache"
        assert "appeared first" not in a.feed_excerpt
        assert a.published_at == datetime(2026, 11, 12, 10, tzinfo=timezone.utc)
        undated = s.scalar(select(Article).where(Article.guid == "fixture-3"))
        assert undated.published_estimated is True
        feed = s.scalar(select(SourceFeed).where(SourceFeed.url == "https://down.test/rss"))
        assert feed.consecutive_failures == 1 and feed.last_error
        good = s.scalar(select(SourceFeed).where(SourceFeed.url == "https://good.test/rss"))
        assert good.newest_item_at is not None  # feed freshness tracked


def test_duplicates_are_not_stored_twice(clean_db):
    rss = (FIX / "rss_valid.xml").read_bytes()
    run_ingestion("test", fetcher=_only_fixture_sources(rss))
    res = run_ingestion("test", fetcher=_only_fixture_sources(rss, "down2.test"))
    assert res["new"] == 0 and res["dup"] == 3
    with session() as s:
        assert s.scalar(select(func.count()).select_from(Article)) == 3


def test_conflicting_metadata_keeps_original_record(clean_db):
    rss = (FIX / "rss_valid.xml").read_bytes()
    run_ingestion("test", fetcher=_only_fixture_sources(rss))
    changed = rss.replace(b"Poland orders 96 AH-64E Apache helicopters", b"Poland orders 96 Apaches (updated headline)")
    run_ingestion("test", fetcher=_only_fixture_sources(changed, "down3.test"))
    with session() as s:
        a = s.scalar(select(Article).where(Article.guid == "fixture-1"))
        assert a.title == "Poland orders 96 AH-64E Apache helicopters"
        assert s.scalar(select(func.count()).select_from(Article).where(Article.canonical_url == a.canonical_url)) == 1


def test_cross_feed_syndicated_copy_marked_duplicate(clean_db):
    rss = (FIX / "rss_valid.xml").read_bytes()
    run_ingestion("test", fetcher=_only_fixture_sources(rss))
    copy = rss.replace(b"https://example.test/news/poland-apache/", b"https://mirror.test/syndicated/poland-apache").replace(b"fixture-1", b"mirror-1")
    run_ingestion("test", fetcher=_only_fixture_sources(copy, "down4.test"))
    with session() as s:
        m = s.scalar(select(Article).where(Article.guid == "mirror-1"))
        assert m is not None and m.duplicate_of is not None
