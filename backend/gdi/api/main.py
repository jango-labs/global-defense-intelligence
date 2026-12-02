"""GDI read API + admin API + static web app. Public endpoints are read-only; /api/admin/* requires a bearer
token from the environment and is disabled entirely when no token is configured. No credentials, internal paths
or infrastructure details are ever returned to browsers."""
import hmac
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import and_, case, exists, func, or_, select, text
from sqlalchemy.orm import Session, selectinload

from .. import __version__
from ..config import settings
from ..db import session
from ..ingest.runner import feed_health
from ..models import (DOMAINS, Article, ArticleCountry, ArticleDomain, ArticleEntity, Briefing, BriefingCitation, Country, Entity, IngestionError,
                      IngestionRun, JobRun, Source, SourceFeed)

app = FastAPI(title="Global Defense Intelligence API", version=__version__,
              description="Read API for the GDI globe, country/domain news, search and daily briefings. Admin endpoints require a bearer token.",
              docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)

DomainKey = Literal["air", "land", "sea", "space", "cyber_ai"]
STRONG_MENTION = 2.5  # a non-primary country counts for that country's views only when named in the headline (title weight)


# ---------------- infrastructure: db dependency, cache, rate limit, headers ----------------
def db():
    with session() as s:
        yield s


class TTLCache:
    def __init__(self):
        self._d: dict = {}
        self._lock = threading.Lock()

    def get(self, key, ttl, fn):
        now = time.monotonic()
        with self._lock:
            hit = self._d.get(key)
            if hit and now - hit[0] < ttl:
                return hit[1]
        val = fn()
        with self._lock:
            self._d[key] = (now, val)
        return val

    def clear(self):
        with self._lock:
            self._d.clear()


cache = TTLCache()


class RateLimiter:
    def __init__(self):
        self._b: dict[tuple[str, str], tuple[float, float]] = {}
        self._lock = threading.Lock()

    def allow(self, ip: str, bucket: str, rate_per_min: float, burst: float) -> bool:
        now = time.monotonic()
        with self._lock:
            tokens, last = self._b.get((ip, bucket), (burst, now))
            tokens = min(burst, tokens + (now - last) * rate_per_min / 60)
            ok = tokens >= 1
            self._b[(ip, bucket)] = (tokens - 1 if ok else tokens, now)
            return ok


limiter = RateLimiter()


def client_ip(request: Request) -> str:
    """The caller's address. X-Forwarded-For is only trusted from a local reverse proxy (Tailscale serve), and then only its
    right-most entry - the one the proxy appended - because anything to its left is supplied by the client and can be forged."""
    host = request.client.host if request.client else "?"
    xff = request.headers.get("x-forwarded-for")
    if xff and host in ("127.0.0.1", "::1"):
        return xff.split(",")[-1].strip() or host
    return host
LIMITS = {"search": (40, 15), "admin": (20, 5), "api": (300, 60), "ask": (8, 4), "write": (30, 60)}


