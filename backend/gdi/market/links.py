"""Procurement lifecycle linking (requirement -> tender -> award -> contract -> amendment).

Verified links are made ONLY through an identifier the publisher itself supplied: the same `procedure_ref` within one source (TED procedure-identifier,
OCDS ocid, PNCP compra number, SECOP process, AusTender contract number without the -A<n> amendment suffix). The database enforces it:
a verified link must carry an identifier value, and `possible_link` rows are unverified by constraint. Possible links (same buyer, similar title, close in
time, no identifier in common) are suggestions only: they never change an event's status, evidence or any count, and they are not shown as lifecycle."""
import difflib
import re
from datetime import timedelta

from sqlalchemy import text
from sqlalchemy.orm import Session

STAGE_ORDER = {"budget": 0, "requirement": 1, "tender": 2, "award": 3, "contract": 4, "delivery": 5}


def link_by_identifier(s: Session) -> dict:
    """Create verified links between events of one source that share a procedure_ref. Idempotent."""
    rows = s.execute(text("""select e.id, e.source_id, e.procedure_ref, e.stage, e.external_id, e.announced_at from procurement_events e
                             where e.procedure_ref is not null and e.relevance_state = 'active' order by e.source_id, e.procedure_ref, e.announced_at, e.id""")).all()
    groups: dict[tuple, list] = {}
    for r in rows:
        groups.setdefault((r.source_id, r.procedure_ref), []).append(r)
    made = 0
    for (_, ref), evs in groups.items():
        if len(evs) < 2:
            continue
        evs.sort(key=lambda r: (STAGE_ORDER.get(r.stage, 9), r.announced_at, r.id))
        for a, b in zip(evs, evs[1:]):  # a chain in lifecycle order, not an all-pairs mesh
            amend = bool(re.search(r"-A\d+$", b.external_id or "")) and not re.search(r"-A\d+$", a.external_id or "")
            res = s.execute(text("""insert into procurement_links (from_event_id, to_event_id, link_type, identifier_type, identifier_value, verified)
                                    values (:a, :b, :t, :it, :iv, true) on conflict (from_event_id, to_event_id, link_type) do nothing"""),
                            {"a": a.id, "b": b.id, "t": "amends" if amend else "same_procedure", "it": "amendment_suffix" if amend else "procedure_ref", "iv": ref})
            made += res.rowcount
    return {"groups": sum(1 for v in groups.values() if len(v) > 1), "links_created": made}


def suggest_possible(s: Session, limit: int = 200, min_similarity: float = 0.72) -> dict:
    """Unverified suggestions: tender/requirement vs contract/award, same buyer and country, within 400 days, no shared identifier, similar title."""
    tenders = s.execute(text("""select e.id, e.buyer_name, e.buyer_iso2, e.title_original, e.announced_at, e.procedure_ref from procurement_events e
                                where e.stage in ('requirement','tender') and e.relevance_state = 'active' and e.buyer_name is not null
                                  and not exists (select 1 from procurement_links l where l.from_event_id = e.id or l.to_event_id = e.id) order by e.id desc limit 1500""")).all()
    made = 0
    for t in tenders:
        if made >= limit:
            break
        cands = s.execute(text("""select e.id, e.title_original, e.procedure_ref, e.announced_at from procurement_events e
                                  where e.stage in ('award','contract') and e.relevance_state = 'active' and e.buyer_name = :b and e.buyer_iso2 is not distinct from :c
                                    and e.announced_at between :a and :z and e.id <> :i"""),
                          {"b": t.buyer_name, "c": t.buyer_iso2, "a": t.announced_at, "z": t.announced_at + timedelta(days=400), "i": t.id}).all()
        for c in cands:
            if t.procedure_ref and c.procedure_ref and t.procedure_ref == c.procedure_ref:
                continue  # identical identifier: handled as a verified link
            sim = difflib.SequenceMatcher(None, (t.title_original or "").casefold(), (c.title_original or "").casefold()).ratio()
            if sim >= min_similarity:
                res = s.execute(text("""insert into procurement_links (from_event_id, to_event_id, link_type, verified, similarity)
                                        values (:a, :b, 'possible_link', false, :s) on conflict (from_event_id, to_event_id, link_type) do nothing"""),
                                {"a": t.id, "b": c.id, "s": round(sim, 3)})
                made += res.rowcount
    return {"possible_links_created": made}


