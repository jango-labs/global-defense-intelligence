"""Phase 5 market intelligence API: watchlists, alerts, procurement events. Reads are open (like the rest of GDI on the tailnet);
writes need the workspace token (Authorization: Bearer ...), and are disabled entirely when no token is configured."""
import hmac
from datetime import datetime, timezone
from html import escape

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi import Response
from pydantic import BaseModel, Field
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..config import settings
from . import trust
from .coverage import country_sources
from ..market import events as ev_mod
from ..market import fx, watch
from ..models import DOMAINS, REGIONS, Alert, AlertRule, Country, Entity, Watchlist, WatchItem

router = APIRouter()
MAX_LISTS, MAX_ITEMS = 20, 40


def _db():
    from .main import db
    yield from db()


def workspace(request: Request, authorization: str | None = Header(None)):
    """Write access: the workspace token (Bearer), or a trusted-device session that is ALSO on a verified private path (see trust.py)."""
    tok = settings().workspace_token
    if not tok:
        raise HTTPException(404, "Not found.")
    if authorization and authorization.startswith("Bearer ") and hmac.compare_digest(authorization[7:].encode(), tok.encode()):
        return
    if trust.session_ok(request):
        return
    raise HTTPException(401, "Workspace token required.", headers={"WWW-Authenticate": "Bearer"})


class ItemIn(BaseModel):
    target_type: str = Field(..., pattern="^(country|entity|keyword|technology|domain|region)$")
    target_ref: str = Field(..., min_length=1, max_length=80)
    label: str | None = Field(None, max_length=120)


class ListIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    description: str | None = Field(None, max_length=300)
    items: list[ItemIn] = Field(default_factory=list, max_length=MAX_ITEMS)
    triggers: list[str] = Field(default_factory=lambda: ["new", "status_up"])
    min_status: str = Field("anticipated", pattern="^(signal|anticipated|reported|announced|confirmed)$")
    include_articles: bool = True
    enabled: bool = True


def _validate_items(s: Session, items: list[ItemIn]) -> list[ItemIn]:
    out, seen = [], set()
    countries = {c for c in s.scalars(select(Country.iso2))}
    for it in items:
        ref = it.target_ref.strip()
        t = it.target_type
        if t == "country":
            ref = ref.upper()
            if ref not in countries:
                raise HTTPException(422, f"Unknown country code {ref!r}.")
        elif t == "entity":
            e = s.get(Entity, int(ref)) if ref.isdigit() else None
            if not e:
                raise HTTPException(422, f"Unknown entity {ref!r}.")
            it.label = it.label or e.name
        elif t == "domain":
            ref = ref.lower()
            if ref not in DOMAINS:
                raise HTTPException(422, f"Unknown domain {ref!r}.")
        elif t == "region":
            ref = ref.upper()
            if ref not in REGIONS:
                raise HTTPException(422, f"Unknown region {ref!r}.")
        elif t in ("keyword", "technology"):
            if len(ref) < 3 or len(ref) > 60 or not any(ch.isalnum() for ch in ref):
                raise HTTPException(422, "Keywords need at least 3 characters.")
            ref = ref.lower()
        if (t, ref) in seen:
            continue
        seen.add((t, ref))
        out.append(ItemIn(target_type=t, target_ref=ref, label=(it.label or "")[:120] or None))
    return out


def _list_out(wl: Watchlist, unseen: int = 0) -> dict:
    r = wl.rule
    return {"id": wl.id, "name": wl.name, "description": wl.description, "created_at": wl.created_at.isoformat(), "unseen": unseen,
            "items": [{"id": i.id, "target_type": i.target_type, "target_ref": i.target_ref, "label": i.label} for i in wl.items],
            "rule": {"enabled": r.enabled, "triggers": r.triggers, "min_status": r.min_status, "include_articles": r.include_articles,
                     "armed": r.cursor_event_id is not None, "last_evaluated_at": r.last_evaluated_at.isoformat() if r.last_evaluated_at else None} if r else None}


