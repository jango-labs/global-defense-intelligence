"""Source coverage and freshness (Phase 5C-1). Derived entirely from existing tables (sources, source_feeds, procurement_events,
budget_figures); no new background work. States are per source; a country's coverage is the set of sources that speak for it
(official home country) or buy for it (procurement buyer country). 'No adopted source' is a coverage gap, never evidence of no activity."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from ..db import session as _session
from ..ingest.runner import feed_health

router = APIRouter()
FRESH_DAYS = 14   # a source whose newest item is at most this old is "fresh"; older but still answering is "quiet"


def _db():
    with _session() as s:
        yield s


def source_yield(s: Session) -> dict[str, dict]:
    """Per source over the last 30 days: items/day, yield (items the classifier kept as defence-relevant / items stored), median lag between
    publication and our fetch (only items with a real publication date), plus the latest probe's robots state. Pure SQL over existing tables."""
    rows = s.execute(text("""select x.key, count(a.id) n, count(a.id) filter (where a.classification_status = 'classified') kept,
                                    percentile_cont(0.5) within group (order by extract(epoch from a.fetched_at - a.published_at) / 3600)
                                        filter (where not a.published_estimated and a.fetched_at >= a.published_at) lag_h
                             from sources x left join articles a on a.source_id = x.id and a.published_at >= now() - interval '30 days' and a.duplicate_of is null
                             group by x.key""")).all()
    probes = {r.source_key: r for r in s.execute(text("select distinct on (source_key) source_key, robots_state, decision, at from source_probes order by source_key, at desc, id desc")).all()}
    out = {}
    for r in rows:
        pr = probes.get(r.key)
        out[r.key] = {"items_30d": r.n, "items_per_day": round(r.n / 30, 2), "yield": round(r.kept / r.n, 2) if r.n else None,
                      "median_lag_h": round(r.lag_h, 1) if r.lag_h is not None else None,
                      "robots_state": pr.robots_state if pr else None, "probe_decision": pr.decision if pr else None}
    return out


def source_states(s: Session) -> list[dict]:
    """One row per enabled source: key, name, kind, access, home_iso2, countries (buyer countries for procurement APIs), state, newest_at."""
    now = datetime.now(timezone.utc)
    from ..ingest.lang_gate import inactive_languages
    gated = inactive_languages(s)
    feeds = s.execute(text("""select x.id, x.key, x.name, x.kind, x.access, x.home_iso2, x.channel_spec->>'pub_country' pub, x.language, x.licence, x.enabled,
                                     max(f.newest_item_at) newest, max(f.last_success_at) last_ok, coalesce(max(f.consecutive_failures), 0) fails, count(f.id) nfeeds
                              from sources x left join source_feeds f on f.source_id = x.id and f.enabled
                              where (x.enabled or x.access <> 'rss') group by x.id""")).mappings().all()
    ev = {r.source_id: r for r in s.execute(text("select source_id, max(announced_at) latest, array_agg(distinct buyer_iso2) filter (where buyer_iso2 is not null) cs from procurement_events where relevance_state = 'active' group by 1")).all()}
    bud = s.execute(text("select source_id, max(retrieved_at) latest from budget_figures group by 1")).all()
    bud = {r.source_id: r.latest for r in bud}
    out = []
    for r in feeds:
        countries = [r.home_iso2] if r.home_iso2 and r.kind != "company" else []   # a company newsroom does not speak for its home country's state
        newest = r.newest
        if r.access == "link-only":
            state = "link-only"
        elif (not r.enabled or r.language in gated) and r.access in ("rss", "sitemap", "html-list"):
            state = "inactive"      # registered but switched off (for example a wave-2 language awaiting evaluation)
        elif r.access in ("rss", "sitemap", "html-list"):
            h = feed_health(r.fails, bool(r.nfeeds), r.last_ok)
            state = "failing" if h == "failing" else "unknown" if h == "unknown" else ("degraded" if h == "degraded" else None)
            if state is None:
                state = "fresh" if newest and now - newest <= timedelta(days=FRESH_DAYS) else "quiet"
        else:  # api: procurement events or statistics
            e = ev.get(r.id)
            if e and e.cs:
                countries = list(e.cs)
            if r.id in bud:
                countries = []   # statistics (budget figures) are shown separately; they are not a news/procurement source for a country
            newest = (e.latest if e else None) or bud.get(r.id)
            window = timedelta(days=45) if r.id in bud else timedelta(days=FRESH_DAYS)
            state = "unknown" if newest is None else "fresh" if now - newest <= window else "quiet"
        press = [r.pub] if r.pub and r.kind == "journalism" else []
        out.append({"key": r.key, "press_countries": press, "name": r.name, "kind": r.kind, "access": r.access, "language": r.language, "home_iso2": r.home_iso2, "countries": countries,
                    "state": state, "newest_at": newest.isoformat() if newest else None, "licence": r.licence})
    return out


