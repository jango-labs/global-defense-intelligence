"""5C-2f: lifecycle links are identifier-only; fuzzy matches are unverified possible links that change nothing."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from gdi.db import session
from gdi.market import events, links
from gdi.models import ProcurementEvent, Source


def _ev(s, key, stage, ref, buyer="Ministerie van Defensie", title="Pantserwielvoertuigen", days=0, status="anticipated", ext=None):
    sid = s.scalar(select(Source.id).where(Source.key == "ted"))
    cls = "government"
    ev, _ = events.upsert_event(s, dedupe_key=key, stage=stage, status=status, evidence={"source_class": cls, "sentence": title}, title_original=title,
                                announced_at=datetime.now(timezone.utc) + timedelta(days=days), kind="procurement", source_id=sid, buyer_name=buyer, buyer_iso2="NL",
                                defence_basis="buyer", procedure_ref=ref, external_id=ext or key)
    return ev


def test_same_procedure_ref_links_in_lifecycle_order(clean_db):
    with session() as s:
        t = _ev(s, "n1", "tender", "proc-1", days=0)
        c = _ev(s, "n2", "contract", "proc-1", days=60, status="confirmed")
        other = _ev(s, "n3", "contract", "proc-2", days=60, status="confirmed")
        r = links.link_by_identifier(s)
        assert r["links_created"] == 1
        v = links.links_for(s, t.id)
        assert [x["event_id"] for x in v["lifecycle"]] == [c.id] and v["lifecycle"][0]["identifier"] == {"type": "procedure_ref", "value": "proc-1"}
        assert links.links_for(s, other.id)["lifecycle"] == []
        assert links.link_by_identifier(s)["links_created"] == 0  # idempotent


def test_amendment_suffix_is_recognised(clean_db):
    with session() as s:
        a = _ev(s, "a1", "contract", "CN100", ext="CN100", days=0, status="confirmed")
        b = _ev(s, "a2", "contract", "CN100", ext="CN100-A1", days=30, status="confirmed")
        links.link_by_identifier(s)
        row = s.execute(text("select link_type, identifier_type from procurement_links where from_event_id=:a and to_event_id=:b"), {"a": a.id, "b": b.id}).first()
        assert row == ("amends", "amendment_suffix")


def test_possible_links_are_unverified_and_change_nothing(clean_db):
    with session() as s:
        t = _ev(s, "p1", "tender", None, title="Pantserwielvoertuigen Boxer fase 2", days=0)
        c = _ev(s, "p2", "contract", None, title="Pantserwielvoertuigen Boxer fase 2", days=90, status="confirmed")
        before = (t.status, c.status, s.scalar(text("select count(*) from procurement_events")))
        assert links.link_by_identifier(s)["links_created"] == 0  # no identifier, no verified link
        assert links.suggest_possible(s)["possible_links_created"] == 1
        v = links.links_for(s, t.id)
        assert v["lifecycle"] == [] and len(v["possible_links"]) == 1 and v["possible_links"][0]["identifier"] is None
        s.refresh(t); s.refresh(c)
        assert (t.status, c.status, s.scalar(text("select count(*) from procurement_events"))) == before


def test_database_refuses_verified_link_without_identifier_and_possible_marked_verified(clean_db):
    with session() as s:
        a = _ev(s, "d1", "tender", None); b = _ev(s, "d2", "contract", None, days=5, status="confirmed")
        with pytest.raises(IntegrityError):
            with s.begin_nested():
                s.execute(text("insert into procurement_links (from_event_id,to_event_id,link_type,verified) values (:a,:b,'same_procedure',true)"), {"a": a.id, "b": b.id})
    with session() as s:
        a, b = s.scalars(select(ProcurementEvent).order_by(ProcurementEvent.id)).all()[:2]
        with pytest.raises(IntegrityError):
            with s.begin_nested():
                s.execute(text("insert into procurement_links (from_event_id,to_event_id,link_type,verified,identifier_value) values (:a,:b,'possible_link',true,'x')"), {"a": a.id, "b": b.id})


def test_pipeline_endpoint_reports_states(clean_db):
    from fastapi.testclient import TestClient
    from gdi.api.main import app
    r = TestClient(app).get("/api/coverage/pipeline")
    assert r.status_code == 200
    j = r.json()
    assert j["translation_label"].startswith("machine translation") and set(j["lifecycle_links"]) <= {"verified_by_identifier", "possible_unverified"}
    assert "never deleted" in j["procurement_relevance"]["note"]
