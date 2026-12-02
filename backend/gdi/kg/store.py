"""Knowledge-graph persistence: reference data, alias resolution, incremental per-article extraction, relationship
aggregation (status / confidence / verification from evidence), contracts and cached aggregates."""
import logging
from datetime import datetime, timezone

from sqlalchemy import delete, func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..classify.pipeline import gazetteer
from ..db import session
from ..models import (Article, ArticleCountry, ArticleText, ArticleEntity, Contract, Country, Entity, EntityAlias, Relationship, RelationshipEvidence,
                      Source)
from .extract import AliasEntry, AliasIndex, Rel, extract, normalize
from .reference import CASE_SENSITIVE_ALIASES, HQ_BASIS, OTHER, REFERENCE

KG_VERSION = "kg-1.0"
log = logging.getLogger("gdi.kg")
STATUS_RANK = {"confirmed": 3, "reported": 2, "anticipated": 1, "reference": 4}
MIN_CONFIDENCE = 0.6   # relationships below this are kept with their evidence but hidden from profiles/graph by default


def _case_sensitive(alias: str) -> bool:
    return alias in CASE_SENSITIVE_ALIASES or (alias.isupper() and len(alias) <= 6) or bool(any(ch.isdigit() for ch in alias) and len(alias) <= 5)


def _add_alias(s: Session, entity_id: int, alias: str, source: str) -> bool:
    n = normalize(alias)
    if not n:
        return False
    res = s.execute(insert(EntityAlias).values(entity_id=entity_id, alias=alias, norm=n, case_sensitive=_case_sensitive(alias), source=source)
                    .on_conflict_do_nothing(index_elements=["norm"]).returning(EntityAlias.id)).scalar()
    if res is None:
        owner = s.scalar(select(EntityAlias.entity_id).where(EntityAlias.norm == n))
        if owner != entity_id:
            log.info("alias %r already belongs to entity %s; not re-assigned", alias, owner)
        return False
    return True


def ensure_reference(s: Session) -> dict:
    """Idempotent: canonical reference entities + aliases + part_of / headquartered_in reference relationships,
    then merge pre-existing entities whose names resolve to a reference entity."""
    ids: dict[str, int] = {}
    for name, (kind, aliases, hq, parent) in REFERENCE.items():
        ids[name] = _upsert_entity(s, kind, name, "reference", 1.0, hq, HQ_BASIS if hq else None)
    for name, (kind, aliases) in OTHER.items():
        ids[name] = _upsert_entity(s, kind, name, "reference", 1.0, None, None)
    s.flush()
    for name, (kind, aliases, hq, parent) in REFERENCE.items():
        for a in [name] + aliases:
            _add_alias(s, ids[name], a, "reference")
        if parent:
            s.execute(update(Entity).where(Entity.id == ids[name]).values(parent_id=ids[parent]))
            _reference_rel(s, ("entity", ids[name]), "part_of", ("entity", ids[parent]))
        if hq:
            _reference_rel(s, ("entity", ids[name]), "headquartered_in", ("country", hq))
    for name, (kind, aliases) in OTHER.items():
        for a in [name] + aliases:
            _add_alias(s, ids[name], a, "reference")
    # merge legacy entities (from the first lexicon) into their canonical entity when their name resolves to it
    merged = 0
    for e in s.scalars(select(Entity).where(Entity.status == "active", Entity.origin == "reference")).all():
        owner = s.scalar(select(EntityAlias.entity_id).where(EntityAlias.norm == normalize(e.name)))
        if owner is None:
            _add_alias(s, e.id, e.name, "reference")
        elif owner != e.id:
            target = s.get(Entity, owner)
            if target.kind == e.kind or {target.kind, e.kind} <= {"agency", "service"}:
                _merge(s, e.id, owner); merged += 1
    s.flush()
    return {"reference_entities": len(ids), "merged": merged}


def _upsert_entity(s: Session, kind: str, name: str, origin: str, conf: float, hq: str | None, hq_basis: str | None) -> int:
    vals = dict(kind=kind, name=name, origin=origin, confidence=conf, hq_iso2=hq, hq_basis=hq_basis)
    stmt = insert(Entity).values(**vals).on_conflict_do_update(index_elements=["kind", "name"], set_={"hq_iso2": hq, "hq_basis": hq_basis, "origin": origin} if origin == "reference" else {"name": name})
    return s.execute(stmt.returning(Entity.id)).scalar_one()


