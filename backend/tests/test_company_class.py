"""Phase 5C-2c: company newsrooms and the registry's html-list spec. Company/press announcements must never become officially confirmed
procurement awards; the registry's declared selectors must work on a real page sample."""
from pathlib import Path

import yaml
from sqlalchemy import select

from gdi.db import session
from gdi.ingest import channels
from gdi.market import events, status as st
from gdi.models import ProcurementEvent, Source

REG = {x["key"]: x for x in yaml.safe_load((Path(__file__).parent.parent / "gdi" / "sources.yaml").read_text())["sources"]}
FX = Path(__file__).parent / "fixtures" / "5c2"


def test_no_registered_non_official_source_can_reach_confirmed(clean_db):
    """Property over the whole registry: only a government/intergovernmental/regulator/statistics class may support 'confirmed'."""
    with session() as s:
        rows = s.scalars(select(Source)).all()
    assert len(rows) > 70
    for src in rows:
        cls = st.source_class_of(src)
        cap = st.max_allowed([cls])
        if src.kind == "company":
            assert cls == "company" and cap == "announced", src.key
        elif src.kind == "journalism" or src.state_media:
            assert cls in ("media",) and cap == "reported", src.key
        if cap == "confirmed":
            assert cls in st.OFFICIAL_CLASSES and src.kind in ("official",) , src.key
        assert src.reliability_tier in (1, 2, 3, 4), src.key
        assert (src.reliability_tier == 3) == (src.kind == "company"), src.key


def test_company_evidence_requested_as_confirmed_is_capped_at_announced(clean_db):
    with session() as s:
        src = s.scalar(select(Source).where(Source.key == "co_saab"))
        ev, how = events.upsert_event(s, dedupe_key="t:company:1", stage="contract", status="confirmed", kind="procurement", buyer_iso2="SE", title_original="Saab wins order",
                                      language="en", announced_at=__import__("datetime").datetime(2026, 11, 1, tzinfo=__import__("datetime").timezone.utc),
                                      source_id=src.id,
                                      evidence=dict(source_id=src.id, source_class=st.source_class_of(src), sentence="Saab received an order."))
        assert how == "created" and ev.status == "announced"
    with session() as s:
        e = s.scalar(select(ProcurementEvent).where(ProcurementEvent.dedupe_key == "t:company:1"))
        assert e.status == "announced" and events.audit(s)["confirmed_without_official"] == 0


def test_state_media_flag_caps_at_reported(clean_db):
    class S:  # a registered outlet flagged state media, whatever class it declares
        source_class, state_media, kind = "government", True, "official"
    assert st.source_class_of(S) == "media" and st.max_allowed(["media"]) == "reported"


def test_registry_html_list_spec_works_on_real_page_sample():
    spec = REG["pl_mon"]["spec"]
    html = (FX / "govpl_ministry_home.html").read_text()
    items, prob = channels.extract_list(html, spec["url"], spec, "pl")
    assert prob is None and len(items) >= 3
    assert all(i.url.startswith("https://www.gov.pl/") and i.published and i.title for i in items)
    assert max(i.published for i in items).year == 2026


def test_company_registry_entries_keep_language_and_class():
    comp = [v for v in REG.values() if v["kind"] == "company"]
    assert len(comp) >= 9 and all(v["class"] == "company" and v["tier"] == 3 and v["access"] == "sitemap" for v in comp)
    assert {v["language"] for v in comp} >= {"en", "de", "fr", "tr"}
