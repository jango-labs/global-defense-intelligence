"""Procurement events: one row per procurement-lifecycle fact, with evidence rows deciding its status.

Backfill/sync maps the Phase 3 `contracts` table (USAspending awards + article-extracted mentions) into events. Existing Ask GDI
code keeps reading `contracts`; events are the Phase 5 model. Status is derived from evidence classes, never from model output."""
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..models import Article, Contract, ProcurementAward, ProcurementEvent, Source
from . import status as st
from .currency import find_amounts
from .lang import detect

_STAGE = {"award": "contract", "procurement": "tender"}


def _event_from_contract(s: Session, c: Contract) -> ProcurementEvent | None:
    key = f"legacy:contract:{c.id}"
    if s.scalar(text("select 1 from procurement_events where dedupe_key = :k"), {"k": key}):
        return None
    award = s.get(ProcurementAward, c.award_id) if c.award_id else None
    art = s.get(Article, c.article_id) if c.article_id else None
    src = s.get(Source, award.source_id) if award else (s.get(Source, art.source_id) if art else None)
    cls = st.source_class_of(src)
    stage = _STAGE.get(c.kind, "other")
    title = (award.description if award and award.description else None) or (art.title if art else None) or c.sentence[:200]
    lang = (art.language if art else "en") or "en"
    ambiguous = False
    cur = c.currency
    if award is None and c.value_text:
        # Phase 3 extraction read a bare '$' as USD. Re-read the stated value under the Phase 5 rules: an ambiguous symbol resolves only
        # from the buyer country; otherwise the currency stays unspecified (and the amount is never converted).
        found = find_amounts(c.value_text, c.customer_iso2, lang)
        if found:
            cur, ambiguous = found[0].currency, found[0].ambiguous
        elif not cur:
            ambiguous = True
    allowed = st.max_allowed([cls], tender_or_budget=(stage == "tender"))
    wanted = c.status if c.status in st.RANK else "reported"
    # never above what the evidence supports; official evidence + stored 'confirmed' stays confirmed
    final = wanted if st.RANK[wanted] <= st.RANK[allowed] else allowed
    ev = ProcurementEvent(
        kind="procurement", stage=stage, status=final, buyer_iso2=c.customer_iso2, buyer_entity_id=c.customer_entity_id,
        supplier_entity_id=c.contractor_entity_id, item_entity_id=c.item_entity_id, title_original=title, language=lang,
        description=c.sentence if award is None else None, amount_original=c.value_amount, currency=cur,
        currency_ambiguous=ambiguous, amount_text=c.value_text, announced_at=c.announced_at, event_date=c.announced_at,
        source_id=src.id if src else None, url=(award.url if award else (art.canonical_url if art else None)),
        licence="public domain (US gov)" if award else None, confidence=c.confidence, legacy_contract_id=c.id, dedupe_key=key)
    s.add(ev)
    s.flush()
    evi = st.add_evidence(s, ev, source_id=src.id if src else None, article_id=art.id if art else None, award_id=award.id if award else None,
                          sentence=c.sentence[:600], source_class=cls, language=lang)
    s.add(st.ProcurementStatusHistory(event_id=ev.id, old_status=None, new_status=final, evidence_id=evi.id,
                                      reason=f"imported from contracts #{c.id} ({cls} evidence)"))
    return ev


def sync_events(s: Session, limit: int = 5000) -> dict:
    """Idempotent, incremental: create an event for every contract that has none yet."""
    ids = s.execute(text("""select c.id from contracts c where not exists
                            (select 1 from procurement_events e where e.legacy_contract_id = c.id) order by c.id limit :n"""), {"n": limit}).scalars().all()
    made = 0
    for cid in ids:
        c = s.get(Contract, cid)
        if c and _event_from_contract(s, c):
            made += 1
    s.flush()
    return {"created": made, "pending": max(0, len(ids) - made)}


def audit(s: Session) -> dict:
    """Invariant report: confirmed events lacking official evidence, statuses disagreeing with their evidence."""
    bad_confirmed = s.scalar(text("""select count(*) from procurement_events e where e.status='confirmed'
                                      and not exists (select 1 from procurement_evidence v where v.event_id=e.id and v.is_official)"""))
    no_evidence = s.scalar(text("select count(*) from procurement_events e where not exists (select 1 from procurement_evidence v where v.event_id=e.id)"))
    no_history = s.scalar(text("select count(*) from procurement_events e where not exists (select 1 from procurement_status_history h where h.event_id=e.id)"))
    signal_as_proc = s.scalar(text("select count(*) from procurement_events where status='signal' and stage in ('contract','award')"))
    return {"confirmed_without_official": bad_confirmed, "events_without_evidence": no_evidence, "events_without_history": no_history,
            "signal_marked_award": signal_as_proc}


MUTABLE = ("title_en", "description", "amount_original", "currency", "currency_ambiguous", "amount_text", "deadline_at", "supplier_name",
           "supplier_entity_id", "supplier_iso2", "buyer_entity_id", "technology_tags", "classification_codes", "url", "procedure_ref")


def upsert_event(s: Session, *, dedupe_key: str, stage: str, status: str, evidence: dict, **fields) -> tuple[ProcurementEvent, str]:
    """Insert or refresh an event from an external feed. The requested status is capped at what the evidence class supports (a tender
    or plan from an official source is 'anticipated', not 'confirmed'); an existing event is only ever moved up by attaching evidence,
    never down by a re-fetch. Returns (event, 'created' | 'updated' | 'unchanged')."""
    cls = evidence["source_class"]
    allowed = st.max_allowed([cls], tender_or_budget=stage in ("tender", "requirement", "budget"))
    final = status if st.RANK.get(status, 0) <= st.RANK[allowed] else allowed
    ev = s.scalar(select(ProcurementEvent).where(ProcurementEvent.dedupe_key == dedupe_key))
    if ev is None:
        ev = ProcurementEvent(stage=stage, status=final, dedupe_key=dedupe_key, **fields)
        s.add(ev)
        s.flush()
        e = st.add_evidence(s, ev, **evidence)
        s.add(st.ProcurementStatusHistory(event_id=ev.id, old_status=None, new_status=final, evidence_id=e.id, reason=f"{cls} record from feed"))
        s.flush()
        return ev, "created"
    changed = False
    for k in MUTABLE:
        if k in fields and fields[k] is not None and getattr(ev, k) != fields[k]:
            setattr(ev, k, fields[k])
            changed = True
    if st.RANK[final] > st.RANK[ev.status]:
        e = st.add_evidence(s, ev, **evidence)
        st.set_status(s, ev, final, f"{cls} record attached", e)
        changed = True
    s.flush()
    return ev, ("updated" if changed else "unchanged")
