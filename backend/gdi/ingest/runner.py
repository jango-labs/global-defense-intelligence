"""Ingestion run: fetch every enabled feed (bounded concurrency), parse, normalize, deduplicate, store.
Each feed is isolated: one failing source records an error and never stops the run."""
import concurrent.futures as cf
import logging
from urllib.parse import urlsplit
from datetime import datetime, timezone

import feedparser
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from .. import relevance2
from ..classify.rules import defense_signal
from ..config import settings
from ..db import session
from ..market.lang import WAVE2, detect
from ..models import Article, ArticleProvenance, IngestionError, IngestionRun, Source, SourceFeed
from . import lang_gate, listing
from .fetch import FetchResult, Fetcher
from .normalize import canonical_url, clean_text, content_hash, entry_image, parse_entry_date, title_key

log = logging.getLogger("gdi.ingest")


def parse_feed(content: bytes) -> tuple[list[dict], str | None]:
    """Return (entries, problem). A feed with a bozo flag but usable entries is accepted (common in the wild)."""
    f = feedparser.parse(content)
    if not f.entries:
        if f.bozo:
            return [], f"unparseable feed: {type(f.bozo_exception).__name__}: {str(f.bozo_exception)[:160]}"
        return [], None
    return f.entries, None


def store_entries(s: Session, src: Source, feed: SourceFeed, entries: list[dict], run: IngestionRun, now: datetime, prov: dict | None = None) -> tuple[int, int, int]:
    cfg = settings()
    new = dup = filtered = 0
    newest = None
    for e in entries:
        link = e.get("link") or (e.get("id") if str(e.get("id", "")).startswith("http") else None)
        title = clean_text(e.get("title"), 400)
        if not link or not title:
            s.add(IngestionError(run_id=run.id, feed_id=feed.id, kind="item", message=f"entry without link or title skipped (guid={str(e.get('id'))[:80]})"))
            continue
        try:
            url = canonical_url(link)
        except ValueError as ex:
            s.add(IngestionError(run_id=run.id, feed_id=feed.id, kind="item", message=str(ex)[:300]))
            continue
        excerpt = clean_text(e.get("summary") or (e.get("content") or [{}])[0].get("value"), cfg.summary_max_chars)
        if src.filter_relevance and defense_signal(title, excerpt or "") < 2 and not relevance2.score(title, excerpt or "", src.language)["relevant"]:
            filtered += 1
            continue
        published, estimated = parse_entry_date(e, now)
        newest = max(newest, published) if newest else published
        tkey = title_key(title)
        guid = str(e.get("id") or link)[:500]
        # cross-feed duplicate: same normalized title within 3 days anywhere -> keep, but point at the first record
        dup_of = s.scalar(select(Article.id).where(Article.title_key == tkey, Article.canonical_url != url,
                                                   Article.published_at.between(published.replace(microsecond=0) - _days(3), published + _days(3)))
                          .order_by(Article.id).limit(1))
        meta = {"feed_url": feed.url, "link": link, "guid": e.get("id"), "categories": [t.get("term") for t in e.get("tags", []) if t.get("term")][:15],
                "published_raw": e.get("published") or e.get("updated")}
        lang, conf = detect(f"{title}. {excerpt or ''}")
        language = lang if lang and conf >= 0.65 and lang != src.language else src.language   # the detected language of the text, when confident; the declared one otherwise
        stmt = insert(Article).values(
            canonical_url=url, source_id=src.id, feed_id=feed.id, guid=guid, title=title, title_key=tkey,
            author=clean_text(e.get("author"), 200), language=language, published_at=published, published_estimated=estimated,
            feed_excerpt=excerpt, image_url=entry_image(e) if src.show_images else None, raw_meta=meta, duplicate_of=dup_of,
        ).on_conflict_do_nothing().returning(Article.id)
        inserted = s.execute(stmt).scalar()  # RETURNING gives an exact answer; rowcount is unreliable for ORM-enabled inserts
        if inserted is not None:
            new += 1
            s.execute(insert(ArticleProvenance).values(
                article_id=inserted, source_key=src.key, channel=(prov or {}).get("channel", src.access), http_status=(prov or {}).get("http_status"),
                robots_state=(prov or {}).get("robots_state", "allowed"), licence=src.licence, terms_url=src.terms_url, content_hash=content_hash(title, excerpt),
                original_lang=language, source_lang=src.language, lang_confidence=conf if lang else None, fetched_at=now).on_conflict_do_nothing())
        else:
            dup += 1
            # conflicting metadata on a re-seen item: keep the original record; refresh the excerpt only if it was missing
            if excerpt:
                s.execute(Article.__table__.update().where(Article.canonical_url == url, Article.feed_excerpt.is_(None)).values(feed_excerpt=excerpt))
    feed.newest_item_at = newest or feed.newest_item_at
    return new, dup, filtered


def _days(n: int):
    from datetime import timedelta
    return timedelta(days=n)


