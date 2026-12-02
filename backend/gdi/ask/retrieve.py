"""Evidence retrieval for Ask GDI (PostgreSQL only). Produces a single numbered evidence pack: articles, official awards and
reported contracts, typed relationships (with provenance), and computed statistics. Every item keeps its IDs, URL, date and source."""
import re
import time
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from .scope import Scope

MAX_ARTICLES = 12
MAX_CONTRACTS = 10
MAX_RELS = 10


@dataclass
class Evidence:
    items: list[dict] = field(default_factory=list)   # each: id "S#", type, ... (see _add)
    stats: dict = field(default_factory=dict)
    timings: dict = field(default_factory=dict)
    searched: dict = field(default_factory=dict)

    def add(self, item: dict) -> str:
        sid = f"S{len(self.items) + 1}"
        self.items.append({"id": sid, **item})
        return sid


def _tsq(words: list[str]) -> str | None:
    w = [re.sub(r"[^a-z0-9]", "", x) for x in words]
    w = [x for x in w if len(x) >= 3]
    return " | ".join(dict.fromkeys(w)) or None


def _period(sc: Scope) -> tuple[datetime | None, datetime | None]:
    a = datetime.combine(date.fromisoformat(sc.since), datetime.min.time(), timezone.utc) if sc.since else None
    b = datetime.combine(date.fromisoformat(sc.until), datetime.max.time(), timezone.utc) if sc.until else None
    return a, b


_CONTRACTS_SQL = """
            select c.id, c.kind, c.status, c.value_text, c.value_amount, c.currency, c.sentence, c.announced_at, c.customer_iso2,
                   ce.name as contractor, ce.id as contractor_id, cu.name as customer, cu.id as customer_id, it.name as item, it.id as item_id,
                   a.id as article_id, coalesce(a.raw_meta->>'link', a.canonical_url) as article_url, s.name as source, s.kind as source_kind,
                   aw.id as award_id, aw.url as award_url, aw.award_ref,
                   (case when cast(:tsq as text) is null then 0 else coalesce(ts_rank_cd(aw.search_tsv, to_tsquery('english', cast(:tsq as text))), 0)
                         + ts_rank_cd(to_tsvector('english', c.sentence), to_tsquery('english', cast(:tsq as text))) end) as text_rank
            from contracts c left join entities ce on ce.id = c.contractor_entity_id left join entities cu on cu.id = c.customer_entity_id
            left join entities it on it.id = c.item_entity_id left join articles a on a.id = c.article_id left join sources s on s.id = a.source_id
            left join procurement_awards aw on aw.id = c.award_id
            where (cast(:since as timestamptz) is null or c.announced_at >= :since) and (cast(:until as timestamptz) is null or c.announced_at <= :until)
              and (
                (cast(:ents as int[]) is not null and (c.contractor_entity_id = any(:ents) or c.customer_entity_id = any(:ents) or c.item_entity_id = any(:ents))
                 and (cast(:anchor as int[]) is null or c.contractor_entity_id = any(:anchor) or c.customer_entity_id = any(:anchor) or c.item_entity_id = any(:anchor)))
                or (cast(:countries as text[]) is not null and (c.customer_iso2 = any(:countries)))
                or (cast(:ents as int[]) is null and cast(:countries as text[]) is null and cast(:tsq as text) is not null
                    and (aw.search_tsv @@ to_tsquery('english', cast(:tsq as text)) or to_tsvector('english', c.sentence) @@ to_tsquery('english', cast(:tsq as text))))
              )
            order by text_rank desc, (c.status = 'confirmed') desc, c.value_amount desc nulls last, c.announced_at desc
            limit :lim"""


