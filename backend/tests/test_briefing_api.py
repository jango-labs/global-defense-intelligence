"""Briefing generation and read API, against synthetic fixture articles in the gdi_test database."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from gdi.api import main as api_main
from gdi.briefing import common
from gdi.briefing import generate as gen
from gdi.classify import ai
from gdi.classify.pipeline import classify_pending
from gdi.db import session
from gdi.models import Article, Briefing, BriefingCitation, Source

NOW = datetime(2026, 11, 12, 11, 0, tzinfo=timezone.utc)  # 06:00 America/New_York
FIXTURES = [
    ("Poland orders 96 Apache attack helicopters", "Poland's defence ministry signed a contract with Boeing for 96 AH-64E Apache helicopters.", 2),
    ("Navy awards Huntington Ingalls $120 million Virginia-class contract", "The U.S. Navy awarded Huntington Ingalls a contract for Virginia-class submarine work.", 3),
    ("Japan expands cyber defense command with AI tools", "Japan's Self-Defense Forces will expand cyber defense with artificial intelligence and zero trust networks.", 4),
    ("India test-fires Agni ballistic missile", "India's DRDO conducted a ballistic missile test from Odisha, the Indian Army said.", 5),
    ("Space Force launches GPS III satellite on Vulcan", "The U.S. Space Force launched a GPS III satellite into orbit aboard a Vulcan rocket.", 6),
    ("Nigeria and France sign naval patrol vessel deal", "Nigeria signed a deal with France's Naval Group for offshore patrol vessels for its navy.", 7),
    ("Brazil orders more Gripen fighter aircraft", "Brazil's air force ordered additional Gripen fighter jets from Saab.", 8),
    ("Saudi Arabia and Rheinmetall form joint venture for ammunition plant", "Saudi Arabia and Rheinmetall agreed a joint venture to build an artillery ammunition plant.", 9),
    ("NATO allies hold Baltic air defense exercise", "Germany, Poland and Lithuania joined a NATO air defense exercise with Patriot and IRIS-T systems in the Baltic.", 10),
    ("Australia boosts defence budget for AUKUS submarines", "Australia's budget adds funding for AUKUS nuclear-powered submarines and shipbuilding.", 11),
    ("Ukraine receives new armored vehicles", "Ukraine's army received Leopard 2 tanks and Bradley infantry fighting vehicles.", 12),
    ("Taiwan unveils new drone for coastal defense", "Taiwan's military unveiled a new drone and uncrewed surface vessel design.", 13),
    ("Lockheed Martin opens new F-35 production line", "Lockheed Martin opened a new F-35 production line to raise output for international customers.", 14),
    ("Chile Navy receives new frigate", "Chile's navy received a frigate built in British shipyards.", 15),
    ("Mexico Army buys tactical vehicles", "Mexico's army purchased new tactical vehicles for border units.", 16),
    ("Kenya Defence Forces receive helicopters", "Kenya's air force received new helicopters from the United States.", 17),
]


@pytest.fixture()
def corpus(clean_db):
    with session() as s:
        src = s.scalar(select(Source).where(Source.key == "breakingdefense"))
        for i, (t, x, h) in enumerate(FIXTURES):
            s.add(Article(canonical_url=f"https://fixture.test/{i}", source_id=src.id, guid=f"f{i}", title=t, title_key=f"k{i}",
                          published_at=NOW - timedelta(hours=h), feed_excerpt=x, raw_meta={"link": f"https://fixture.test/{i}"}))
    classify_pending()
    from gdi.kg.store import process_pending
    process_pending()
    yield


def all_devs(S):
    devs = list(S["executive"]) + S["contracts"] + S["industry"]
    for grp in ("regions", "domains"):
        for v in S[grp].values():
            devs += v
    return devs


def test_briefing_v2_structure_and_citations(corpus):
    out = gen.generate_briefing(trigger="test", now=NOW, use_model=False)
    assert out["briefing_date"] == "2026-11-12" and out["status"] == "ok"
    with session() as s:
        b = s.scalar(select(Briefing).where(Briefing.briefing_date == date(2026, 11, 12)))
        S = b.sections
        assert S["version"] == 2 and 5 <= len(S["executive"]) <= 10
        cites = {c.n: c.article_id for c in s.scalars(select(BriefingCitation).where(BriefingCitation.briefing_id == b.id))}
        devs = all_devs(S)
        assert devs and all(d["cites"] and all(n in cites for n in d["cites"]) for d in devs)
        assert all(d["basis"] in ("reported", "confirmed") for d in devs)
        # without a model nothing is synthesized: text is the publisher's own words, title the original headline
        for d in S["executive"]:
            a = s.get(Article, cites[d["cites"][0]])
            assert d["synthesis"] == "extract" and d["title"] == a.title.rstrip(".")
        assert S["implications"] == [] and S["trends"] == [] and S["signals"] == []
        arts = s.scalars(select(Article).where(Article.id.in_(cites.values())))
        assert all(NOW - timedelta(hours=S["meta"]["window_hours"]) < a.published_at <= NOW for a in arts)


def test_related_stories_are_combined_into_one_development(corpus):
    with session() as s:
        src = s.scalar(select(Source).where(Source.key == "usni"))
        s.add(Article(canonical_url="https://fixture.test/dup-apache", source_id=src.id, guid="dup", title="Poland signs Apache helicopter deal with Boeing",
                      title_key="kdup", published_at=NOW - timedelta(hours=1), feed_excerpt="Poland signed a deal with Boeing for Apache attack helicopters.",
                      raw_meta={"link": "https://fixture.test/dup-apache"}))
    classify_pending()
    from gdi.kg.store import process_pending
    process_pending()
    gen.generate_briefing(trigger="test", now=NOW, use_model=False)
    with session() as s:
        S = s.scalar(select(Briefing).where(Briefing.briefing_date == date(2026, 11, 12))).sections
        apache = [d for d in S["executive"] if "Apache" in d["title"]]
        assert len(apache) == 1 and len(apache[0]["cites"]) == 2 and len(apache[0]["sources"]) == 2


def test_briefing_window_extends_when_sparse(corpus):
    out = gen.generate_briefing(trigger="test", now=NOW + timedelta(hours=12), use_model=False)
    assert out["window_hours"] >= 24


def _fake_model(dev_reply, analysis_reply):
    def ollama(system, payload, **k):
        return ai.LlmResult(json.dumps(dev_reply(json.loads(payload))), "ollama", "fixture-model", 1)

    def call(system, payload):
        return ai.LlmResult(json.dumps(analysis_reply(system, json.loads(payload)["items"])), "ollama", "fixture-model", 1)
    return ollama, call


def test_synthesis_grounded_kept_invented_rejected(corpus, monkeypatch):
    def dev(p):
        r = p["reports"][0]
        if "Apache" in r["title"]:  # invents a contractor and a number -> must fall back to the publisher's words
            return {"title": "Poland orders helicopters", "summary": "Poland ordered 120 helicopters from Lockheed Martin in a record deal for its army."}
        return {"title": r["title"], "summary": (r["text"] or r["title"])}

    def analysis(system, items):
        n = items[0]["n"]
        if "implications" in system:
            return {"implications": [{"text": items[0]["title"] + " signals continued demand.", "cites": [n]},
                                     {"text": "Raytheon will win a $9 billion follow-on next year.", "cites": [n]},
                                     {"text": "Uncited speculation.", "cites": []}]}
        if "trends" in system:
            return {"trends": [{"text": "Several of these developments involve " + items[0]["title"].split()[0] + ".", "cites": [n]}]}  # one cite -> dropped
        return {"signals": [{"text": "Further orders could follow " + items[0]["title"].split()[0] + "'s deal.", "cites": [n]}]}
    ollama, call = _fake_model(dev, analysis)
    monkeypatch.setattr(ai, "ollama_chat", ollama)
    monkeypatch.setattr(common, "_call", call)
    out = gen.generate_briefing(trigger="test", now=NOW, use_model=True)
    with session() as s:
        S = s.scalar(select(Briefing).where(Briefing.briefing_date == date(2026, 11, 12))).sections
        ap = [d for d in all_devs(S) if "Apache" in " ".join(o["title"] for o in d["originals"])]
        assert ap and all(d["synthesis"] == "extract" and "Lockheed" not in d["text"] for d in ap)
        assert any(d["synthesis"] == "ollama:fixture-model" for d in S["executive"])
        assert len(S["implications"]) == 1 and "Raytheon" not in S["implications"][0]["text"] and S["implications"][0]["basis"] == "analysis"
        assert S["trends"] == []  # trends must connect at least two developments
        assert S["signals"] and all(p["basis"] == "inferred" for p in S["signals"])
        assert any(d["basis"] == "confirmed" for d in S["contracts"])
    assert out["generator"] == "rules + ollama:fixture-model"


def test_non_english_reporting_is_translated_with_original_kept(corpus, monkeypatch):
    with session() as s:
        src = s.scalar(select(Source).where(Source.key == "zonamilitar"))
        s.add(Article(canonical_url="https://fixture.test/es", source_id=src.id, guid="es1", language="es", title="La Armada de Chile recibe una nueva fragata",
                      title_key="kes", published_at=NOW - timedelta(minutes=30), feed_excerpt="La Armada de Chile recibió una fragata construida en astilleros británicos.",
                      raw_meta={"link": "https://fixture.test/es"}))
    classify_pending()
    with session() as s:
        s.execute(Article.__table__.update().where(Article.guid == "es1").values(relevance=99))

    def dev(p):
        r = p["reports"][0]
        if r["language"] == "Spanish":
            return {"title": "Chilean Navy receives new frigate", "summary": "Chile's navy received a frigate built in British shipyards."}
        return {"title": r["title"], "summary": r["text"] or r["title"]}
    ollama, call = _fake_model(dev, lambda system, items: {})
    monkeypatch.setattr(ai, "ollama_chat", ollama)
    monkeypatch.setattr(common, "_call", call)
    gen.generate_briefing(trigger="test", now=NOW, use_model=True)
    with session() as s:
        S = s.scalar(select(Briefing).where(Briefing.briefing_date == date(2026, 11, 12))).sections
        d = next(d for d in all_devs(S) if any(o["language"] == "es" for o in d["originals"]))
        assert d["translated_from"] == "Spanish" and d["title"] == "Chilean Navy receives new frigate"
        assert any(o["title"] == "La Armada de Chile recibe una nueva fragata" for o in d["originals"])  # original headline preserved


def test_failed_translation_keeps_original_with_note(corpus, monkeypatch):
    with session() as s:
        src = s.scalar(select(Source).where(Source.key == "zonamilitar"))
        s.add(Article(canonical_url="https://fixture.test/es2", source_id=src.id, guid="es2", language="es", title="El Ejército Argentino evalúa misiles antitanque",
                      title_key="kes2", published_at=NOW - timedelta(minutes=20), feed_excerpt="El Ejército Argentino analiza nuevos misiles antitanque portátiles.",
                      raw_meta={"link": "https://fixture.test/es2"}))
    classify_pending()
    with session() as s:
        s.execute(Article.__table__.update().where(Article.guid == "es2").values(relevance=99))
    ollama, call = _fake_model(lambda p: {"title": "Argentina buys Javelin missiles from Lockheed", "summary": "Argentina bought 300 Javelin missiles from Lockheed Martin for its army units."},
                               lambda system, items: {})
    monkeypatch.setattr(ai, "ollama_chat", ollama)
    monkeypatch.setattr(common, "_call", call)
    gen.generate_briefing(trigger="test", now=NOW, use_model=True)
    with session() as s:
        S = s.scalar(select(Briefing).where(Briefing.briefing_date == date(2026, 11, 12))).sections
        d = next(d for d in all_devs(S) if any(o["language"] == "es" for o in d["originals"]))
        assert d["synthesis"] == "extract" and d["title"].startswith("El Ejército") and "translation unavailable" in d["untranslated_note"]


def test_failed_generation_keeps_previous_briefing(corpus):
    gen.generate_briefing(trigger="test", now=NOW, use_model=False)
    with pytest.raises(RuntimeError):
        gen.generate_briefing(trigger="test", now=NOW + timedelta(days=10), use_model=False)  # nothing in window
    with session() as s:
        assert s.scalar(select(Briefing.status).where(Briefing.briefing_date == date(2026, 11, 12))) == "ok"
        assert s.scalar(select(Briefing.status).where(Briefing.briefing_date == date(2026, 11, 22))) == "failed"


# ---------------- API ----------------
@pytest.fixture()
def client(corpus):
    api_main.cache.clear()
    api_main.limiter._b.clear()
    return TestClient(api_main.app)


def test_country_and_domain_views(client):
    s = client.get("/api/countries/PL/summary?days=365").json()
    assert s["name"] == "Poland" and s["total_recent"] >= 1 and {d["key"] for d in s["domains"]} == {"air", "land", "sea", "space", "cyber_ai"}
    page = client.get("/api/countries/PL/articles?limit=1&since=2020-01-01T00:00:00Z").json()
    assert page["items"] and page["limit"] == 1
    if page["total"] > 1:
        assert page["has_more"]
    air = client.get("/api/countries/BR/articles?domain=air&since=2020-01-01T00:00:00Z").json()
    assert air["items"] and all("air" in a["domains"] for a in air["items"])
    empty = client.get("/api/countries/BR/articles?domain=space&since=2020-01-01T00:00:00Z").json()
    assert empty["items"] == [] and empty["total"] == 0  # empty state, never filler


def test_article_links_to_original(client):
    a = client.get("/api/countries/JP/articles?since=2020-01-01T00:00:00Z").json()["items"][0]
    assert a["url"].startswith("https://fixture.test/") and a["source"]["name"] == "Breaking Defense"


def test_search_full_text_and_filters(client):
    r = client.get("/api/search?q=Apache").json()
    assert r["total"] >= 1 and any("Apache" in a["title"] for a in r["items"])
    assert client.get("/api/search?q=Gripen&domain=air").json()["total"] >= 1
    assert client.get("/api/search?region=AFRICA").json()["total"] >= 1
    assert client.get("/api/search?country=XX&q=Apache").json()["total"] == 0
    assert client.get("/api/search?country=TOOLONG").status_code == 422


def test_input_validation_and_unknown_country(client):
    assert client.get("/api/countries/ZZ/summary").status_code == 404
    assert client.get("/api/countries/PL/articles?limit=500").status_code == 422
    assert client.get("/api/countries/PL/articles?domain=nuclear").status_code == 422


def test_admin_requires_token(client):
    assert client.post("/api/admin/ingest").status_code == 401
    assert client.get("/api/admin/status", headers={"Authorization": "Bearer wrong"}).status_code == 401
    ok = client.get("/api/admin/status", headers={"Authorization": "Bearer test-admin-token-not-secret"})
    assert ok.status_code == 200 and "runs" in ok.json()


def test_briefing_endpoints_and_stale_flag(client):
    assert client.get("/api/briefings/latest").status_code == 404  # none yet: honest empty state
    gen.generate_briefing(trigger="test", now=NOW, use_model=False)
    b = client.get("/api/briefings/latest").json()
    assert b["briefing_date"] == "2026-11-12" and b["citations"]
    assert b["stale"] is (date.today() > date(2026, 11, 12))
    assert client.get("/api/briefings/2026-11-12/print").text.count("<sup>") >= 5
    assert client.get("/api/briefings").json()[0]["briefing_date"] == "2026-11-12"


def test_globe_status_reflects_stored_records(client):
    g = client.get("/api/globe/status").json()
    assert {"countries", "fresh_hours", "recent_days", "last_ingest_at"} <= set(g)
    # fixtures are dated 2026-11-12; statuses are computed from the database relative to now, so only shape is asserted here
    assert all(c["status"] in ("day", "week", "none") for c in g["countries"])


def test_security_headers_and_no_internal_details(client):
    r = client.get("/api/health")
    assert r.headers["x-content-type-options"] == "nosniff" and "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "GDIState" not in r.text and "postgresql" not in r.text


def test_rate_limit(client):
    codes = [client.get("/api/search?q=x").status_code for _ in range(25)]
    assert 429 in codes