def run_ingestion(trigger: str = "schedule", full: bool = False, only_source: str | None = None, fetcher: Fetcher | None = None) -> dict:
    cfg = settings()
    now = datetime.now(timezone.utc)
    with session() as s:
        run = IngestionRun(trigger=trigger)
        s.add(run)
        s.flush()
        run_id = run.id
        q = select(SourceFeed.id, SourceFeed.url, SourceFeed.etag, SourceFeed.last_modified, Source.cadence_h, SourceFeed.last_fetch_at).join(Source).where(
            Source.enabled.is_(True), Source.access.in_(AUTO_ACCESS), SourceFeed.enabled.is_(True))
        if only_source:
            q = q.where(Source.key == only_source)
        q = q.add_columns(Source.language)
        gated = lang_gate.inactive_languages(s)
        feeds = [r for r in s.execute(q).all() if r.language not in gated and (full or only_source or not _not_due(r.cadence_h, r.last_fetch_at, now))]
    own = fetcher is None
    fetcher = fetcher or Fetcher(cfg.user_agent, cfg.fetch_timeout_s, cfg.fetch_retries, cfg.per_host_min_interval_s, robots_deny_on_4xx=cfg.robots_deny_on_4xx)

    def work(row) -> tuple[int, FetchResult]:
        fid, url, etag, lm = row.id, row.url, row.etag, row.last_modified
        try:
            return fid, fetcher.fetch(url, None if full else etag, None if full else lm,
                                      accept=None if url.endswith((".xml", ".rss", "/feed", "/feed/")) else "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, text/html;q=0.7, */*;q=0.3")
        except Exception as e:  # noqa: BLE001 - isolation: never let one feed crash the pool
            return fid, FetchResult(url, None, error_kind="network", error=f"unexpected {type(e).__name__}: {str(e)[:160]}")

    totals = {"ok": 0, "failed": 0, "not_modified": 0, "seen": 0, "new": 0, "dup": 0, "filtered": 0}
    with cf.ThreadPoolExecutor(max_workers=cfg.max_workers) as ex:
        results = list(ex.map(work, feeds))

    for fid, r in results:
        with session() as s:  # one transaction per feed: a bad feed cannot roll back the others
            feed = s.get(SourceFeed, fid)
            src = feed.source
            feed.last_fetch_at = now
            feed.last_status = r.status
            try:
                if r.not_modified:
                    totals["not_modified"] += 1
                    feed.last_success_at = now
                    feed.consecutive_failures = 0
                    feed.last_error = None
                    continue
                if r.error_kind:
                    raise RuntimeError(f"{r.error_kind}: {r.error}")
                entries, problem = channel_entries(s, src, feed, r, fetcher)
                if problem:
                    raise RuntimeError(f"parse: {problem}")
                run = s.get(IngestionRun, run_id)
                origin = "{0.scheme}://{0.netloc}".format(urlsplit(feed.url))
                new, dup, filt = store_entries(s, src, feed, entries, run, now, {"channel": src.access, "http_status": r.status, "robots_state": fetcher.robots.state.get(origin, "allowed")})
                totals["ok"] += 1; totals["seen"] += len(entries); totals["new"] += new; totals["dup"] += dup; totals["filtered"] += filt
                feed.etag, feed.last_modified = r.etag, r.last_modified
                feed.last_success_at = now
                feed.consecutive_failures = 0
                feed.last_error = None
                feed.last_item_count = len(entries)
            except Exception as e:  # noqa: BLE001
                s.rollback()
                feed = s.get(SourceFeed, fid)
                feed.last_fetch_at, feed.last_status = now, r.status
                feed.consecutive_failures = (feed.consecutive_failures or 0) + 1
                feed.last_error = str(e)[:500]
                kind = (r.error_kind or "parse") if r.error_kind else ("parse" if str(e).startswith("parse") else "item")
                s.add(IngestionError(run_id=run_id, feed_id=fid, kind=kind, message=str(e)[:1000]))
                totals["failed"] += 1
                log.warning("feed %s failed: %s", r.url, e)

    if own:
        fetcher.close()
    with session() as s:
        run = s.get(IngestionRun, run_id)
        run.finished_at = datetime.now(timezone.utc)
        run.feeds_ok, run.feeds_failed, run.feeds_not_modified = totals["ok"], totals["failed"], totals["not_modified"]
        run.items_seen, run.items_new, run.items_duplicate, run.items_filtered = totals["seen"], totals["new"], totals["dup"], totals["filtered"]
        run.status = "ok" if totals["failed"] == 0 else ("partial" if totals["ok"] + totals["not_modified"] else "failed")
    return {"run_id": run_id, **totals, "feeds": len(feeds)}


AUTO_ACCESS = ("rss", "sitemap", "html-list")


def _not_due(cadence_h: int | None, last_fetch_at: datetime | None, now: datetime) -> bool:
    """Per-source cadence (ministries 2 h, press 3 h, sitemaps 6 h...): a source fetched more recently than its cadence is skipped this cycle."""
    return bool(cadence_h and last_fetch_at and now - last_fetch_at < _hours(cadence_h) - _minutes(10))


def _hours(n: int):
    from datetime import timedelta
    return timedelta(hours=n)


def _minutes(n: int):
    from datetime import timedelta
    return timedelta(minutes=n)


def channel_entries(s: Session, src: Source, feed: SourceFeed, r: FetchResult, fetcher: Fetcher) -> tuple[list[dict], str | None]:
    """Entries for the article store, whatever the channel: RSS/Atom parse, announcement-list selectors or sitemap (+ bounded page metadata fetches)."""
    content = r.content or b""
    if src.access == "html-list":
        return listing.list_entries(content, feed.url, src.channel_spec or {}, src.language)
    if src.access == "sitemap":
        known = set(s.scalars(select(Article.canonical_url).where(Article.source_id == src.id, Article.published_at >= datetime.now(timezone.utc) - _hours(24 * 30))))
        return listing.sitemap_entries(content, feed.url, src.channel_spec or {}, fetcher, known)
    return parse_feed(content)


def feed_health(consecutive_failures: int, enabled: bool, last_success: datetime | None) -> str:
    if not enabled:
        return "disabled"
    if last_success is None and consecutive_failures == 0:
        return "unknown"
    if consecutive_failures == 0:
        return "ok"
    return "degraded" if consecutive_failures < 3 else "failing"