_ARTICLES_SQL = """
        with cand as (
          select a.id, a.title, a.published_at, a.relevance, a.primary_iso2, s.name as source, s.kind as source_kind,
                 coalesce(a.raw_meta->>'link', a.canonical_url) as url, coalesce(a.ai_summary, a.feed_excerpt) as summary,
                 case when a.ai_summary is not null then 'ai' else 'feed' end as summary_kind,
                 (case when cast(:tsq as text) is null then 0 else ts_rank_cd(a.search_tsv, to_tsquery('english', cast(:tsq as text)))
                       + coalesce(ts_rank_cd(t.search_tsv, to_tsquery('english', cast(:tsq as text))), 0) * 0.5 end) as text_rank,
                 (select array_agg(cast(ac.iso2 as text)) from article_countries ac where ac.article_id = a.id and (ac.role = 'primary' or ac.score >= 2.5)) as countries,
                 (select array_agg(cast(d.domain as text)) from article_domains d where d.article_id = a.id) as domains,
                 (select array_agg(ae.entity_id) from article_entities ae where ae.article_id = a.id) as ents,
                 left(t.text, 1200) as fulltext
          from articles a join sources s on s.id = a.source_id left join article_texts t on t.article_id = a.id
          where a.duplicate_of is null and a.classification_status <> 'pending'
            and (cast(:since as timestamptz) is null or a.published_at >= :since)
            and (cast(:until as timestamptz) is null or a.published_at <= :until)
            and (cast(:domains as text[]) is null or exists (select 1 from article_domains d where d.article_id = a.id and d.domain = any(:domains)))
            -- scope dimensions narrow the search (AND across dimensions, OR within one); keywords only rank, unless there is no scope
            and (cast(:countries as text[]) is null or exists (select 1 from article_countries ac where ac.article_id = a.id and ac.iso2 = any(:countries)
                                                              and (ac.role = 'primary' or ac.score >= 2.5)))
            and (cast(:ents as int[]) is null or exists (select 1 from article_entities ae where ae.article_id = a.id and ae.entity_id = any(:ents)))
            and (cast(:anchor as int[]) is null or exists (select 1 from article_entities ae where ae.article_id = a.id and ae.entity_id = any(:anchor)))
            and (cast(:regions as text[]) is null or a.region_codes ?| :regions or exists (select 1 from countries c where c.iso2 = a.primary_iso2 and c.region_code = any(:regions)))
            and (cast(:countries as text[]) is not null or cast(:ents as int[]) is not null or cast(:regions as text[]) is not null or cast(:tsq as text) is null
                 or a.search_tsv @@ to_tsquery('english', cast(:tsq as text)) or t.search_tsv @@ to_tsquery('english', cast(:tsq as text)))
        )
        select * from cand
        order by (text_rank * 4
                  + coalesce(relevance, 40) / 100.0
                  + case when ents && cast(:ents as int[]) then 1.5 else 0 end
                  + case when countries && cast(:countries as text[]) then 1.0 else 0 end
                  + greatest(0, 1 - extract(epoch from (now() - published_at)) / (86400 * 60.0)) * 0.6) desc
        limit 60"""


def _articles(s: Session, p: dict):
    return s.execute(text(_ARTICLES_SQL), p).mappings().all()