def _apply(s: Session, wl: Watchlist, body: ListIn):
    triggers = [t for t in body.triggers if t in watch.TRIGGERS]
    if not triggers:
        raise HTTPException(422, "Choose at least one trigger (new, status_up, deadline_near).")
    items = _validate_items(s, body.items)
    wl.name, wl.description = body.name.strip(), (body.description or None)
    wl.items.clear()
    s.flush()
    for it in items:
        wl.items.append(WatchItem(target_type=it.target_type, target_ref=it.target_ref, label=it.label))
    if wl.rule is None:
        wl.rule = AlertRule(triggers=triggers)
    wl.rule.triggers, wl.rule.min_status = triggers, body.min_status
    wl.rule.include_articles, wl.rule.enabled = body.include_articles, body.enabled


@router.get("/api/watch/status", tags=["watch"], summary="Whether watchlist editing is enabled, and whether this device is trusted")
def status(request: Request, response: Response):
    via = trust.trusted_via(request)
    ok, refresh = trust.cookie_valid(request.cookies.get(trust.COOKIE))
    if ok and via and refresh:
        trust.set_cookie(response, request)       # sliding lifetime: renewed at most weekly, only on the private path
    return {"writable": bool(settings().workspace_token), "private_path": via, "trusted_session": bool(ok and via)}


@router.post("/api/watch/session", tags=["watch"], summary="Trust this device (only from the verified private Tailscale path)")
def start_session(request: Request, response: Response):
    if not settings().workspace_token:
        raise HTTPException(404, "Not found.")
    via = trust.require_private_path(request)
    if not trust.same_origin(request):
        raise HTTPException(403, "Cross-origin request refused.")
    trust.set_cookie(response, request)
    return {"trusted_session": True, "private_path": via}


@router.post("/api/watch/session/lock", tags=["watch"], summary="Lock the Watchlist on this device")
def lock_session(request: Request, response: Response):
    if not trust.same_origin(request):
        raise HTTPException(403, "Cross-origin request refused.")
    trust.revoke_cookie(request.cookies.get(trust.COOKIE))     # server-side: a copy of this cookie stops working at once
    trust.clear_cookie(response)
    return {"trusted_session": False}


@router.post("/api/watch/session/revoke-all", tags=["watch"], dependencies=[Depends(workspace)], summary="Revoke every trusted device")
def revoke_all(response: Response):
    trust.bump_epoch()
    trust.clear_cookie(response)
    return {"trusted_session": False, "revoked": "all"}


@router.get("/api/watch/auth", tags=["watch"], dependencies=[Depends(workspace)], summary="Check a workspace token")
def auth_check():
    return {"ok": True}


@router.get("/api/watch/lists", tags=["watch"], summary="Watchlists with their items, alert rule and unseen-alert counts")
def lists(s: Session = Depends(_db)):
    counts = dict(s.execute(text("select watchlist_id, count(*) from alerts where state = 'new' group by 1")).all())
    return {"lists": [_list_out(w, counts.get(w.id, 0)) for w in s.scalars(select(Watchlist).order_by(Watchlist.id))]}


@router.post("/api/watch/lists", tags=["watch"], dependencies=[Depends(workspace)], status_code=201)
def create_list(body: ListIn, s: Session = Depends(_db)):
    if s.scalar(text("select count(*) from watchlists")) >= MAX_LISTS:
        raise HTTPException(409, f"At most {MAX_LISTS} watchlists.")
    if s.scalar(select(Watchlist.id).where(Watchlist.name == body.name.strip())):
        raise HTTPException(409, "A watchlist with that name exists.")
    wl = Watchlist(name=body.name.strip())
    s.add(wl)
    s.flush()
    _apply(s, wl, body)
    s.flush()
    return _list_out(wl)