def _merge(s: Session, src: int, dst: int) -> None:
    """Repoint everything from entity `src` to `dst` and mark `src` merged (kept for audit)."""
    s.execute(text("""insert into article_entities(article_id, entity_id, mentions)
                      select article_id, :dst, mentions from article_entities where entity_id=:src
                      on conflict (article_id, entity_id) do update set mentions = article_entities.mentions + excluded.mentions"""), {"src": src, "dst": dst})
    s.execute(delete(ArticleEntity).where(ArticleEntity.entity_id == src))
    s.execute(update(EntityAlias).where(EntityAlias.entity_id == src).values(entity_id=dst))
    for col in ("contractor_entity_id", "customer_entity_id", "item_entity_id"):
        s.execute(update(Contract).where(getattr(Contract, col) == src).values(**{col: dst}))
    s.execute(update(Entity).where(Entity.id == src).values(status="merged", merged_into_id=dst))


def _node(n: tuple[str, int | str]) -> dict:
    return {"subj_entity_id": n[1]} if n[0] == "entity" else {"subj_iso2": n[1]}


def _rel_key(subj, pred, obj) -> str:
    return f"{subj[0][0]}:{subj[1]}|{pred}|{obj[0][0]}:{obj[1]}"


def _upsert_rel(s: Session, subj, pred, obj, status: str, conf: float) -> int:
    vals = dict(key=_rel_key(subj, pred, obj), predicate=pred, status=status, confidence=conf, verification="single-source")
    vals |= {"subj_entity_id": subj[1]} if subj[0] == "entity" else {"subj_iso2": subj[1]}
    vals |= {"obj_entity_id": obj[1]} if obj[0] == "entity" else {"obj_iso2": obj[1]}
    stmt = insert(Relationship).values(**vals).on_conflict_do_update(index_elements=["key"], set_={"updated_at": func.now()})
    return s.execute(stmt.returning(Relationship.id)).scalar_one()


def _reference_rel(s: Session, subj, pred, obj) -> None:
    rid = _upsert_rel(s, subj, pred, obj, "reference", 1.0)
    s.execute(update(Relationship).where(Relationship.id == rid).values(status="reference", confidence=1.0, verification="reference"))
    # article_id is NULL for reference evidence and NULLs never conflict in a unique index, so check explicitly
    if not s.scalar(select(RelationshipEvidence.id).where(RelationshipEvidence.relationship_id == rid, RelationshipEvidence.method == "reference").limit(1)):
        s.add(RelationshipEvidence(relationship_id=rid, article_id=None, sentence=None, method="reference", status="reference", confidence=1.0))


def build_index(s: Session) -> tuple[AliasIndex, dict[str, int], dict[int, Entity]]:
    rows = s.execute(select(EntityAlias.alias, EntityAlias.case_sensitive, Entity).join(Entity, Entity.id == EntityAlias.entity_id)
                     .where(Entity.status == "active")).all()
    entries = [AliasEntry(f"id:{e.id}", e.kind, alias, cs) for alias, cs, e in rows]
    ents = {e.id: e for _, _, e in rows}
    return AliasIndex(entries), {}, ents


def _country_finder():
    gz = gazetteer()
    return lambda t: [(h.iso2, h.start, h.end) for h in gz.find(t)]


