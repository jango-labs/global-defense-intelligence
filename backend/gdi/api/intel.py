"""Connected-intelligence endpoints: historical timeline, entity search/profiles, entity articles & geography, knowledge-graph
neighbourhoods and relationship evidence. Read-only. Every relationship returned carries status, confidence, verification and
evidence; co-mentions are returned separately and labelled as co-mentions, never as relationships."""
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session

from ..kg.store import MIN_CONFIDENCE
from ..models import Article, ArticleEntity, Contract, Country, CountryDayStat, Entity, EntityAlias, ProcurementAward, Relationship, RelationshipEvidence, Source

router = APIRouter()
PRED_LABEL = {"part_of_unit": "unit of", "contracted_by": "contracted by", "supplies": "supplies", "works_on": "works on", "develops": "develops / builds", "partners_with": "partners with",
              "procures": "procures", "part_of": "part of", "headquartered_in": "headquartered in"}


def _db():
    from .main import db
    yield from db()


def _names(s: Session) -> dict[str, str]:
    return {c.iso2: c.name for c in s.scalars(select(Country))}


# ---------------- timeline ----------------
@router.get("/api/timeline", tags=["timeline"], summary="Per-day article counts per country (cached aggregate) for historical playback")
def timeline(since: date = Query(...), until: date = Query(...), s: Session = Depends(_db)):
    if until < since:
        raise HTTPException(422, "until must not be before since")
    if (until - since).days > 400:
        raise HTTPException(422, "range limited to 400 days")
    days = [since + timedelta(days=i) for i in range((until - since).days + 1)]
    idx = {d: i for i, d in enumerate(days)}
    rows = s.execute(select(CountryDayStat.iso2, CountryDayStat.day, CountryDayStat.n).where(CountryDayStat.day.between(since, until))).all()
    series: dict[str, list[int]] = {}
    totals = [0] * len(days)
    for iso, d, n in rows:
        series.setdefault(iso, [0] * len(days))[idx[d]] = n
    tot = dict(s.execute(text("""select (published_at at time zone 'UTC')::date d, count(*) from articles
        where duplicate_of is null and classification_status='classified' and published_at >= :a and published_at < :b group by 1"""),
        {"a": datetime.combine(since, datetime.min.time(), timezone.utc), "b": datetime.combine(until + timedelta(days=1), datetime.min.time(), timezone.utc)}).all())
    for d, n in tot.items():
        if d in idx:
            totals[idx[d]] = n
    first = s.scalar(select(func.min(CountryDayStat.day)))
    return {"days": [d.isoformat() for d in days], "countries": series, "totals": totals, "data_starts": first.isoformat() if first else None}


# ---------------- entities ----------------
def _entity_or_404(s: Session, eid: int) -> Entity:
    e = s.get(Entity, eid)
    if e is None:
        raise HTTPException(404, "Entity not found.")
    if e.status == "merged" and e.merged_into_id:
        e = s.get(Entity, e.merged_into_id)
    return e


def _ent(e: Entity) -> dict:
    return {"id": e.id, "name": e.name, "kind": e.kind, "origin": e.origin, "article_count": e.article_count}


@router.get("/api/entities", tags=["entities"], summary="Search organisations, programmes, platforms and technologies by name or alias")
def entities(q: str | None = Query(None, max_length=80), kind: str | None = Query(None, pattern=r"^(contractor|agency|service|program|platform|technology|contract_vehicle)$"),
             limit: int = Query(20, ge=1, le=100), s: Session = Depends(_db)):
    qq = select(Entity).where(Entity.status == "active")
    if kind:
        qq = qq.where(Entity.kind == kind)
    if q and q.strip():
        from ..kg.extract import normalize
        n = normalize(q)
        qq = qq.where(or_(Entity.name.ilike(f"%{q.strip()}%"),
                          Entity.id.in_(select(EntityAlias.entity_id).where(EntityAlias.norm.like(f"%{n}%")))))
    rows = s.scalars(qq.order_by(Entity.article_count.desc(), Entity.name).limit(limit))
    return [_ent(e) for e in rows]


