"""Phase 5A: evidence-status invariants, contracts->events backfill, watchlist/alert evaluation, API auth. Synthetic data in gdi_test only."""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from gdi.api import main as api_main
from gdi.db import session
from gdi.market import events as ev_mod
from gdi.market import fx, status as st, watch
from gdi.models import (Alert, AlertRule, Article, Contract, Entity, ProcurementAward, ProcurementEvent, ProcurementEvidence,
                        ProcurementStatusHistory, Source, Watchlist, WatchItem)

NOW = datetime(2026, 11, 12, 11, 0, tzinfo=timezone.utc)
TOKEN = {"Authorization": "Bearer test-workspace-token-not-secret"}


def mk_event(s, *, status="reported", cls="media", buyer="TR", title="Tender for armoured vehicles", dedupe=None, stage="tender", **kw):
    e = ProcurementEvent(stage=stage, status=status, buyer_iso2=buyer, title_original=title, announced_at=kw.pop('announced_at', None) or datetime.now(timezone.utc), dedupe_key=dedupe or f"t:{title}:{buyer}:{status}", **kw)
    s.add(e)
    s.flush()
    ev = st.add_evidence(s, e, source_class=cls, sentence="evidence")
    s.add(ProcurementStatusHistory(event_id=e.id, old_status=None, new_status=status, evidence_id=ev.id, reason="test"))
    s.flush()
    return e


@pytest.fixture()
def db(clean_db):
    yield


# ---------------- status invariants ----------------
def test_confirmed_requires_official_evidence_at_database_level(db):
    with pytest.raises((IntegrityError, DBAPIError)):
        with session() as s:
            mk_event(s, status="confirmed", cls="media")
    with session() as s:
        assert s.scalar(select(func.count()).select_from(ProcurementEvent)) == 0


def test_confirmed_with_official_evidence_is_accepted(db):
    with session() as s:
        e = mk_event(s, status="confirmed", cls="government", stage="contract")
        assert ev_mod.audit(s)["confirmed_without_official"] == 0 and e.id


def test_set_status_rules_and_history(db):
    with session() as s:
        e = mk_event(s, status="reported", cls="media")
        with pytest.raises(st.StatusError):
            st.set_status(s, e, "confirmed", "inferred")          # no official evidence
        with pytest.raises(st.StatusError):
            st.set_status(s, e, "bogus", "x")
        ev = st.add_evidence(s, e, source_class="government", sentence="award notice")
        assert st.set_status(s, e, "confirmed", "official notice attached", ev) is True
        assert st.set_status(s, e, "confirmed", "again") is False
        hist = s.scalars(select(ProcurementStatusHistory).where(ProcurementStatusHistory.event_id == e.id).order_by(ProcurementStatusHistory.id)).all()
        assert [(h.old_status, h.new_status) for h in hist] == [(None, "reported"), ("reported", "confirmed")]


def test_cannot_remove_last_official_evidence_of_confirmed_event(db):
    with session() as s:
        e = mk_event(s, status="confirmed", cls="government", stage="contract")
        eid = e.id
    with pytest.raises((IntegrityError, DBAPIError)):
        with session() as s:
            s.execute(text("delete from procurement_evidence where event_id = :i"), {"i": eid})


def test_evidence_official_flag_must_match_class(db):
    with pytest.raises((IntegrityError, DBAPIError)):
        with session() as s:
            e = mk_event(s)
            s.execute(text("insert into procurement_evidence (event_id, source_class, is_official) values (:i, 'media', true)"), {"i": e.id})


def test_status_ceiling_by_evidence_class():
    assert st.max_allowed(["media"]) == "reported"
    assert st.max_allowed(["company"]) == "announced"      # company press releases never reach confirmed alone
    assert st.max_allowed(["analysis"]) == "signal"
    assert st.max_allowed(["government"]) == "confirmed"
    assert st.max_allowed(["government"], tender_or_budget=True) == "anticipated"
    assert st.max_allowed(["media", "government"]) == "confirmed"


