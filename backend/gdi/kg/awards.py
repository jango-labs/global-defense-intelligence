"""Knowledge-graph processing of official award records (USAspending.gov). Each award becomes a *confirmed* contract with official
provenance: contractor -> contracted_by -> customer (awarding sub-agency), plus works_on for programmes/platforms named in the
award description. Recipient names are resolved through the alias table; unknown recipients become 'official' entities."""
import re
from datetime import timezone

from sqlalchemy import delete, select, text, update
from sqlalchemy.dialects.postgresql import insert

from ..db import session
from ..models import Contract, Entity, ProcurementAward, RelationshipEvidence, Source
from .extract import normalize
from .store import _add_alias, _upsert_entity, _upsert_rel, build_index, ensure_reference, recompute_relationships, refresh_entity_stats

AWARDS_VERSION = "aw-1.0"
SUBAGENCY = {"Department of the Army": "U.S. Army", "Department of the Navy": "U.S. Navy", "Department of the Air Force": "U.S. Air Force",
             "Defense Logistics Agency": "Defense Logistics Agency", "Defense Information Systems Agency": "DISA", "Missile Defense Agency": "Missile Defense Agency",
             "U.S. Special Operations Command": "U.S. Special Operations Command", "USTRANSCOM": "U.S. Transportation Command",
             "Washington Headquarters Services": "Washington Headquarters Services", "Defense Health Agency": "Defense Health Agency",
             "Defense Advanced Research Projects Agency": "DARPA", "Space Development Agency": "Space Development Agency"}
KEEP_UPPER = {"LLC", "INC", "USA", "US", "II", "III", "IV", "JV", "AI", "LP", "LLP", "PC", "CO", "BAE", "L3", "GE", "IBM", "SAIC", "CACI", "HII", "KBR", "DRS", "AECOM"}


def display_name(official: str) -> str:
    """'TOTE SERVICES, LLC' -> 'Tote Services'; legal suffix dropped, acronyms kept."""
    base = official.strip()
    for _ in range(3):
        base = re.sub(r",?\s+(LLC|L\.L\.C\.|INC\.?|INCORPORATED|CORP\.?|CORPORATION|CO\.?|COMPANY|LTD\.?|LIMITED|L\.?P\.?|LLP|PLC|S\.A\.?|S\.M\.E\.?|AS|AB|GMBH|AG|N\.V\.)\.?$", "", base, flags=re.I).strip(" ,")
    return " ".join(w if w.upper() in KEEP_UPPER or any(c.isdigit() for c in w) else w.capitalize() for w in base.split())


def process_awards(reprocess: bool = False) -> dict:
    stats = {"awards": 0, "new_entities": 0, "resolved": 0, "items": 0}
    with session() as s:
        ensure_reference(s)
    with session() as s:
        index, _, ents = build_index(s)
        src_official = s.scalar(select(Source.id).where(Source.key == "usaspending"))
        q = select(ProcurementAward)
        if not reprocess:
            q = q.where(ProcurementAward.kg_version.is_distinct_from(AWARDS_VERSION))
        touched: set[int] = set()
        cust_cache: dict[str, int] = {}
        for aw in s.scalars(q):
            # recipient
            hit = index.resolve(aw.recipient_name) or index.resolve(display_name(aw.recipient_name))
            if hit:
                rid = int(hit.entity_key[3:]); stats["resolved"] += 1
            else:
                owner = s.scalar(text("select entity_id from entity_aliases where norm = :n"), {"n": normalize(aw.recipient_name)})
                if owner:
                    rid = owner
                else:
                    rid = _upsert_entity(s, "contractor", display_name(aw.recipient_name), "official", 0.95, None, None)
                    _add_alias(s, rid, aw.recipient_name, "official")
                    _add_alias(s, rid, display_name(aw.recipient_name), "official")
                    stats["new_entities"] += 1
            # customer (awarding sub-agency)
            sub = aw.awarding_subagency or aw.awarding_agency or "Department of Defense"
            if sub not in cust_cache:
                name = SUBAGENCY.get(sub, sub)
                h = index.resolve(name)
                cust_cache[sub] = int(h.entity_key[3:]) if h else _upsert_entity(s, "agency", name, "official", 0.95, None, None)
                if not h:
                    _add_alias(s, cust_cache[sub], name, "official")
            cid = cust_cache[sub]
            # programme / platform named in the description
            item = None
            if aw.description:
                for m in index.find(aw.description):
                    if m.kind in ("program", "platform"):
                        item = int(m.key[3:]); break
            aw.recipient_entity_id, aw.customer_entity_id = rid, cid
            s.execute(delete(RelationshipEvidence).where(RelationshipEvidence.award_id == aw.id))
            s.execute(delete(Contract).where(Contract.award_id == aw.id))
            sentence = (aw.description or f"{aw.recipient_name} contract award")[:300]
            value_text = f"${aw.amount:,.0f}" if aw.amount else None
            s.execute(insert(Contract).values(award_id=aw.id, article_id=None, contractor_entity_id=rid, customer_entity_id=cid, customer_iso2="US",
                                              item_entity_id=item, kind="award", status="confirmed", value_text=value_text, value_amount=aw.amount,
                                              currency="USD", sentence=sentence, confidence=0.95, announced_at=aw.action_date))
            for pred, obj in (("contracted_by", ("entity", cid)),) + ((("works_on", ("entity", item)),) if item else ()):
                rel = _upsert_rel(s, ("entity", rid), pred, obj, "confirmed", 0.95)
                touched.add(rel)
                s.add(RelationshipEvidence(relationship_id=rel, award_id=aw.id, article_id=None, source_id=src_official, sentence=sentence,
                                           method="usaspending", status="confirmed", confidence=0.95, observed_at=aw.action_date))
            stats["items"] += bool(item)
            aw.kg_version = AWARDS_VERSION
            stats["awards"] += 1
        s.flush()
        recompute_relationships(s, touched)
        stats["units_linked"] = link_units(s)
        refresh_entity_stats(s)
    return stats


def link_units(s) -> int:
    """Official recipient names that extend a reference company's name ('General Dynamics Mission Systems') are linked to it with
    part_of, status 'inferred' (name match) - never merged, never presented as confirmed."""
    from ..models import Entity
    refs = {normalize(e.name): e for e in s.scalars(select(Entity).where(Entity.kind == "contractor", Entity.origin == "reference", Entity.status == "active"))}
    n = 0
    for e in s.scalars(select(Entity).where(Entity.origin == "official", Entity.kind == "contractor", Entity.status == "active")):
        toks = normalize(e.name).split()
        parent = next((refs[" ".join(toks[:k])] for k in range(len(toks) - 1, 0, -1) if " ".join(toks[:k]) in refs), None)
        if not parent:
            continue
        e.parent_id = parent.id
        rel = _upsert_rel(s, ("entity", e.id), "part_of", ("entity", parent.id), "inferred", 0.8)
        if not s.scalar(select(RelationshipEvidence.id).where(RelationshipEvidence.relationship_id == rel, RelationshipEvidence.method == "name-prefix").limit(1)):
            s.add(RelationshipEvidence(relationship_id=rel, method="name-prefix", status="inferred", confidence=0.8,
                                       sentence=f"Official recipient name '{e.name}' begins with '{parent.name}' (likely business unit; not verified)."))
        s.execute(update(__import__("gdi.models", fromlist=["Relationship"]).Relationship).where(
            __import__("gdi.models", fromlist=["Relationship"]).Relationship.id == rel).values(status="inferred", confidence=0.8, verification="name-match"))
        n += 1
    return n