def links_for(s: Session, event_id: int) -> dict:
    rows = s.execute(text("""select l.id, l.from_event_id, l.to_event_id, l.link_type, l.identifier_type, l.identifier_value, l.verified, l.similarity,
                                    o.stage, o.status, o.title_original, o.announced_at, o.id as other_id
                             from procurement_links l join procurement_events o on o.id = case when l.from_event_id = :i then l.to_event_id else l.from_event_id end
                             where (l.from_event_id = :i or l.to_event_id = :i) and o.relevance_state = 'active' order by o.announced_at"""), {"i": event_id}).mappings().all()
    def one(r):
        return {"event_id": r["other_id"], "stage": r["stage"], "status": r["status"], "title": r["title_original"], "announced_at": r["announced_at"].isoformat(),
                "link_type": r["link_type"], "identifier": ({"type": r["identifier_type"], "value": r["identifier_value"]} if r["verified"] else None),
                "similarity": r["similarity"]}
    return {"lifecycle": [one(r) for r in rows if r["verified"]],
            "possible_links": [{**one(r), "note": "unverified suggestion: no shared identifier"} for r in rows if not r["verified"]]}


def backfill_from_external_ids(s: Session) -> dict:
    """SQL backfill from identifiers already stored (no network): UK FTS ocid, AusTender contract number minus the amendment suffix, PNCP tender control number."""
    out = {}
    out["uk_fts"] = s.execute(text("""update procurement_events e set procedure_ref = e.external_id from sources x where x.id = e.source_id and x.key = 'uk_fts'
                                      and e.procedure_ref is null and e.external_id like 'ocds-%'""")).rowcount
    out["austender"] = s.execute(text("""update procurement_events e set procedure_ref = regexp_replace(e.external_id, '-A[0-9]+$', '') from sources x
                                         where x.id = e.source_id and x.key = 'austender' and e.procedure_ref is null and e.external_id is not null""")).rowcount
    out["pncp_tenders"] = s.execute(text("""update procurement_events e set procedure_ref = e.external_id from sources x where x.id = e.source_id and x.key = 'pncp_br'
                                            and e.stage = 'tender' and e.procedure_ref is null""")).rowcount
    return out


def backfill_ted(s: Session, batch: int = 40, max_batches: int = 20) -> dict:
    """Fetch TED's own procedure-identifier for stored TED notices (read-only API, same terms as the feed). Bounded."""
    import httpx
    from .feeds import ted
    todo = [r[0] for r in s.execute(text("""select e.external_id from procurement_events e join sources x on x.id = e.source_id
                                            where x.key = 'ted' and e.procedure_ref is null and e.external_id is not null order by e.id"""))]
    done = 0
    for i in range(0, min(len(todo), batch * max_batches), batch):
        chunk = todo[i:i + batch]
        r = httpx.post(ted.API, json={"query": "publication-number IN (" + " ".join(chunk) + ")", "fields": ["publication-number", "procedure-identifier"], "limit": batch, "page": 1},
                       timeout=40, headers={"User-Agent": "GDI/1.0 (open-data client)"})
        if r.status_code != 200:
            break
        for n in r.json().get("notices", []):
            pid = n.get("procedure-identifier")
            pid = pid[0] if isinstance(pid, list) and pid else pid
            if pid and n.get("publication-number"):
                done += s.execute(text("update procurement_events set procedure_ref = :p where external_id = :n and procedure_ref is null"),
                                  {"p": str(pid)[:160], "n": n["publication-number"]}).rowcount
    return {"ted_candidates": len(todo), "ted_backfilled": done}