def process_article(s: Session, a: Article, index: AliasIndex, ents: dict[int, Entity], cf, official_sources: set[int]) -> dict:
    official = a.source_id in official_sources
    body = a.feed_excerpt or ""
    full = s.get(ArticleText, a.id)   # licensed full text (e.g. GOV.UK, OGL) when available
    if full:
        body = (body + "\n" + full.text)[:12000]
    ex = extract(a.title, body, index, cf, official)
    # --- discovered organisations: create (or reuse) extracted entities
    key_to_id: dict[str, int] = {}
    for surface, base in ex.discovered:
        k = "new:" + base
        if k in key_to_id:
            continue
        hit = index.resolve(surface) or index.resolve(base)
        if hit:
            key_to_id[k] = int(hit.entity_key[3:]); continue
        existing = s.scalar(select(EntityAlias.entity_id).where(EntityAlias.norm == normalize(base)))
        if existing:
            key_to_id[k] = existing; continue
        eid = _upsert_entity(s, "contractor", base, "extracted", 0.6, None, None)
        _add_alias(s, eid, base, "extracted")
        if normalize(surface) != normalize(base):
            _add_alias(s, eid, surface, "extracted")
        key_to_id[k] = eid
    rid = lambda k: key_to_id[k] if k.startswith("new:") else int(k[3:])  # noqa: E731

    # --- mentions -> article_entities (replace)
    s.execute(delete(ArticleEntity).where(ArticleEntity.article_id == a.id))
    counts: dict[int, int] = {}
    for m in ex.mentions:
        eid = rid(m.key)
        counts[eid] = counts.get(eid, 0) + 1
    for eid, n in counts.items():
        s.add(ArticleEntity(article_id=a.id, entity_id=eid, mentions=n))
    names = {eid: (ents[eid].name if eid in ents else s.get(Entity, eid).name) for eid in counts}
    a.entity_text = " ".join(sorted(set(names.values())))

    # --- replace this article's evidence and contracts (idempotent reprocessing)
    touched = set(s.scalars(select(RelationshipEvidence.relationship_id).where(RelationshipEvidence.article_id == a.id)))
    s.execute(delete(RelationshipEvidence).where(RelationshipEvidence.article_id == a.id))
    s.execute(delete(Contract).where(Contract.article_id == a.id))
    for r in ex.relations:
        subj = ("entity", rid(r.subj[1])) if r.subj[0] == "entity" else r.subj
        obj = ("entity", rid(r.obj[1])) if r.obj[0] == "entity" else r.obj
        if subj == obj:
            continue
        rel_id = _upsert_rel(s, subj, r.predicate, obj, r.status, r.confidence)
        touched.add(rel_id)
        s.execute(insert(RelationshipEvidence).values(relationship_id=rel_id, article_id=a.id, source_id=a.source_id, sentence=r.sentence[:300],
                                                      method=r.method, status=r.status, confidence=r.confidence, observed_at=a.published_at)
                  .on_conflict_do_nothing())
    # one record per (contractor, customer, kind) per article: headline and excerpt often restate the same award
    merged_c: dict[tuple, object] = {}
    for c in ex.contracts:
        k = (c.kind, c.contractor, c.customer_entity, c.customer_iso2)
        if k in merged_c:
            m = merged_c[k]
            m.item = m.item or c.item
            m.value_text, m.value_amount, m.currency = (m.value_text, m.value_amount, m.currency) if m.value_text else (c.value_text, c.value_amount, c.currency)
            m.confidence = max(m.confidence, c.confidence)
        else:
            merged_c[k] = c
    for c in merged_c.values():
        s.execute(insert(Contract).values(article_id=a.id, contractor_entity_id=rid(c.contractor) if c.contractor else None,
                                          customer_entity_id=rid(c.customer_entity) if c.customer_entity else None, customer_iso2=c.customer_iso2,
                                          item_entity_id=rid(c.item) if c.item else None, kind=c.kind, status=c.status, value_text=c.value_text,
                                          value_amount=c.value_amount, currency=c.currency, sentence=c.sentence[:300], confidence=c.confidence,
                                          announced_at=a.published_at).on_conflict_do_nothing())
    # --- country fallback from a verified headquarters (only when the article names no country and exactly one HQ applies)
    note = None
    if a.primary_iso2 is None:
        hqs = {ents[e].hq_iso2 for e in counts if e in ents and ents[e].kind == "contractor" and ents[e].hq_iso2}
        if len(hqs) == 1:
            iso = hqs.pop()
            if not s.get(ArticleCountry, (a.id, iso)):
                s.add(ArticleCountry(article_id=a.id, iso2=iso, role="primary", score=0.5, method="entity-hq"))
            a.primary_iso2, a.scope = iso, "national"
            note = f"primary country from the headquarters of the named company ({iso}, curated reference)"
            a.relevance_basis = (a.relevance_basis or {}) | {"notes": list((a.relevance_basis or {}).get("notes", [])) + [note]}
    a.kg_version = KG_VERSION
    s.flush()
    return {"touched": touched, "mentions": len(counts), "relations": len(ex.relations), "contracts": len(ex.contracts), "hq_country": bool(note)}


def recompute_relationships(s: Session, ids: set[int]) -> None:
    """Status/confidence/verification/first/last seen derived from evidence; relationships left without evidence are removed."""
    if not ids:
        return
    rows = s.execute(text("""
        select r.id,
               count(e.id) as n, count(distinct e.source_id) as srcs,
               max(case e.status when 'reference' then 4 when 'confirmed' then 3 when 'reported' then 2 when 'anticipated' then 1 else 0 end) as best,
               max(e.confidence) as conf, min(e.observed_at) as first, max(e.observed_at) as last,
               bool_or(s.kind = 'official') as official, bool_or(e.method = 'reference') as ref
        from relationships r left join relationship_evidence e on e.relationship_id = r.id left join sources s on s.id = e.source_id
        where r.id = any(:ids) group by r.id"""), {"ids": list(ids)}).all()
    inv = {4: "reference", 3: "confirmed", 2: "reported", 1: "anticipated", 0: "inferred"}
    for rid, n, srcs, best, conf, first, last, official, ref in rows:
        if n == 0:
            s.execute(delete(Relationship).where(Relationship.id == rid)); continue
        name_match = best == 0
        ver = "reference" if ref else "name-match" if name_match else "official" if official else "corroborated" if srcs >= 2 else "single-source"
        s.execute(update(Relationship).where(Relationship.id == rid).values(
            evidence_count=n, source_count=srcs, status=inv[best], confidence=min(0.95, (conf or 0) + 0.05 * max(0, (srcs or 0) - 1)) if not ref else 1.0,
            verification=ver, first_seen=first, last_seen=last))