@router.put("/api/watch/lists/{lid}", tags=["watch"], dependencies=[Depends(workspace)])
def update_list(lid: int, body: ListIn, s: Session = Depends(_db)):
    wl = s.get(Watchlist, lid)
    if not wl:
        raise HTTPException(404, "No such watchlist.")
    clash = s.scalar(select(Watchlist.id).where(Watchlist.name == body.name.strip(), Watchlist.id != lid))
    if clash:
        raise HTTPException(409, "A watchlist with that name exists.")
    _apply(s, wl, body)
    s.flush()
    return _list_out(wl)


@router.delete("/api/watch/lists/{lid}", tags=["watch"], dependencies=[Depends(workspace)], status_code=204)
def delete_list(lid: int, s: Session = Depends(_db)):
    wl = s.get(Watchlist, lid)
    if not wl:
        raise HTTPException(404, "No such watchlist.")
    s.delete(wl)
    return Response(status_code=204)


@router.get("/api/watch/lists/{lid}/preview", tags=["watch"], summary="What this watchlist would have matched recently (nothing is written)")
def preview(lid: int, days: int = Query(30, ge=1, le=180), s: Session = Depends(_db)):
    if not s.get(Watchlist, lid):
        raise HTTPException(404, "No such watchlist.")
    return watch.preview(s, lid, days)


def _alert_out(a: Alert, wname: str, extra: dict) -> dict:
    return {"id": a.id, "watchlist_id": a.watchlist_id, "watchlist": wname, "trigger": a.trigger, "title": a.title, "detail": a.detail,
            "matched": a.matched, "status": a.status, "state": a.state, "created_at": a.created_at.isoformat(),
            "event_id": a.event_id, "article_id": a.article_id, **extra}


@router.get("/api/watch/alerts", tags=["watch"], summary="In-app alert inbox")
def alerts(state: str = Query("new", pattern="^(new|seen|dismissed|all)$"), watchlist_id: int | None = None,
           limit: int = Query(50, ge=1, le=200), s: Session = Depends(_db)):
    q = select(Alert, Watchlist.name).join(Watchlist, Watchlist.id == Alert.watchlist_id).order_by(Alert.id.desc()).limit(limit)
    if state != "all":
        q = q.where(Alert.state == state)
    if watchlist_id:
        q = q.where(Alert.watchlist_id == watchlist_id)
    rows = s.execute(q).all()
    art_ids = [a.article_id for a, _ in rows if a.article_id]
    arts = {r.id: r for r in s.execute(text("select a.id, a.canonical_url, a.raw_meta->>'link' as link, src.name as source from articles a join sources src on src.id = a.source_id "
                                            "where a.id = any(:ids)"), {"ids": art_ids}).all()} if art_ids else {}
    ev_ids = [a.event_id for a, _ in rows if a.event_id]
    evs = {r.id: r for r in s.execute(text("select e.id, e.url, e.currency, e.amount_original, e.amount_text, e.currency_ambiguous, e.announced_at from procurement_events e "
                                           "where e.id = any(:ids)"), {"ids": ev_ids}).all()} if ev_ids else {}
    out = []
    for a, wname in rows:
        extra = {}
        if a.article_id in arts:
            r = arts[a.article_id]
            extra = {"url": r.link or r.canonical_url, "source": r.source}
        elif a.event_id in evs:
            r = evs[a.event_id]
            extra = {"url": r.url, "amount_text": r.amount_text, "currency": r.currency, "amount": r.amount_original,
                     "currency_ambiguous": r.currency_ambiguous, "announced_at": r.announced_at.isoformat()}
        out.append(_alert_out(a, wname, extra))
    total_new = s.scalar(text("select count(*) from alerts where state = 'new'"))
    return {"alerts": out, "new": total_new}


class StateIn(BaseModel):
    ids: list[int] = Field(default_factory=list, max_length=200)
    state: str = Field(..., pattern="^(new|seen|dismissed)$")
    all_new: bool = False