def _node_out(s: Session, eid: int | None, iso: str | None, names: dict[str, str]) -> dict:
    if eid:
        e = s.get(Entity, eid)
        return {"type": "entity", "id": e.id, "name": e.name, "kind": e.kind}
    return {"type": "country", "iso2": iso, "name": names.get(iso, iso)}


def _rels_for(s: Session, e: Entity, names: dict[str, str], include_low: bool) -> list[dict]:
    q = select(Relationship).where(or_(Relationship.subj_entity_id == e.id, Relationship.obj_entity_id == e.id))
    if not include_low:
        q = q.where(Relationship.confidence >= MIN_CONFIDENCE)
    out = []
    for r in s.scalars(q.order_by(Relationship.status, Relationship.last_seen.desc().nulls_last())):
        outgoing = r.subj_entity_id == e.id
        other = _node_out(s, r.obj_entity_id, r.obj_iso2, names) if outgoing else _node_out(s, r.subj_entity_id, r.subj_iso2, names)
        out.append({"id": r.id, "predicate": r.predicate, "label": PRED_LABEL.get(r.predicate, r.predicate), "direction": "out" if outgoing else "in",
                    "other": other, "status": r.status, "confidence": round(r.confidence, 2), "verification": r.verification,
                    "evidence_count": r.evidence_count, "source_count": r.source_count,
                    "first_seen": r.first_seen.isoformat() if r.first_seen else None, "last_seen": r.last_seen.isoformat() if r.last_seen else None})
    return out


def _award_brief(aw: ProcurementAward) -> dict:
    return {"id": None, "award_id": aw.id, "title": f"{aw.recipient_name} — {aw.description or 'contract award'}"[:300], "url": aw.url,
            "source": "USAspending.gov (official award record)", "source_kind": "official", "published_at": aw.action_date.isoformat(), "primary_iso2": "US"}


def _article_brief(a: Article) -> dict:
    return {"id": a.id, "title": a.title, "url": a.raw_meta.get("link") or a.canonical_url, "source": a.source.name, "source_kind": a.source.kind,
            "published_at": a.published_at.isoformat(), "primary_iso2": a.primary_iso2}


def _comentions(s: Session, eid: int, kinds: tuple[str, ...], limit: int = 12) -> list[dict]:
    rows = s.execute(text("""select e.id, e.name, e.kind, count(distinct ae2.article_id) n
        from article_entities ae1 join article_entities ae2 on ae2.article_id = ae1.article_id and ae2.entity_id <> ae1.entity_id
        join entities e on e.id = ae2.entity_id join articles a on a.id = ae1.article_id
        where ae1.entity_id = :eid and e.kind = any(:kinds) and e.status = 'active' and a.duplicate_of is null
        group by 1,2,3 order by n desc, e.name limit :lim"""), {"eid": eid, "kinds": list(kinds), "lim": limit}).all()
    return [{"id": i, "name": n, "kind": k, "articles": c} for i, n, k, c in rows]