def refresh_entity_stats(s: Session) -> None:
    s.execute(text("""update entities e set article_count = coalesce(x.n, 0), first_seen = x.f, last_seen = x.l
                      from (select en.id, count(a.id) n, min(a.published_at) f, max(a.published_at) l
                            from entities en left join article_entities ae on ae.entity_id = en.id
                            left join articles a on a.id = ae.article_id and a.duplicate_of is null
                            group by en.id) x where x.id = e.id"""))


def refresh_country_days(s: Session, days: set | None = None) -> int:
    """Cached per-country per-day counts used by the timeline (classified, de-duplicated; primary or headline mention).
    `days` = the UTC days to recompute (those of the articles just processed); None = full rebuild."""
    if days is not None and not days:
        return 0
    params = {}
    if days is None:
        s.execute(text("delete from country_day_stats"))
        cond = ""
    else:
        params["days"] = sorted(days)
        s.execute(text("delete from country_day_stats where day = any(:days)"), params)
        cond = "and (a.published_at at time zone 'UTC')::date = any(:days)"
    res = s.execute(text(f"""insert into country_day_stats(iso2, day, n)
        select ac.iso2, (a.published_at at time zone 'UTC')::date, count(distinct a.id)
        from article_countries ac join articles a on a.id = ac.article_id
        where a.duplicate_of is null and a.classification_status = 'classified' and (ac.role = 'primary' or ac.score >= 2.5) {cond}
        group by 1, 2"""), params)
    return res.rowcount


def process_pending(limit: int = 5000, reprocess: bool = False) -> dict:
    stats = {"articles": 0, "mentions": 0, "relations": 0, "contracts": 0, "hq_country": 0}
    with session() as s:
        stats |= ensure_reference(s)
    with session() as s:
        index, _, ents = build_index(s)
        official = set(s.scalars(select(Source.id).where(Source.kind == "official")))
        q = select(Article).where(Article.classification_status != "pending").order_by(Article.id).limit(limit)
        if not reprocess:
            q = q.where(Article.kg_version.is_distinct_from(KG_VERSION))
        arts = list(s.scalars(q))
        cf = _country_finder()
        touched: set[int] = set()
        for a in arts:
            r = process_article(s, a, index, ents, cf, official)
            touched |= r["touched"]
            stats["articles"] += 1
            for k in ("mentions", "relations", "contracts"):
                stats[k] += r[k]
            stats["hq_country"] += r["hq_country"]
        recompute_relationships(s, touched)
        refresh_entity_stats(s)
        days = {a.published_at.astimezone(timezone.utc).date() for a in arts}
        stats["country_day_rows"] = refresh_country_days(s, None if reprocess or len(arts) > 500 else days)
    return stats


def rebuild() -> dict:
    """Drop everything the graph derived from articles (extracted entities, aliases, merges, evidence, contracts,
    article links) and re-run from scratch. Safe because the graph is fully reproducible from stored articles + reference data."""
    with session() as s:
        s.execute(text("delete from relationship_evidence; delete from relationships; delete from contracts; delete from article_entities"))
        s.execute(text("update procurement_awards set kg_version = null, recipient_entity_id = null, customer_entity_id = null"))
        s.execute(text("update entities set status='active', merged_into_id=null where status='merged'"))
        s.execute(text("delete from entity_aliases"))
        s.execute(text("delete from entities where origin in ('extracted', 'official')"))
        s.execute(text("update articles set kg_version=null"))
        s.execute(text("""update articles set primary_iso2=null, scope='global' where id in
                          (select article_id from article_countries where method='entity-hq')"""))
        s.execute(text("delete from article_countries where method='entity-hq'"))
    out = process_pending(100000, reprocess=True)
    from .awards import process_awards
    out["awards"] = process_awards(reprocess=True)
    return out
