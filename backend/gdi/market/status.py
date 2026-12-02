"""Evidence ladder for procurement events.

confirmed   official record (government / intergovernmental / regulator / statistics body) states it
announced   official or company statement of intent
reported    media report
anticipated tender, budget line or plan not yet an award
signal      analytical inference (never counted as procurement)

Status changes only by attaching evidence, and every change is written to procurement_status_history."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ProcurementEvent, ProcurementEvidence, ProcurementStatusHistory

LADDER = ("signal", "anticipated", "reported", "announced", "confirmed")  # ascending strength of evidence
RANK = {s: i for i, s in enumerate(LADDER)}
OFFICIAL_CLASSES = ("government", "intergovernmental", "regulator", "statistics")
SOURCE_CLASSES = OFFICIAL_CLASSES + ("company", "media", "analysis")


class StatusError(ValueError):
    pass


def is_official(source_class: str) -> bool:
    return source_class in OFFICIAL_CLASSES


def source_class_for(kind: str | None, company: bool = False) -> str:
    """Map a source's editorial kind to an evidence class. Official sources are government by default; company press
    releases are 'company' (never official on their own)."""
    if company:
        return "company"
    return {"official": "government", "journalism": "media", "analysis": "analysis"}.get(kind or "", "media")


def source_class_of(src) -> str:
    """Evidence class of a registered source. The registry's explicit class wins; company newsrooms are 'company' (capped at announced) and
    state-controlled media are 'media' (capped at reported) however they describe themselves. Unknown or missing -> from the editorial kind."""
    cls = getattr(src, "source_class", None) if src is not None else None
    if getattr(src, "state_media", False):
        return "media"
    if cls in SOURCE_CLASSES:
        return cls
    return source_class_for(getattr(src, "kind", None), company=getattr(src, "kind", None) == "company")


def max_allowed(classes: list[str], *, tender_or_budget: bool = False) -> str:
    """Highest status the evidence supports. Official evidence -> confirmed (or anticipated for tenders/budgets, which are plans);
    company statements -> announced; media -> reported; analysis only -> signal."""
    if any(is_official(c) for c in classes):
        return "anticipated" if tender_or_budget else "confirmed"
    if "company" in classes:
        return "announced"
    if "media" in classes:
        return "reported"
    return "signal"


def add_evidence(s: Session, event: ProcurementEvent, **kw) -> ProcurementEvidence:
    cls = kw["source_class"]
    if cls not in SOURCE_CLASSES:
        raise StatusError(f"unknown source class {cls}")
    ev = ProcurementEvidence(event_id=event.id, is_official=is_official(cls), **kw)
    s.add(ev)
    s.flush()
    return ev


def set_status(s: Session, event: ProcurementEvent, new: str, reason: str, evidence: ProcurementEvidence | None = None) -> bool:
    """Change an event's status. 'confirmed' requires official evidence on the event (also enforced by a database trigger).
    Downgrades are allowed (corrections) but need a reason; returns True when the status changed."""
    if new not in RANK:
        raise StatusError(f"unknown status {new}")
    if new == event.status:
        return False
    if new == "confirmed":
        has = s.scalar(select(ProcurementEvidence.id).where(ProcurementEvidence.event_id == event.id, ProcurementEvidence.is_official).limit(1))
        if has is None and not (evidence and evidence.is_official):
            raise StatusError("confirmed requires official evidence")
    s.add(ProcurementStatusHistory(event_id=event.id, old_status=event.status, new_status=new, reason=reason[:300],
                                   evidence_id=evidence.id if evidence else None))
    event.status = new
    s.flush()
    return True