@app.middleware("http")
async def guard(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/"):
        bucket = ("ask" if path == "/api/ask" and request.method == "POST" else "search" if path.startswith("/api/search")
                  else "admin" if path.startswith("/api/admin") else "write" if request.method != "GET" and path.startswith("/api/watch") else "api")
        ip = client_ip(request)
        if not limiter.allow(ip, bucket, *LIMITS[bucket]):
            return JSONResponse({"detail": "Too many requests; please slow down."}, status_code=429, headers={"Retry-After": "10"})
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    if not path.startswith("/api/docs"):
        resp.headers.setdefault("Content-Security-Policy", "default-src 'self'; img-src 'self' https: data:; style-src 'self' 'unsafe-inline'; "
                                "script-src 'self'; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
    return resp


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):  # consistent error shape, no stack traces or paths to clients
    import logging
    logging.getLogger("gdi.api").exception("unhandled error on %s", request.url.path)
    return JSONResponse({"detail": "Internal error. The incident was logged."}, status_code=500)


# ---------------- serialization ----------------
def article_out(a: Article, cnames: dict[str, str]) -> dict:
    summary, kind = (a.ai_summary, "ai") if a.ai_summary else ((a.feed_excerpt, "feed") if a.feed_excerpt else (None, None))
    countries = sorted(a.countries, key=lambda c: (c.role != "primary", -c.score))
    return {
        "id": a.id, "title": a.title, "url": a.raw_meta.get("link") or a.canonical_url,
        "source": {"id": a.source.id, "name": a.source.name, "kind": a.source.kind},
        "published_at": a.published_at.isoformat(), "published_estimated": a.published_estimated,
        "summary": summary, "summary_kind": kind, "image_url": a.image_url,
        "domains": [d.domain for d in sorted(a.domains, key=lambda d: -d.score)],
        "countries": [{"iso2": c.iso2, "name": cnames.get(c.iso2, c.iso2), "role": c.role} for c in countries if c.role == "primary" or c.score >= 1],
        "scope": a.scope, "article_type": a.article_type, "relevance": a.relevance, "classification_status": a.classification_status,
        "regions": a.region_codes,
        "entities": getattr(a, "_entities", []),
    }


def country_names(s: Session) -> dict[str, str]:
    return cache.get("cnames", 3600, lambda: {c.iso2: c.name for c in s.scalars(select(Country))})


def visible():
    return and_(Article.duplicate_of.is_(None), Article.classification_status != "pending")


def load(s: Session, q):
    arts = list(s.scalars(q.options(selectinload(Article.countries), selectinload(Article.domains), selectinload(Article.source))))
    if arts:  # entity links for cross-navigation (one query for the page)
        rows = s.execute(select(ArticleEntity.article_id, Entity.id, Entity.name, Entity.kind).join(Entity, Entity.id == ArticleEntity.entity_id)
                         .where(ArticleEntity.article_id.in_([a.id for a in arts]), Entity.status == "active",
                                Entity.kind.in_(("contractor", "program", "platform", "agency", "service")))
                         .order_by(Entity.article_count.desc())).all()
        by: dict[int, list] = {}
        for aid, eid, name, kind in rows:
            by.setdefault(aid, []).append({"id": eid, "name": name, "kind": kind})
        for a in arts:
            a._entities = by.get(a.id, [])[:8]
    return arts


def last_ingest(s: Session) -> datetime | None:
    return s.scalar(select(func.max(IngestionRun.finished_at)).where(IngestionRun.status.in_(("ok", "partial"))))


def in_country(iso2: str):
    return exists().where(ArticleCountry.article_id == Article.id, ArticleCountry.iso2 == iso2,
                          or_(ArticleCountry.role == "primary", ArticleCountry.score >= STRONG_MENTION))


# ---------------- public endpoints ----------------
@app.get("/api/health", tags=["ops"])
def health(s: Session = Depends(db)):
    s.execute(text("select 1"))
    hb = s.scalar(select(func.max(JobRun.started_at)))
    return {"status": "ok", "version": __version__, "db": "ok", "last_ingest_at": last_ingest(s), "worker_last_job_at": hb}


@app.get("/api/globe/status", tags=["globe"], summary="Per-country news freshness and volume for globe colouring")
def globe_status(mode: Literal["recency", "volume"] = "recency", s: Session = Depends(db)):
    cfg = settings()

    def compute():
        now = datetime.now(timezone.utc)
        fresh, recent = now - timedelta(hours=cfg.fresh_hours), now - timedelta(days=cfg.recent_days)
        rows = s.execute(
            select(ArticleCountry.iso2,
                   func.count().filter(Article.published_at >= fresh),
                   func.count().filter(Article.published_at >= recent),
                   func.max(Article.published_at))
            .join(Article, Article.id == ArticleCountry.article_id)
            .where(visible(), Article.published_at >= recent, Article.classification_status == "classified",
                   or_(ArticleCountry.role == "primary", ArticleCountry.score >= STRONG_MENTION))
            .group_by(ArticleCountry.iso2)).all()
        countries = [{"iso2": iso, "status": "day" if c24 else "week" if c7 else "none", "count_24h": c24, "count_7d": c7, "count_window": c7,
                      "last_published_at": last.isoformat() if last else None} for iso, c24, c7, last in rows]
        return {"generated_at": now.isoformat(), "last_ingest_at": (li.isoformat() if (li := last_ingest(s)) else None),
                "fresh_hours": cfg.fresh_hours, "recent_days": cfg.recent_days, "mode": mode,
                "max_count": max((c["count_window"] for c in countries), default=0), "countries": countries}
    return cache.get(("globe", mode), 60, compute)


@app.get("/api/stats", tags=["globe"])
def stats(s: Session = Depends(db)):
    def compute():
        now = datetime.now(timezone.utc)
        return {
            "countries_with_news": s.scalar(select(func.count(func.distinct(ArticleCountry.iso2))).join(Article, Article.id == ArticleCountry.article_id)
                                            .where(visible(), Article.classification_status == "classified", Article.published_at >= now - timedelta(days=settings().recent_days),
                                                   or_(ArticleCountry.role == "primary", ArticleCountry.score >= STRONG_MENTION))),
            "articles_24h": s.scalar(select(func.count()).where(visible(), Article.published_at >= now - timedelta(hours=24))),
            "articles_total": s.scalar(select(func.count()).where(visible())),
            "sources_active": s.scalar(select(func.count(func.distinct(SourceFeed.source_id))).join(Source).where(
                Source.enabled.is_(True), SourceFeed.enabled.is_(True), SourceFeed.last_success_at >= now - timedelta(hours=48), SourceFeed.consecutive_failures == 0)),
            "sources_total": s.scalar(select(func.count()).select_from(Source).where(Source.enabled.is_(True))),
            "last_ingest_at": last_ingest(s),
        }
    return cache.get("stats", 60, compute)


@app.get("/api/news/latest", tags=["news"], summary="Latest global headlines (classified, de-duplicated)")
def latest(limit: int = Query(20, ge=1, le=50), s: Session = Depends(db)):
    def compute():
        q = select(Article).where(visible(), Article.classification_status == "classified").order_by(Article.published_at.desc()).limit(limit)
        names = country_names(s)
        return [article_out(a, names) for a in load(s, q)]
    return cache.get(("latest", limit), 60, compute)


def _country_or_404(s: Session, iso2: str) -> Country:
    c = s.get(Country, iso2.upper())
    if not c:
        raise HTTPException(404, "Unknown country code.")
    return c


@app.get("/api/countries/{iso2}/summary", tags=["countries"], summary="Recent article totals and per-domain counts for a country")
def country_summary(iso2: str, days: int = Query(None, ge=1, le=365), since: datetime | None = None, until: datetime | None = None,
                    s: Session = Depends(db)):
    c = _country_or_404(s, iso2)
    if since and until:  # historical period (timeline playback)
        days = max(1, round((until - since).total_seconds() / 86400))
        base = and_(visible(), in_country(c.iso2), Article.published_at >= since, Article.published_at <= until)
    else:
        days = days or settings().recent_days
        since = datetime.now(timezone.utc) - timedelta(days=days)
        base = and_(visible(), in_country(c.iso2), Article.published_at >= since)
    total, last = s.execute(select(func.count(), func.max(Article.published_at)).where(base)).one()
    dom = dict(s.execute(select(ArticleDomain.domain, func.count()).join(Article, Article.id == ArticleDomain.article_id).where(base).group_by(ArticleDomain.domain)).all())
    return {"iso2": c.iso2, "name": c.name, "region": c.region_code, "total_recent": total, "window_days": days,
            "last_published_at": last.isoformat() if last else None, "domains": [{"key": d, "count": dom.get(d, 0)} for d in DOMAINS]}


def _filters(q, domain, since, until, source_id):
    if domain:
        q = q.where(exists().where(ArticleDomain.article_id == Article.id, ArticleDomain.domain == domain))
    if since:
        q = q.where(Article.published_at >= since)
    if until:
        q = q.where(Article.published_at <= until)
    if source_id:
        q = q.where(Article.source_id == source_id)
    return q


@app.get("/api/countries/{iso2}/articles", tags=["countries"], summary="Paginated articles for a country, optionally one domain")
def country_articles(iso2: str, domain: DomainKey | None = None, offset: int = Query(0, ge=0, le=10_000), limit: int = Query(10, ge=1, le=50),
                     since: datetime | None = None, until: datetime | None = None, source_id: int | None = None,
                     sort: Literal["latest", "relevance"] = "latest", s: Session = Depends(db)):
    c = _country_or_404(s, iso2)
    q = _filters(select(Article).where(visible(), in_country(c.iso2)), domain, since, until, source_id)
    total = s.scalar(select(func.count()).select_from(q.subquery()))
    if sort == "relevance":
        is_primary = exists().where(ArticleCountry.article_id == Article.id, ArticleCountry.iso2 == c.iso2, ArticleCountry.role == "primary")
        q = q.order_by(case((is_primary, 0), else_=1), Article.relevance.desc().nulls_last(), Article.published_at.desc())
    else:
        q = q.order_by(Article.published_at.desc())
    items = load(s, q.offset(offset).limit(limit))
    names = country_names(s)
    return {"items": [article_out(a, names) for a in items], "total": total, "offset": offset, "limit": limit, "has_more": offset + len(items) < total}


@app.get("/api/articles/{article_id}", tags=["news"])
def article(article_id: int, s: Session = Depends(db)):
    a = load(s, select(Article).where(Article.id == article_id))
    if not a:
        raise HTTPException(404, "Article not found.")
    out = article_out(a[0], country_names(s))
    out["relevance_basis"] = a[0].relevance_basis
    out["classifier_version"] = a[0].classifier_version
    out["ai_summary_model"] = a[0].ai_summary_model
    from . import detail
    out.update(detail.evidence_block(s, a[0]))
    return out


@app.get("/api/search", tags=["search"], summary="Full-text and faceted search over stored articles")
def search(q: str | None = Query(None, max_length=200), domain: DomainKey | None = None, region: str | None = Query(None, pattern=r"^[A-Z_]{4,20}$"),
           country: str | None = Query(None, pattern=r"^[A-Za-z]{2}$"), source_id: int | None = None, since: datetime | None = None,
           until: datetime | None = None, sort: Literal["latest", "relevance"] = "latest", offset: int = Query(0, ge=0, le=10_000),
           limit: int = Query(20, ge=1, le=50), s: Session = Depends(db)):
    qq = _filters(select(Article).where(visible()), domain, since, until, source_id)
    rank = None
    if q and q.strip():
        tsq = func.websearch_to_tsquery("english", q.strip())
        qq = qq.where(Article.search_tsv.op("@@")(tsq))
        rank = func.ts_rank_cd(Article.search_tsv, tsq)
    if country:
        qq = qq.where(exists().where(ArticleCountry.article_id == Article.id, ArticleCountry.iso2 == country.upper()))
    if region:
        qq = qq.where(or_(Article.region_codes.op("?")(region),
                          exists().where(ArticleCountry.article_id == Article.id, ArticleCountry.role == "primary", ArticleCountry.iso2 == Country.iso2,
                                         Country.region_code == region)))
    total = s.scalar(select(func.count()).select_from(qq.subquery()))
    if sort == "relevance":
        qq = qq.order_by(*( [rank.desc()] if rank is not None else []), Article.relevance.desc().nulls_last(), Article.published_at.desc())
    else:
        qq = qq.order_by(Article.published_at.desc())
    items = load(s, qq.offset(offset).limit(limit))
    names = country_names(s)
    return {"items": [article_out(a, names) for a in items], "total": total, "offset": offset, "limit": limit, "has_more": offset + len(items) < total}


@app.get("/api/sources", tags=["sources"], summary="Sources, access policy and ingestion health")
def sources(s: Session = Depends(db)):
    since = datetime.now(timezone.utc) - timedelta(days=7)
    counts = dict(s.execute(select(Article.source_id, func.count()).where(Article.published_at >= since, Article.duplicate_of.is_(None)).group_by(Article.source_id)).all())
    out = []
    for src in s.scalars(select(Source).options(selectinload(Source.feeds)).order_by(Source.access.desc(), Source.kind, Source.name)):
        feeds = [f for f in src.feeds if f.enabled]
        fails = max((f.consecutive_failures for f in feeds), default=0)
        last_ok = max((f.last_success_at for f in feeds if f.last_success_at), default=None)
        errs = [f.last_error for f in feeds if f.last_error]
        out.append({"id": src.id, "name": src.name, "kind": src.kind, "homepage": src.homepage,
                    "access": ACCESS_LABEL.get(src.access, "Link only (no permitted automated access)"),
                    "enabled": src.enabled, "health": feed_health(fails, src.enabled and bool(feeds), last_ok) if src.access in AUTO_ACCESS else "disabled",
                    "last_success_at": last_ok, "last_error": (errs[0][:200] if errs else None) if src.access in AUTO_ACCESS else src.notes,
                    "articles_7d": counts.get(src.id, 0)})
    return out


ACCESS_LABEL = {"rss": "Official RSS/Atom feed", "sitemap": "Published sitemap (robots.txt permitting)", "html-list": "Public announcement list page (robots.txt permitting)",
                "api": "Open data API"}
AUTO_ACCESS = ("rss", "sitemap", "html-list")


# ---------------- briefings ----------------
def _et_today() -> date:
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("America/New_York")).date()