@router.post("/api/watch/alerts/state", tags=["watch"], dependencies=[Depends(workspace)])
def set_alert_state(body: StateIn, s: Session = Depends(_db)):
    if body.all_new:
        n = s.execute(text("update alerts set state = :st where state = 'new'"), {"st": body.state}).rowcount
    else:
        n = s.execute(text("update alerts set state = :st where id = any(:ids)"), {"st": body.state, "ids": body.ids}).rowcount
    return {"updated": n}


@router.post("/api/watch/evaluate", tags=["watch"], dependencies=[Depends(workspace)], summary="Evaluate alert rules now")
def evaluate(s: Session = Depends(_db)):
    return watch.evaluate_all(s)


@router.get("/api/watch/feed.atom", tags=["watch"], summary="Atom feed of recent alerts (read-only)")
def atom(s: Session = Depends(_db)):
    rows = s.execute(text("select a.id, a.title, a.created_at, a.status, a.trigger, w.name as wl from alerts a join watchlists w on w.id = a.watchlist_id "
                          "where a.state <> 'dismissed' order by a.id desc limit 50")).all()
    now = datetime.now(timezone.utc).isoformat()
    ent = "".join(f"<entry><id>tag:gdi,2026:alert-{r.id}</id><title>{escape(r.title)}</title><updated>{r.created_at.isoformat()}</updated>"
                  f"<summary>{escape(r.wl)} · {escape(r.trigger)}{' · ' + escape(r.status) if r.status else ''}</summary></entry>" for r in rows)
    xml = f'<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom"><id>tag:gdi,2026:alerts</id><title>GDI watchlist alerts</title><updated>{now}</updated>{ent}</feed>'
    return Response(xml, media_type="application/atom+xml")


# ---------------- procurement events (read-only) ----------------
@router.get("/api/market/events", tags=["market"], summary="Procurement events with evidence status; optional indicative conversion")
def events(country: str | None = Query(None, min_length=2, max_length=2), entity: int | None = None,
           status: str | None = Query(None, pattern="^(confirmed|announced|reported|anticipated|signal)$"),
           stage: str | None = Query(None, max_length=14), q: str | None = Query(None, max_length=80),
           to: str | None = Query(None, pattern="^[A-Z]{3}$"), limit: int = Query(30, ge=1, le=100), offset: int = Query(0, ge=0, le=5000),
           s: Session = Depends(_db)):
    where, p = ["e.relevance_state = 'active'"], {"lim": limit, "off": offset}
    if country:
        where.append("(e.buyer_iso2 = :c or e.supplier_iso2 = :c or exists (select 1 from entities x where x.id = e.supplier_entity_id and x.hq_iso2 = :c))")
        p["c"] = country.upper()
    if entity:
        where.append("(:en in (e.supplier_entity_id, e.buyer_entity_id, e.item_entity_id))")
        p["en"] = entity
    if status:
        where.append("e.status = :st")
        p["st"] = status
    if stage:
        where.append("e.stage = :sg")
        p["sg"] = stage
    if q:
        where.append("e.search_tsv @@ websearch_to_tsquery('simple', :q)")
        p["q"] = q
    w = " and ".join(where)
    total = s.scalar(text(f"select count(*) from procurement_events e where {w}"), p)
    rows = s.execute(text(f"""select e.id, e.stage, e.status, e.title_original, e.title_en, e.language, e.buyer_iso2, e.supplier_entity_id,
                                     (select name from entities x where x.id = e.supplier_entity_id) as supplier, e.amount_original, e.currency,
                                     e.currency_ambiguous, e.amount_text, e.announced_at, e.url, e.deadline_at,
                                     (select bool_or(v.is_official) from procurement_evidence v where v.event_id = e.id) as has_official,
                                     (select count(*) from procurement_evidence v where v.event_id = e.id) as evidence_n
                              from procurement_events e where {w} order by e.announced_at desc, e.id desc limit :lim offset :off"""), p).all()
    out = []
    for r in rows:
        d = {"id": r.id, "stage": r.stage, "status": r.status, "title": r.title_original, "title_en": r.title_en, "language": r.language,
             "buyer_iso2": r.buyer_iso2, "supplier_id": r.supplier_entity_id, "supplier": r.supplier, "amount": r.amount_original,
             "currency": r.currency, "currency_ambiguous": r.currency_ambiguous, "amount_text": r.amount_text,
             "announced_at": r.announced_at.isoformat(), "deadline_at": r.deadline_at.isoformat() if r.deadline_at else None,
             "url": r.url, "has_official_evidence": bool(r.has_official), "evidence_count": r.evidence_n}
        if to and r.currency and r.amount_original is not None and not r.currency_ambiguous:
            d["indicative"] = fx.convert(s, r.amount_original, r.currency, to, r.announced_at)
        out.append(d)
    return {"total": total, "events": out}