@router.get("/api/entities/{eid}", tags=["entities"], summary="Profile: aliases, HQ (with provenance), relationships with evidence, contracts, activity")
def entity_profile(eid: int, include_low: bool = False, s: Session = Depends(_db)):
    e = _entity_or_404(s, eid)
    names = _names(s)
    aliases = sorted({a for a in s.scalars(select(EntityAlias.alias).where(EntityAlias.entity_id == e.id)) if a != e.name})
    parent = s.get(Entity, e.parent_id) if e.parent_id else None
    subs = list(s.scalars(select(Entity).where(Entity.parent_id == e.id, Entity.status == "active").order_by(Entity.name)))
    rels = [r for r in _rels_for(s, e, names, include_low) if r["predicate"] not in ("headquartered_in", "part_of")]
    # contracts where this entity is the contractor, the customer or the item
    cond = or_(Contract.contractor_entity_id == e.id, Contract.customer_entity_id == e.id, Contract.item_entity_id == e.id)
    totals = {st: {"count": n, "value_usd": v} for st, n, v in s.execute(select(Contract.status, func.count(), func.sum(Contract.value_amount).filter(Contract.currency == "USD"))
                                                                          .where(cond).group_by(Contract.status)).all()}
    crow = s.execute(select(Contract, Article, ProcurementAward).outerjoin(Article, Article.id == Contract.article_id)
                     .outerjoin(ProcurementAward, ProcurementAward.id == Contract.award_id).where(cond)
                     .order_by(Contract.announced_at.desc()).limit(60)).all()
    contracts = []
    for c, a, aw in crow:
        role = "contractor" if c.contractor_entity_id == e.id else "customer" if c.customer_entity_id == e.id else "item"
        contracts.append({"id": c.id, "kind": c.kind, "status": c.status, "role": role,
                          "contractor": _node_out(s, c.contractor_entity_id, None, names) if c.contractor_entity_id else None,
                          "customer": _node_out(s, c.customer_entity_id, c.customer_iso2, names) if (c.customer_entity_id or c.customer_iso2) else None,
                          "item": _node_out(s, c.item_entity_id, None, names) if c.item_entity_id else None,
                          "value_text": c.value_text, "announced_at": c.announced_at.isoformat(), "sentence": c.sentence,
                          "article": _article_brief(a) if a else _award_brief(aw)})
    # related countries: (a) relationship/contract-based (typed), (b) coverage-based (where the entity is reported; labelled)
    typed_c = {}
    for r in rels:
        if r["other"]["type"] == "country":
            typed_c.setdefault(r["other"]["iso2"], {"iso2": r["other"]["iso2"], "name": r["other"]["name"], "basis": set()})["basis"].add(f"{r['label']} ({r['status']})")
    coverage = s.execute(text("""select ac.iso2, count(distinct a.id) n from article_entities ae join articles a on a.id = ae.article_id
        join article_countries ac on ac.article_id = a.id and (ac.role = 'primary' or ac.score >= 2.5)
        where ae.entity_id = :eid and a.duplicate_of is null group by 1 order by n desc limit 15"""), {"eid": e.id}).all()
    activity = s.execute(text("""select date_trunc('week', a.published_at)::date w, count(*) from article_entities ae join articles a on a.id = ae.article_id
        where ae.entity_id = :eid and a.duplicate_of is null group by 1 order by 1"""), {"eid": e.id}).all()
    recent = s.execute(select(Article).join(ArticleEntity, ArticleEntity.article_id == Article.id).where(ArticleEntity.entity_id == e.id, Article.duplicate_of.is_(None))
                       .order_by(Article.published_at.desc()).limit(6)).scalars().all()
    for a in recent:
        _ = a.source
    return {
        **_ent(e), "aliases": aliases, "confidence": e.confidence,
        "hq": {"iso2": e.hq_iso2, "name": names.get(e.hq_iso2), "basis": e.hq_basis} if e.hq_iso2 else None,
        "parent": _ent(parent) if parent else None, "subsidiaries": [_ent(x) for x in subs],
        "first_seen": e.first_seen.isoformat() if e.first_seen else None, "last_seen": e.last_seen.isoformat() if e.last_seen else None,
        "relationships": rels,
        "contracts": contracts, "contract_totals": totals,
        "countries": {"typed": [dict(v, basis=sorted(v["basis"])) for v in typed_c.values()],
                      "coverage": [{"iso2": i, "name": names.get(i, i), "articles": n} for i, n in coverage]},
        "co_mentions": {"organisations": _comentions(s, e.id, ("contractor", "agency", "service")), "programs_platforms": _comentions(s, e.id, ("program", "platform")),
                        "technologies": _comentions(s, e.id, ("technology",), 8)},
        "activity": [{"week": w.isoformat(), "articles": n} for w, n in activity],
        "recent_articles": [_article_brief(a) for a in recent],
        "notes": "Relationships are extracted only from explicit statements in headlines/feed excerpts and carry their evidence. "
                 "Co-mentions mean the names appeared in the same articles; they are not relationships.",
    }