def briefing_out(s: Session, b: Briefing) -> dict:
    cites = s.execute(select(BriefingCitation.n, Article).join(Article, Article.id == BriefingCitation.article_id)
                      .where(BriefingCitation.briefing_id == b.id).order_by(BriefingCitation.n).options(selectinload(Article.source))).all()
    today = _et_today()
    stale = b.briefing_date < today
    reason = None
    if stale:
        failed_today = s.scalar(select(Briefing.error).where(Briefing.briefing_date == today, Briefing.status == "failed"))
        reason = f"Today's generation failed ({failed_today}). Showing the most recent successful briefing." if failed_today else "Today's briefing has not been generated yet."
    return {"id": b.id, "briefing_date": b.briefing_date.isoformat(), "generated_at": b.generated_at.isoformat(), "window_start": b.window_start.isoformat(),
            "window_end": b.window_end.isoformat(), "status": b.status, "stale": stale, "stale_reason": reason, "generator": b.generator,
            "article_count": b.article_count, "sections": b.sections,
            "citations": [{"n": n, "article_id": a.id, "title": a.title, "url": a.raw_meta.get("link") or a.canonical_url, "source": a.source.name,
                           "published_at": a.published_at.isoformat()} for n, a in cites]}


@app.get("/api/briefings", tags=["briefings"])
def briefings(limit: int = Query(30, ge=1, le=365), s: Session = Depends(db)):
    rows = s.scalars(select(Briefing).order_by(Briefing.briefing_date.desc()).limit(limit))
    return [{"briefing_date": b.briefing_date.isoformat(), "generated_at": b.generated_at.isoformat(), "status": b.status, "article_count": b.article_count} for b in rows]