@router.get("/api/coverage", tags=["coverage"], summary="Source coverage and freshness by state, region and country")
def coverage(s: Session = Depends(_db)):
    from .main import cache

    def build():
        rows = source_states(s)
        regions = {r.iso2: (r.region_code, r.name) for r in s.execute(text("select iso2, region_code, name from countries")).all()}
        by_state: dict[str, int] = {}
        for r in rows:
            by_state[r["state"]] = by_state.get(r["state"], 0) + 1
        per_country: dict[str, dict] = {}
        press: dict[str, int] = {}
        press_only: set[str] = set()
        for r in rows:
            if r["access"] == "link-only" or r["state"] == "inactive":
                continue
            for c in r["countries"]:
                d = per_country.setdefault(c, {"iso2": c, "sources": 0, "fresh": 0, "official": 0, "newest_at": None})
                d["sources"] += 1
                d["fresh"] += r["state"] == "fresh"
                d["official"] += r["kind"] == "official"
                if r["newest_at"] and (d["newest_at"] is None or r["newest_at"] > d["newest_at"]):
                    d["newest_at"] = r["newest_at"]
        for r in rows:       # regional press is reported per country but does not count as an official source for it
            if r["state"] == "inactive":
                continue
            for c in r["press_countries"]:
                d = per_country.get(c)
                if d is None:
                    press_only.add(c)
                press[c] = press.get(c, 0) + 1
        by_region: dict[str, dict] = {}
        for c, d in per_country.items():
            reg = regions.get(c, ("unknown", c))[0]
            g = by_region.setdefault(reg, {"region": reg, "countries": 0, "sources": 0})
            g["countries"] += 1
            g["sources"] += d["sources"]
        automated = [r for r in rows if r["access"] != "link-only" and r["state"] != "inactive"]
        total_countries = s.scalar(text("select count(*) from countries"))
        return {"sources": len(rows), "automated_sources": len(automated), "by_state": by_state,
                "countries_with_adopted_source": len(per_country), "countries_total": total_countries,
                "countries_with_fresh_source": sum(1 for d in per_country.values() if d["fresh"]),
                "us_share_of_automated_sources": round(sum(1 for r in automated if r["home_iso2"] == "US" or r["countries"] == ["US"]) / max(1, len(automated)), 3),
                "by_region": sorted(by_region.values(), key=lambda g: -g["sources"]), "countries": sorted(per_country.values(), key=lambda d: -d["sources"]), "press_by_country": dict(sorted(press.items())),
                "states": {r["key"]: r["state"] for r in rows}, "yield": source_yield(s), **balance(s, rows)}
    return cache.get("coverage", 300, build)


def country_sources(s: Session, iso2: str) -> list[dict]:
    """Sources that speak for or buy for one country, with freshness (used by the country panel)."""
    keep = ("key", "name", "kind", "access", "language", "state", "newest_at")
    mine = [r for r in source_states(s) if iso2 in r["countries"] or iso2 in r["press_countries"]]
    mine.sort(key=lambda r: r["access"] == "link-only")
    return [{k: r[k] for k in keep} for r in mine]


def balance(s: Session, rows: list[dict]) -> dict:
    """Balance report inputs: languages covered, share of sources by class and by home region, and the U.S. share of recent items."""
    langs: dict[str, int] = {}
    classes: dict[str, int] = {}
    for r in rows:
        if r["access"] == "link-only" or r["state"] == "inactive":
            continue
        langs[r["language"]] = langs.get(r["language"], 0) + 1
    for r in s.execute(text("select coalesce(source_class, 'unknown') c, count(*) n from sources where access <> 'link-only' and enabled group by 1")).all():
        classes[r.c] = r.n
    tot = s.scalar(text("select count(*) from articles where published_at >= now() - interval '30 days' and duplicate_of is null")) or 0
    us = s.scalar(text("""select count(*) from articles a join sources x on x.id = a.source_id where a.published_at >= now() - interval '30 days' and a.duplicate_of is null
                          and (x.us_centric or x.home_iso2 = 'US')""")) or 0
    return {"languages": dict(sorted(langs.items(), key=lambda kv: -kv[1])), "sources_by_class": classes,
            "us_share_of_items_30d": round(us / tot, 3) if tot else None}


@router.get("/api/coverage/probes", tags=["coverage"], summary="Latest discovery probe per candidate site: adopted, rejected (with reason) or queued for retry")
def probes(s: Session = Depends(_db)):
    from ..ingest.probe import latest_probes
    rows = latest_probes(s)
    out = [{"key": k, "at": v["at"].isoformat(), "channel": v["channel"], "robots_state": v["robots_state"], "http_status": v["http_status"],
            "items_found": v["items_found"], "decision": v["decision"], "reason": v["reason"],
            "retry_after": v["retry_after"].isoformat() if v["retry_after"] else None} for k, v in sorted(rows.items())]
    by: dict[str, int] = {}
    for o in out:
        by[o["decision"]] = by.get(o["decision"], 0) + 1
    return {"probed": len(out), "by_decision": by, "probes": out}


@router.get("/api/coverage/pipeline", tags=["coverage"], summary="Evidence pipeline status: translation, relevance, lifecycle links and the evaluation caveats")
def pipeline(s: Session = Depends(_db)):
    from pathlib import Path
    import json
    tr = s.execute(text("""select a.language, count(*) n, count(t.doc_id) translated from articles a left join document_translations t on t.doc_id = a.id and t.target_lang = 'en'
                           where a.duplicate_of is null and a.language <> 'en' group by 1 order by 2 desc""")).all()
    rel = dict(s.execute(text("select relevance_state, count(*) from procurement_events group by 1")).all())
    lk = dict(s.execute(text("select case when verified then 'verified' else 'possible' end, count(*) from procurement_links group by 1")).all())
    ev = None
    for p in (Path(__file__).resolve().parents[3] / "docs" / "eval" / "relevance_results.json",):
        if p.exists():
            ev = json.loads(p.read_text())
    return {"translation": [{"language": r.language, "items": r.n, "translated": r.translated} for r in tr],
            "translation_label": "machine translation (local model); originals are always kept",
            "procurement_relevance": {"active": rel.get("active", 0), "excluded": rel.get("excluded", 0), "note": "excluded events are retained with history, never deleted"},
            "lifecycle_links": {"verified_by_identifier": lk.get("verified", 0), "possible_unverified": lk.get("possible", 0)},
            "relevance_evaluation": ev}