# ---------------- backfill ----------------
def test_backfill_reconciles_and_never_inflates(db):
    with session() as s:
        news = s.scalar(select(Source).where(Source.key == "breakingdefense"))
        off = s.scalar(select(Source).where(Source.key == "dod_contracts"))
        usa = s.scalar(select(Source).where(Source.key == "usaspending"))
        a_news = Article(canonical_url="https://x.test/1", source_id=news.id, guid="1", title="Firm wins deal", title_key="1", published_at=NOW, raw_meta={})
        a_off = Article(canonical_url="https://x.test/2", source_id=off.id, guid="2", title="Contracts for Nov 12", title_key="2", published_at=NOW, raw_meta={})
        s.add_all([a_news, a_off])
        s.flush()
        aw = ProcurementAward(source_id=usa.id, external_id="E1", recipient_name="Acme", amount=1e6, currency="USD", action_date=NOW, url="https://usaspending.gov/x")
        s.add(aw)
        s.flush()
        # a media-sourced row whose stored status says 'confirmed' must not be confirmed without official evidence
        s.add_all([
            Contract(article_id=a_news.id, kind="award", status="confirmed", sentence="Firm wins a $5 million deal.", confidence=0.7, announced_at=NOW, customer_iso2="US", value_amount=5e6, currency="USD"),
            Contract(article_id=a_off.id, kind="award", status="confirmed", sentence="Acme was awarded $9 million.", confidence=0.9, announced_at=NOW, customer_iso2="US"),
            Contract(award_id=aw.id, kind="award", status="confirmed", sentence="USAspending award", confidence=0.95, announced_at=NOW, customer_iso2="US", value_amount=1e6, currency="USD"),
            Contract(article_id=a_news.id, kind="procurement", status="anticipated", sentence="Army plans to buy trucks.", confidence=0.5, announced_at=NOW, customer_iso2="US"),
        ])
    with session() as s:
        r = ev_mod.sync_events(s)
        assert r == {"created": 4, "pending": 0}
        assert ev_mod.sync_events(s)["created"] == 0          # idempotent
    with session() as s:
        n_c = s.scalar(select(func.count()).select_from(Contract))
        n_e = s.scalar(select(func.count()).select_from(ProcurementEvent))
        assert n_c == n_e == 4
        by = dict(s.execute(text("select e.legacy_contract_id, e.status from procurement_events e")).all())
        stat = {c.sentence[:12]: by[c.id] for c in s.scalars(select(Contract))}
        assert stat["Firm wins a "] == "reported"            # media + stored 'confirmed' -> capped at reported
        assert stat["Acme was awa"] == "confirmed"           # official source
        assert stat["USAspending "] == "confirmed"           # official award record
        assert stat["Army plans t"] == "anticipated"
        assert ev_mod.audit(s) == {"confirmed_without_official": 0, "events_without_evidence": 0, "events_without_history": 0, "signal_marked_award": 0}


# ---------------- alerts ----------------
def mk_list(s, items, **rule):
    wl = Watchlist(name=rule.pop("name", "wl"))
    s.add(wl)
    s.flush()
    for t, r in items:
        wl.items.append(WatchItem(target_type=t, target_ref=r))
    wl.rule = AlertRule(triggers=rule.pop("triggers", ["new", "status_up"]), min_status=rule.pop("min_status", "anticipated"), include_articles=rule.pop("include_articles", False))
    s.flush()
    return wl


def test_first_evaluation_sets_cursors_without_flooding(db):
    with session() as s:
        mk_event(s, buyer="TR", title="Old tender")
        wl = mk_list(s, [("country", "TR")])
        r = watch.evaluate_rule(s, wl.rule)
        assert r["initialised"] and r["created"] == 0
        assert s.scalar(select(func.count()).select_from(Alert)) == 0


def test_new_event_alert_dedupe_and_filtering(db):
    with session() as s:
        wl = mk_list(s, [("country", "TR"), ("keyword", "armoured")])
        watch.evaluate_rule(s, wl.rule)
        mk_event(s, buyer="TR", title="Tender for vehicles", dedupe="a")
        mk_event(s, buyer="FR", title="Armoured vehicles contract", dedupe="b")         # keyword match
        mk_event(s, buyer="FR", title="Radar upgrade", dedupe="c")                      # no match
        assert watch.evaluate_rule(s, wl.rule)["created"] == 2
        assert watch.evaluate_rule(s, wl.rule)["created"] == 0                          # idempotent
        rows = s.scalars(select(Alert).order_by(Alert.id)).all()
        assert {tuple(a.matched) for a in rows} == {("country:TR",), ("keyword:armoured",)}
        assert all(a.status == "reported" for a in rows)                                  # event status carried verbatim


def test_min_status_filter(db):
    with session() as s:
        wl = mk_list(s, [("country", "TR")], min_status="reported")
        watch.evaluate_rule(s, wl.rule)
        mk_event(s, buyer="TR", status="anticipated", title="Planned buy", dedupe="p")
        mk_event(s, buyer="TR", status="signal", title="Analytic signal", dedupe="q")
        mk_event(s, buyer="TR", status="reported", title="Reported buy", dedupe="r")
        assert watch.evaluate_rule(s, wl.rule)["created"] == 1