@app.get("/api/briefings/latest", tags=["briefings"], summary="Most recent successful briefing (flagged stale if not today's)")
def briefing_latest(s: Session = Depends(db)):
    b = s.scalar(select(Briefing).where(Briefing.status.in_(("ok", "partial"))).order_by(Briefing.briefing_date.desc()).limit(1))
    if not b:
        raise HTTPException(404, "No briefing has been generated yet. The first one is produced after ingestion at 06:00 America/New_York, or manually by an administrator.")
    return briefing_out(s, b)


@app.get("/api/briefings/{d}", tags=["briefings"])
def briefing_by_date(d: date, s: Session = Depends(db)):
    b = s.scalar(select(Briefing).where(Briefing.briefing_date == d))
    if not b or b.status == "failed":
        raise HTTPException(404, f"No successful briefing for {d.isoformat()}.")
    return briefing_out(s, b)


@app.get("/api/briefings/{d}/print", tags=["briefings"], response_class=HTMLResponse, summary="Print/PDF layout of a briefing")
def briefing_print(d: date, s: Session = Depends(db)):
    from ..briefing.render import render_print
    b = s.scalar(select(Briefing).where(Briefing.briefing_date == d))
    if not b or b.status == "failed":
        raise HTTPException(404, f"No successful briefing for {d.isoformat()}.")
    return HTMLResponse(render_print(briefing_out(s, b)), headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:"})


# ---------------- admin ----------------
def admin(authorization: str | None = Header(None)):
    tok = settings().admin_token
    if not tok:
        raise HTTPException(404, "Not found.")
    if not authorization or not authorization.startswith("Bearer ") or not hmac.compare_digest(authorization[7:].encode(), tok.encode()):
        raise HTTPException(401, "Administrator token required.", headers={"WWW-Authenticate": "Bearer"})


_jobs_lock = threading.Lock()
_running: set[str] = set()


def _spawn(name: str, fn):
    with _jobs_lock:
        if name in _running:
            raise HTTPException(409, f"{name} is already running.")
        _running.add(name)

    def run():
        try:
            from ..worker import record_job
            record_job(name, fn)
            cache.clear()
        finally:
            with _jobs_lock:
                _running.discard(name)
    threading.Thread(target=run, daemon=True).start()
    return {"started": name}


@app.get("/api/admin/status", tags=["admin"], dependencies=[Depends(admin)])
def admin_status(s: Session = Depends(db)):
    runs = s.scalars(select(IngestionRun).order_by(IngestionRun.id.desc()).limit(10))
    errs = s.scalars(select(IngestionError).order_by(IngestionError.id.desc()).limit(25))
    jobs = s.scalars(select(JobRun).order_by(JobRun.id.desc()).limit(20))
    by_status = dict(s.execute(select(Article.classification_status, func.count()).group_by(Article.classification_status)).all())
    return {"running": sorted(_running), "articles_by_status": by_status,
            "runs": [{c.name: getattr(r, c.name) for c in IngestionRun.__table__.columns} for r in runs],
            "errors": [{"at": e.at, "kind": e.kind, "feed_id": e.feed_id, "message": e.message[:300]} for e in errs],
            "jobs": [{"job": j.job, "started_at": j.started_at, "finished_at": j.finished_at, "status": j.status, "detail": j.detail} for j in jobs]}


@app.post("/api/admin/ingest", tags=["admin"], dependencies=[Depends(admin)], status_code=202)
def admin_ingest(full: bool = False):
    from ..worker import ingest_cycle
    return _spawn("ingest", lambda: ingest_cycle("manual", full=full))


@app.post("/api/admin/briefings/regenerate", tags=["admin"], dependencies=[Depends(admin)], status_code=202)
def admin_regenerate():
    from ..briefing.generate import generate_briefing
    return _spawn("briefing", lambda: generate_briefing(trigger="manual"))


# ---------------- connected intelligence (timeline, entities, graph) ----------------
from .intel import router as intel_router  # noqa: E402
app.include_router(intel_router)
from .ask import router as ask_router  # noqa: E402
app.include_router(ask_router)
from .market import router as market_router  # noqa: E402
app.include_router(market_router)
from .coverage import router as coverage_router  # noqa: E402
app.include_router(coverage_router)


# ---------------- static web app ----------------
_dist = settings().web_dist
if _dist.exists():
    app.mount("/assets", StaticFiles(directory=_dist / "assets"), name="assets")
    app.mount("/geo", StaticFiles(directory=_dist / "geo"), name="geo")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found.")
        f = (_dist / path).resolve()
        if path and f.is_file() and _dist.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(_dist / "index.html", headers={"Cache-Control": "no-cache"})