@router.get("/api/entities/{eid}/articles", tags=["entities"])
def entity_articles(eid: int, offset: int = Query(0, ge=0, le=10_000), limit: int = Query(10, ge=1, le=50), since: datetime | None = None,
                    until: datetime | None = None, s: Session = Depends(_db)):
    from .main import article_out, country_names, load
    e = _entity_or_404(s, eid)
    q = select(Article).join(ArticleEntity, ArticleEntity.article_id == Article.id).where(ArticleEntity.entity_id == e.id, Article.duplicate_of.is_(None))
    if since:
        q = q.where(Article.published_at >= since)
    if until:
        q = q.where(Article.published_at <= until)
    total = s.scalar(select(func.count()).select_from(q.subquery()))
    items = load(s, q.order_by(Article.published_at.desc()).offset(offset).limit(limit))
    names = country_names(s)
    return {"items": [article_out(a, names) for a in items], "total": total, "offset": offset, "limit": limit, "has_more": offset + len(items) < total}


@router.get("/api/entities/{eid}/geo", tags=["entities"], summary="Countries in whose coverage the entity appears (for the globe)")
def entity_geo(eid: int, s: Session = Depends(_db)):
    e = _entity_or_404(s, eid)
    rows = s.execute(text("""select ac.iso2, count(distinct a.id) n, max(a.published_at) last from article_entities ae join articles a on a.id = ae.article_id
        join article_countries ac on ac.article_id = a.id and (ac.role = 'primary' or ac.score >= 2.5)
        where ae.entity_id = :eid and a.duplicate_of is null and a.classification_status = 'classified' group by 1"""), {"eid": e.id}).all()
    typed = {r.obj_iso2 for r in s.scalars(select(Relationship).where(Relationship.subj_entity_id == e.id, Relationship.obj_iso2.is_not(None),
                                                                       Relationship.predicate != "headquartered_in"))}
    return {"entity": _ent(e), "countries": [{"iso2": i, "articles": n, "last_published_at": l.isoformat(), "typed_relationship": i in typed} for i, n, l in rows],
            "hq_iso2": e.hq_iso2}


# ---------------- graph ----------------
@router.get("/api/graph", tags=["graph"], summary="Neighbourhood of an entity or country: typed relationships (+ optional co-mentions)")
def graph(entity: int | None = None, country: str | None = Query(None, pattern=r"^[A-Za-z]{2}$"), comentions: bool = True,
          min_confidence: float = Query(MIN_CONFIDENCE, ge=0, le=1), limit: int = Query(40, ge=5, le=120), s: Session = Depends(_db)):
    if not entity and not country:
        # overview: the most connected nodes
        top = s.execute(text("""select n, count(*) c from (
              select 'e:'||subj_entity_id n from relationships where subj_entity_id is not null and predicate not in ('headquartered_in','part_of')
              union all select 'e:'||obj_entity_id from relationships where obj_entity_id is not null and predicate not in ('headquartered_in','part_of')) x
            group by n order by c desc limit 1""")).first()
        if not top:
            return {"nodes": [], "edges": [], "center": None}
        entity = int(top[0][2:])
    names = _names(s)
    if entity:
        e = _entity_or_404(s, entity)
        center = f"e:{e.id}"
        rq = select(Relationship).where(or_(Relationship.subj_entity_id == e.id, Relationship.obj_entity_id == e.id))
    else:
        iso = country.upper()
        if iso not in names:
            raise HTTPException(404, "Unknown country code.")
        center = f"c:{iso}"
        rq = select(Relationship).where(or_(Relationship.subj_iso2 == iso, Relationship.obj_iso2 == iso))
    rels = list(s.scalars(rq.where(Relationship.confidence >= min_confidence, Relationship.predicate != "headquartered_in").limit(limit)))
    nodes: dict[str, dict] = {}

    def add(eid=None, iso=None):
        if eid:
            k = f"e:{eid}"
            if k not in nodes:
                x = s.get(Entity, eid)
                nodes[k] = {"id": k, "type": "entity", "entity_id": eid, "name": x.name, "kind": x.kind, "articles": x.article_count}
        else:
            k = f"c:{iso}"
            nodes.setdefault(k, {"id": k, "type": "country", "iso2": iso, "name": names.get(iso, iso), "kind": "country"})
        return k
    if center.startswith("e:"):
        add(eid=int(center[2:]))
    else:
        add(iso=center[2:])
    edges = []
    for r in rels:
        a = add(r.subj_entity_id, r.subj_iso2)
        b = add(r.obj_entity_id, r.obj_iso2)
        edges.append({"id": f"r{r.id}", "relationship_id": r.id, "source": a, "target": b, "type": "relationship", "predicate": r.predicate,
                      "label": PRED_LABEL.get(r.predicate, r.predicate), "status": r.status, "confidence": round(r.confidence, 2),
                      "verification": r.verification, "evidence_count": r.evidence_count})
    if comentions:
        if center.startswith("e:"):
            for cm in _comentions(s, int(center[2:]), ("contractor", "agency", "service", "program", "platform"), 14):
                k = add(eid=cm["id"])
                if not any({ed["source"], ed["target"]} == {center, k} for ed in edges):
                    edges.append({"id": f"m{center}-{k}", "source": center, "target": k, "type": "co_mention", "label": f"co-mentioned in {cm['articles']} article(s)",
                                  "articles": cm["articles"]})
        else:
            rows = s.execute(text("""select e.id, count(distinct a.id) n from article_countries ac join articles a on a.id = ac.article_id
                join article_entities ae on ae.article_id = a.id join entities e on e.id = ae.entity_id
                where ac.iso2 = :iso and (ac.role = 'primary' or ac.score >= 2.5) and a.duplicate_of is null and e.status = 'active'
                  and e.kind in ('contractor','program','platform','agency','service')
                group by 1 order by n desc limit 14"""), {"iso": center[2:]}).all()
            for eid, n in rows:
                k = add(eid=eid)
                if not any({ed["source"], ed["target"]} == {center, k} for ed in edges):
                    edges.append({"id": f"m{center}-{k}", "source": center, "target": k, "type": "co_mention", "label": f"in {n} article(s) about this country", "articles": n})
    return {"center": center, "nodes": list(nodes.values()), "edges": edges, "min_confidence": min_confidence,
            "legend": {"relationship": "typed, evidence-backed", "co_mention": "appeared in the same articles (not a relationship)"}}