def test_status_upgrade_alert_only_with_evidence(db):
    with session() as s:
        e = mk_event(s, buyer="TR", status="reported", cls="media", title="Reported award", stage="contract")
        wl = mk_list(s, [("country", "TR")], triggers=["status_up"])
        watch.evaluate_rule(s, wl.rule)
        ev = st.add_evidence(s, e, source_class="government", sentence="official award notice")
        st.set_status(s, e, "confirmed", "official notice", ev)
        assert watch.evaluate_rule(s, wl.rule)["created"] == 1
        a = s.scalars(select(Alert)).one()
        assert a.trigger == "status_up" and a.status == "confirmed" and a.detail["from"] == "reported"
        assert watch.evaluate_rule(s, wl.rule)["created"] == 0
        # a downgrade (correction) never alerts as an upgrade
        st.set_status(s, e, "reported", "correction")
        assert watch.evaluate_rule(s, wl.rule)["created"] == 0


def test_entity_watch_includes_children_and_region(db):
    with session() as s:
        parent = Entity(kind="contractor", name="Parent Co")
        s.add(parent)
        s.flush()
        child = Entity(kind="contractor", name="Child Div", parent_id=parent.id)
        s.add(child)
        s.flush()
        wl = mk_list(s, [("entity", str(parent.id)), ("region", "ASIA_PACIFIC")])
        watch.evaluate_rule(s, wl.rule)
        mk_event(s, buyer="US", supplier_entity_id=child.id, title="Child wins", dedupe="c1")
        mk_event(s, buyer="JP", title="Japanese tender", dedupe="c2")
        mk_event(s, buyer="DE", title="German tender", dedupe="c3")
        assert watch.evaluate_rule(s, wl.rule)["created"] == 2


def test_alert_cap_keeps_cursor_so_nothing_is_lost(db):
    with session() as s:
        wl = mk_list(s, [("country", "TR")])
        watch.evaluate_rule(s, wl.rule)
        for i in range(watch.MAX_ALERTS_PER_RUN + 5):
            mk_event(s, buyer="TR", title=f"Tender {i}", dedupe=f"cap{i}")
        r = watch.evaluate_rule(s, wl.rule)
        assert r.get("capped") and r["created"] == watch.MAX_ALERTS_PER_RUN
        r2 = watch.evaluate_rule(s, wl.rule)
        assert r2["created"] == 5 and not r2.get("capped")
        assert s.scalar(select(func.count()).select_from(Alert)) == watch.MAX_ALERTS_PER_RUN + 5
        assert watch.evaluate_rule(s, wl.rule)["created"] == 0


def test_preview_does_not_write(db):
    with session() as s:
        mk_event(s, buyer="TR", title="Tender X", dedupe="pv")
        wl = mk_list(s, [("country", "TR")])
        p = watch.preview(s, wl.id, 3650)
        assert p["events"] == 1 and p["events_by_status"] == {"reported": 1}
        assert s.scalar(select(func.count()).select_from(Alert)) == 0


# ---------------- FX ----------------
ECB = """<gesmes:Envelope><Cube><Cube time='2026-11-12'><Cube currency='USD' rate='1.0800'/><Cube currency='GBP' rate='0.8500'/></Cube>
<Cube time='2026-11-11'><Cube currency='USD' rate='1.0700'/></Cube></Cube></gesmes:Envelope>"""


def test_fx_parse_store_and_convert(db):
    rows = fx.parse_ecb(ECB)
    assert len(rows) == 3
    with session() as s:
        assert fx.store(s, rows) == 3 and fx.store(s, rows) == 0
        c = fx.convert(s, 1080.0, "USD", "EUR", datetime(2026, 11, 12))
        assert c["amount"] == 1000.0 and c["indicative"] is True and c["source"] == "ECB"
        assert fx.convert(s, 100.0, "USD", "GBP", datetime(2026, 11, 12))["amount"] == pytest.approx(78.7, abs=0.01)
        assert fx.convert(s, 100.0, "JPY", "EUR", datetime(2026, 11, 12)) is None      # no rate -> no conversion
        assert fx.convert(s, 100.0, "USD", "EUR", datetime(2026, 12, 25)) is None      # stale (> tolerance)
        assert fx.convert(s, None, "USD", "EUR", datetime(2026, 11, 12)) is None
        assert fx.convert(s, 5.0, None, "EUR", datetime(2026, 11, 12)) is None


# ---------------- API ----------------
@pytest.fixture()
def client(db):
    return TestClient(api_main.app)


def test_reads_open_writes_need_token(client):
    assert client.get("/api/watch/lists").status_code == 200
    assert client.get("/api/watch/status").json() == {"writable": True, "private_path": None, "trusted_session": False}
    body = {"name": "Turkey", "items": [{"target_type": "country", "target_ref": "tr"}]}
    assert client.post("/api/watch/lists", json=body).status_code == 401
    assert client.post("/api/watch/lists", json=body, headers={"Authorization": "Bearer wrong"}).status_code == 401
    r = client.post("/api/watch/lists", json=body, headers=TOKEN)
    assert r.status_code == 201 and r.json()["items"][0]["target_ref"] == "TR" and r.json()["rule"]["armed"] is False
    assert client.get("/api/watch/auth").status_code == 401 and client.get("/api/watch/auth", headers=TOKEN).status_code == 200