@router.get("/api/market/events/{eid}", tags=["market"], summary="One event with its evidence and status history")
def event_detail(eid: int, s: Session = Depends(_db)):
    e = s.execute(text("select * from procurement_events where id = :i"), {"i": eid}).mappings().first()
    if not e:
        raise HTTPException(404, "No such event.")
    evid = s.execute(text("""select v.id, v.source_class, v.is_official, v.sentence, v.document_ref, v.language, v.retrieved_at, v.article_id, v.award_id,
                                    src.name as source from procurement_evidence v left join sources src on src.id = v.source_id where v.event_id = :i order by v.id"""), {"i": eid}).mappings().all()
    hist = s.execute(text("select old_status, new_status, reason, at from procurement_status_history where event_id = :i order by id"), {"i": eid}).mappings().all()
    d = {k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in e.items() if k != "search_tsv"}
    return {"event": d, "evidence": [{k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in r.items()} for r in evid],
            "history": [{k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in r.items()} for r in hist],
            "links": __import__("gdi.market.links", fromlist=["links_for"]).links_for(s, eid)}


@router.get("/api/market/audit", tags=["market"], summary="Status-invariant audit")
def audit(s: Session = Depends(_db)):
    return ev_mod.audit(s)


# ---------------- international procurement and budgets (read-only) ----------------
@router.get("/api/market/overview", tags=["market"], summary="Procurement-record counts per buyer country (globe layer) and the coverage meter")
def overview(s: Session = Depends(_db)):
    from .main import cache
    def build():
        rows = s.execute(text("""select buyer_iso2 as iso2, count(*) as n, count(*) filter (where status = 'confirmed') as confirmed,
                                        count(*) filter (where status = 'anticipated') as anticipated, count(*) filter (where status in ('reported','announced')) as reported
                                 from procurement_events where relevance_state = 'active' and buyer_iso2 is not null and announced_at >= now() - interval '365 days' group by 1""")).all()
        total = s.scalar(text("select count(*) from procurement_events where relevance_state = 'active'"))
        official = s.scalar(text("select count(*) from procurement_events e where e.relevance_state = 'active' and exists (select 1 from procurement_evidence v where v.event_id = e.id and v.is_official)"))
        non_us = s.scalar(text("select count(*) from procurement_events where relevance_state = 'active' and coalesce(buyer_iso2, '') <> 'US'"))
        by_source = s.execute(text("""select x.key, x.name, x.licence, x.attribution, count(e.id) as n, max(e.announced_at) as latest,
                                             count(distinct e.buyer_iso2) as countries
                                      from sources x left join procurement_events e on e.source_id = x.id and e.relevance_state = 'active'
                                      where x.key in ('usaspending','ted','uk_fts','austender','canadabuys','sipri_milex') or e.id is not null
                                      group by x.key, x.name, x.licence, x.attribution, x.id order by n desc""")).all()
        budget = s.execute(text("""select b.iso2, b.year, b.value as usd_m, (select g.value from budget_figures g where g.iso2 = b.iso2 and g.year = b.year and g.metric = 'milex_gdp_share'
                                                                          and g.source_id = b.source_id) as gdp_pct
                                   from budget_figures b where b.metric = 'milex_constant_usd'
                                     and b.year = (select max(year) from budget_figures x where x.iso2 = b.iso2 and x.metric = 'milex_constant_usd')""")).all()
        official_countries = s.scalar(text("""select count(distinct e.buyer_iso2) from procurement_events e where e.relevance_state = 'active' and e.buyer_iso2 is not null
                                             and exists (select 1 from procurement_evidence v where v.event_id = e.id and v.is_official)"""))
        return {"countries": [dict(r._mapping) for r in rows], "total_events": total, "events_with_official_evidence": official, "non_us_events": non_us,
                "countries_with_official_records": official_countries, "budget_countries": len(budget), "budget": [{"iso2": r.iso2, "year": r.year, "usd_m": r.usd_m, "gdp_pct": r.gdp_pct} for r in budget],
                "sources": [{"key": r.key, "name": r.name, "licence": r.licence, "attribution": r.attribution, "events": r.n, "countries": r.countries,
                             "latest": r.latest.isoformat() if r.latest else None} for r in by_source]}
    return cache.get("market-overview", 300, build)