@router.get("/api/relationships/{rid}", tags=["graph"], summary="A relationship with every supporting article and sentence")
def relationship(rid: int, s: Session = Depends(_db)):
    r = s.get(Relationship, rid)
    if r is None:
        raise HTTPException(404, "Relationship not found.")
    names = _names(s)
    ev = s.execute(select(RelationshipEvidence, Article, Source, ProcurementAward).outerjoin(Article, Article.id == RelationshipEvidence.article_id)
                   .outerjoin(ProcurementAward, ProcurementAward.id == RelationshipEvidence.award_id)
                   .outerjoin(Source, Source.id == RelationshipEvidence.source_id).where(RelationshipEvidence.relationship_id == rid)
                   .order_by(RelationshipEvidence.observed_at.desc().nulls_last())).all()
    return {"id": r.id, "subject": _node_out(s, r.subj_entity_id, r.subj_iso2, names), "predicate": r.predicate, "label": PRED_LABEL.get(r.predicate, r.predicate),
            "object": _node_out(s, r.obj_entity_id, r.obj_iso2, names), "status": r.status, "confidence": round(r.confidence, 2), "verification": r.verification,
            "first_seen": r.first_seen.isoformat() if r.first_seen else None, "last_seen": r.last_seen.isoformat() if r.last_seen else None,
            "evidence": [{"method": e.method, "status": e.status, "confidence": e.confidence, "sentence": e.sentence,
                          "observed_at": e.observed_at.isoformat() if e.observed_at else None,
                          "article": ({"id": a.id, "title": a.title, "url": a.raw_meta.get("link") or a.canonical_url} if a else
                                      {"id": None, "title": f"Award {aw.award_ref or aw.external_id}", "url": aw.url} if aw else None),
                          "source": {"name": src.name, "kind": src.kind} if src else {"name": "GDI name match" if e.method == "name-prefix" else "GDI curated reference", "kind": "reference"}}
                         for e, a, src, aw in ev]}