def test_validation_and_crud(client):
    h = TOKEN
    bad = lambda items: client.post("/api/watch/lists", json={"name": "x", "items": items}, headers=h).status_code  # noqa: E731
    assert bad([{"target_type": "country", "target_ref": "ZZZ"}]) == 422
    assert bad([{"target_type": "entity", "target_ref": "99999"}]) == 422
    assert bad([{"target_type": "keyword", "target_ref": "a"}]) == 422
    assert bad([{"target_type": "domain", "target_ref": "plasma"}]) == 422
    assert bad([{"target_type": "wizard", "target_ref": "x"}]) == 422
    assert client.post("/api/watch/lists", json={"name": "x", "triggers": ["bogus"]}, headers=h).status_code == 422
    r = client.post("/api/watch/lists", json={"name": "Asia", "items": [{"target_type": "region", "target_ref": "asia_pacific"}, {"target_type": "keyword", "target_ref": "Hypersonic"}]}, headers=h)
    lid = r.json()["id"]
    assert client.post("/api/watch/lists", json={"name": "Asia"}, headers=h).status_code == 409
    r = client.put(f"/api/watch/lists/{lid}", json={"name": "Asia2", "items": [{"target_type": "keyword", "target_ref": "drone"}], "triggers": ["new"], "min_status": "reported"}, headers=h)
    assert r.status_code == 200 and [i["target_ref"] for i in r.json()["items"]] == ["drone"] and r.json()["rule"]["min_status"] == "reported"
    assert client.get(f"/api/watch/lists/{lid}/preview").json()["events"] == 0
    assert client.delete(f"/api/watch/lists/{lid}", headers=h).status_code == 204
    assert client.get(f"/api/watch/lists/{lid}/preview").status_code == 404


def test_alert_inbox_state_and_atom(client):
    with session() as s:
        wl = mk_list(s, [("country", "TR")], name="Turkey <watch>")
        watch.evaluate_rule(s, wl.rule)
        mk_event(s, buyer="TR", title="Tender <script>alert(1)</script> & more", dedupe="x1", currency="TRY", amount_original=5e6, amount_text="5 million TL")
    assert client.post("/api/watch/evaluate").status_code == 401
    assert client.post("/api/watch/evaluate", headers=TOKEN).json()["created"] == 1
    j = client.get("/api/watch/alerts").json()
    assert j["new"] == 1 and j["alerts"][0]["status"] == "reported" and j["alerts"][0]["currency"] == "TRY"
    aid = j["alerts"][0]["id"]
    assert client.post("/api/watch/alerts/state", json={"ids": [aid], "state": "seen"}).status_code == 401
    assert client.post("/api/watch/alerts/state", json={"ids": [aid], "state": "seen"}, headers=TOKEN).json() == {"updated": 1}
    assert client.get("/api/watch/alerts").json()["alerts"] == []
    assert client.post("/api/watch/alerts/state", json={"ids": [aid], "state": "bogus"}, headers=TOKEN).status_code == 422
    x = client.get("/api/watch/feed.atom")
    assert x.headers["content-type"].startswith("application/atom+xml") and "<script>" not in x.text and "&lt;script&gt;" in x.text


def test_events_api_filters_and_indicative_conversion(client):
    with session() as s:
        fx.store(s, fx.parse_ecb(ECB))
        e = mk_event(s, buyer="US", status="confirmed", cls="government", stage="contract", title="Official award", dedupe="ev1", currency="USD", amount_original=1080.0,
                     announced_at=datetime(2026, 11, 12, 12, tzinfo=timezone.utc))  # same day as the fixture ECB rates (not "now")
        mk_event(s, buyer="TR", title="Ambiguous amount", dedupe="ev2", currency=None, amount_original=5e6, currency_ambiguous=True)
        eid = e.id
    j = client.get("/api/market/events?to=EUR").json()
    assert j["total"] == 2
    ev = {x["title"]: x for x in j["events"]}
    assert ev["Official award"]["indicative"]["amount"] == 1000.0 and ev["Official award"]["has_official_evidence"] is True
    assert "indicative" not in ev["Ambiguous amount"]                      # never converted
    assert client.get("/api/market/events?status=confirmed").json()["total"] == 1
    assert client.get("/api/market/events?country=TR").json()["total"] == 1
    assert client.get("/api/market/events?status=bogus").status_code == 422
    d = client.get(f"/api/market/events/{eid}").json()
    assert d["evidence"][0]["is_official"] is True and d["history"][0]["new_status"] == "confirmed"
    assert client.get("/api/market/events/999999").status_code == 404
    assert client.get("/api/market/audit").json()["confirmed_without_official"] == 0