@router.get("/api/market/countries/{iso2}", tags=["market"], summary="Procurement and budget picture for one country")
def country_market(iso2: str, s: Session = Depends(_db)):
    iso = iso2.upper()
    if not s.get(Country, iso):
        raise HTTPException(404, "Unknown country.")
    by_status = dict(s.execute(text("select status, count(*) from procurement_events where relevance_state = 'active' and buyer_iso2 = :c group by 1"), {"c": iso}).all())
    by_stage = dict(s.execute(text("select stage, count(*) from procurement_events where relevance_state = 'active' and buyer_iso2 = :c group by 1"), {"c": iso}).all())
    sources = s.execute(text("""select x.key, x.name, x.attribution, x.licence, count(*) as n, max(e.announced_at) as latest from procurement_events e
                                join sources x on x.id = e.source_id where e.relevance_state = 'active' and e.buyer_iso2 = :c group by 1,2,3,4 order by n desc"""), {"c": iso}).all()
    suppliers = s.execute(text("""select coalesce(en.name, e.supplier_name) as name, e.supplier_entity_id as id, count(*) as n
                                  from procurement_events e left join entities en on en.id = e.supplier_entity_id
                                  where e.relevance_state = 'active' and e.buyer_iso2 = :c and coalesce(en.name, e.supplier_name) is not null group by 1,2 order by n desc limit 8"""), {"c": iso}).all()
    budget = s.execute(text("""select metric, year, value, unit, basis from budget_figures where iso2 = :c and year >= extract(year from now())::int - 12 order by year"""), {"c": iso}).all()
    series: dict[str, dict] = {}
    for b in budget:
        d = series.setdefault(b.metric, {"unit": b.unit, "basis": b.basis, "points": []})
        d["points"].append({"year": b.year, "value": round(b.value, 3)})
    attribution = s.scalar(text("select attribution from sources where key = 'sipri_milex'")) if series else None
    return {"iso2": iso, "name": s.get(Country, iso).name, "total": sum(by_status.values()), "by_status": by_status, "by_stage": by_stage,
            "sources": [{"key": r.key, "name": r.name, "attribution": r.attribution, "licence": r.licence, "events": r.n, "latest": r.latest.isoformat() if r.latest else None} for r in sources],
            "top_suppliers": [{"id": r.id, "name": r.name, "events": r.n} for r in suppliers], "budget": series, "budget_attribution": attribution,
            "coverage": "official records" if sources else "none: no adopted official procurement feed covers this buyer country",
            "source_coverage": country_sources(s, iso)}