def retrieve(s: Session, sc: Scope, timeout_ms: int = 4000) -> Evidence:
    ev = Evidence()
    s.execute(text(f"set local statement_timeout = {int(timeout_ms)}"))
    since, until = _period(sc)
    tsq = _tsq(sc.keywords)
    p = {"since": since, "until": until, "countries": sc.countries or None, "domains": sc.domains or None, "ents": sc.entities or None, "tsq": tsq,
         "regions": sc.regions or None, "anchor": sc.anchor or None}
    ev.searched = {"keywords": sc.keywords, "countries": sc.countries, "regions": sc.regions, "domains": sc.domains, "entities": sc.entities,
                   "period": [sc.since, sc.until], "anchor": sc.anchor}

    # ---------------- articles ----------------
    t = time.perf_counter()
    has_scope = bool(sc.countries or sc.entities or sc.regions)
    rows = _articles(s, p)
    # too narrow? drop one explicit constraint at a time (period, then domain, then region; then combinations) and record it
    relaxed: list[str] = []
    if len(rows) < 3:
        for combo in (("since",), ("domains",), ("regions",), ("since", "domains"), ("since", "domains", "regions"), ("anchor",), ("since", "anchor")):
            p2 = dict(p)
            for d in combo:
                if d == "anchor":
                    p2["anchor"] = None
                elif d == "since":
                    p2["since"] = p2["until"] = None
                else:
                    p2[d] = None
            if p2 == p or not (p2["countries"] or p2["ents"] or p2["regions"] or p2["tsq"]):
                continue
            more = _articles(s, p2)
            if len(more) >= 3:
                rows, relaxed = more, list(combo)
                break
    ev.searched["relaxed"] = relaxed
    picked: list = []
    if sc.countries and "compare" in sc.intents and len(sc.countries) > 1:
        per = max(2, MAX_ARTICLES // len(sc.countries))
        for iso in sc.countries:
            picked += [r for r in rows if r["countries"] and iso in r["countries"] and r not in picked][:per]
    picked += [r for r in rows if r not in picked]
    if has_scope and tsq:
        topical = [r for r in picked if r["text_rank"] > 0]
        if len(topical) >= 3:
            picked = topical + [r for r in picked if r not in topical][:3]
    for r in picked[:MAX_ARTICLES]:
        ev.add({"type": "article", "article_id": r["id"], "title": r["title"], "url": r["url"], "source": r["source"], "source_kind": r["source_kind"],
                "published_at": r["published_at"].isoformat(), "summary": (r["summary"] or "")[:600], "summary_kind": r["summary_kind"],
                "fulltext_excerpt": (r["fulltext"] or "")[:900] or None, "countries": r["countries"] or [], "domains": r["domains"] or [],
                "official": r["source_kind"] == "official"})
    ev.timings["articles_ms"] = round((time.perf_counter() - t) * 1000)

    # ---------------- contracts (official awards + reported) ----------------
    t = time.perf_counter()
    want_contracts = "contracts" in sc.intents or bool(sc.entities)
    if want_contracts:
        crow = s.execute(text(_CONTRACTS_SQL), p | {"lim": MAX_CONTRACTS}).mappings().all()
        if not crow and since is not None:   # official award data lags; widen the period rather than report nothing
            crow = s.execute(text(_CONTRACTS_SQL), dict(p, since=None, until=None, lim=MAX_CONTRACTS)).mappings().all()
            if crow:
                ev.searched["contracts_period_relaxed"] = True
        for c in crow:
            ev.add({"type": "contract", "contract_id": c["id"], "kind": c["kind"], "status": c["status"], "contractor": c["contractor"], "contractor_id": c["contractor_id"],
                    "customer": c["customer"] or c["customer_iso2"], "customer_id": c["customer_id"], "customer_iso2": c["customer_iso2"], "item": c["item"], "item_id": c["item_id"],
                    "value_text": c["value_text"], "value_amount": c["value_amount"], "currency": c["currency"], "date": c["announced_at"].isoformat(), "text": c["sentence"],
                    "source": c["source"] or "USAspending.gov (official award record)", "official": bool(c["award_id"]) or c["source_kind"] == "official",
                    "url": c["award_url"] or c["article_url"], "article_id": c["article_id"], "award_id": c["award_id"], "award_ref": c["award_ref"]})
    ev.timings["contracts_ms"] = round((time.perf_counter() - t) * 1000)

    # ---------------- typed relationships ----------------
    t = time.perf_counter()
    if sc.entities or sc.countries:
        rrow = s.execute(text("""
            select r.id, r.predicate, r.status, r.confidence, r.verification, r.evidence_count, r.first_seen, r.last_seen,
                   coalesce(se.name, r.subj_iso2) as subj, coalesce(oe.name, r.obj_iso2) as obj, r.subj_entity_id, r.obj_entity_id, r.subj_iso2, r.obj_iso2,
                   (select e.sentence from relationship_evidence e where e.relationship_id = r.id order by e.observed_at desc nulls last limit 1) as sentence,
                   (select coalesce(a.raw_meta->>'link', a.canonical_url, aw.url) from relationship_evidence e left join articles a on a.id = e.article_id
                      left join procurement_awards aw on aw.id = e.award_id where e.relationship_id = r.id order by e.observed_at desc nulls last limit 1) as url
            from relationships r left join entities se on se.id = r.subj_entity_id left join entities oe on oe.id = r.obj_entity_id
            where r.confidence >= 0.6 and r.predicate not in ('headquartered_in')
              and (r.subj_entity_id = any(coalesce(cast(:ents as int[]), '{}')) or r.obj_entity_id = any(coalesce(cast(:ents as int[]), '{}'))
                   or r.subj_iso2 = any(coalesce(cast(:countries as text[]), '{}')) or r.obj_iso2 = any(coalesce(cast(:countries as text[]), '{}')))
            order by (r.status = 'confirmed') desc, r.evidence_count desc, r.last_seen desc nulls last
            limit :lim"""), p | {"lim": MAX_RELS}).mappings().all()
        for r in rrow:
            ev.add({"type": "relationship", "relationship_id": r["id"], "subject": r["subj"], "predicate": r["predicate"], "object": r["obj"],
                    "subject_id": r["subj_entity_id"], "object_id": r["obj_entity_id"], "subject_iso2": r["subj_iso2"], "object_iso2": r["obj_iso2"],
                    "status": r["status"], "confidence": round(r["confidence"], 2), "verification": r["verification"], "evidence_count": r["evidence_count"],
                    "first_seen": r["first_seen"].isoformat() if r["first_seen"] else None, "last_seen": r["last_seen"].isoformat() if r["last_seen"] else None,
                    "text": r["sentence"], "url": r["url"], "official": r["verification"] == "official"})
    ev.timings["relationships_ms"] = round((time.perf_counter() - t) * 1000)

    # ---------------- statistics (computed from stored records; cited like sources) ----------------
    t = time.perf_counter()
    win_a = since or (datetime.now(timezone.utc) - timedelta(days=30))
    win_b = until or datetime.now(timezone.utc)
    label = sc.period_label or "last 30 days"
    if sc.countries:
        rows = s.execute(text("""select iso2, sum(n) from country_day_stats where iso2 = any(:c) and day between cast(:a as date) and cast(:b as date) group by 1"""),
                         {"c": sc.countries, "a": win_a, "b": win_b}).all()
        counts = {iso: int(n) for iso, n in rows}
        for iso in sc.countries:
            ev.add({"type": "statistic", "metric": "classified articles", "subject": iso, "value": counts.get(iso, 0), "period": label,
                    "text": f"{counts.get(iso, 0)} classified articles attributed to {iso} in GDI's stored coverage ({label}).",
                    "method": "count of de-duplicated classified articles (primary country or headline mention), country_day_stats",
                    "url": f"/api/timeline?since={win_a.date()}&until={win_b.date()}"})
        if "trend" in sc.intents:
            wk = s.execute(text("""select iso2, date_trunc('week', day)::date w, sum(n) from country_day_stats
                                   where iso2 = any(:c) and day between cast(:a as date) and cast(:b as date) group by 1, 2 order by 2"""),
                           {"c": sc.countries, "a": win_a - timedelta(days=60) if not since else win_a, "b": win_b}).all()
            series: dict = {}
            for iso, w, n in wk:
                series.setdefault(iso, []).append((w.isoformat(), int(n)))
            for iso, ser in series.items():
                ev.add({"type": "statistic", "metric": "weekly articles", "subject": iso, "value": ser, "period": label,
                        "text": f"Weekly classified articles for {iso}: " + ", ".join(f"week of {w}: {n}" for w, n in ser) + ".",
                        "method": "weekly sums of country_day_stats", "url": None})
    if sc.entities and ("contracts" in sc.intents or "compare" in sc.intents):
        rows = s.execute(text("""select e.id, e.name, count(*), sum(c.value_amount) filter (where c.currency = 'USD' and c.status = 'confirmed')
                                 from contracts c join entities e on e.id = c.contractor_entity_id where c.contractor_entity_id = any(:e) and c.status = 'confirmed'
                                   and c.announced_at between :a and :b group by 1, 2"""),
                         {"e": sc.entities, "a": since or datetime(2000, 1, 1, tzinfo=timezone.utc), "b": win_b}).all()
        for eid, name, n, v in rows:
            ev.add({"type": "statistic", "metric": "confirmed contract awards", "subject": name, "value": int(n), "value_usd": float(v or 0),
                    "period": sc.period_label or "all stored records",
                    "text": f"{name}: {n} confirmed contract award records totalling ${v or 0:,.0f} in GDI's stored official records ({sc.period_label or 'all stored records'}).",
                    "method": "sum of confirmed contracts (official award records)", "url": None})
    ev.timings["stats_ms"] = round((time.perf_counter() - t) * 1000)
    ev.stats = {"articles": sum(1 for i in ev.items if i["type"] == "article"), "contracts": sum(1 for i in ev.items if i["type"] == "contract"),
                "relationships": sum(1 for i in ev.items if i["type"] == "relationship"), "statistics": sum(1 for i in ev.items if i["type"] == "statistic")}
    return ev
