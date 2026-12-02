"""Phase 5C-2d: language detection across waves, the wave-2 gate, original-language preservation and article provenance. Offline."""
import hashlib
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from sqlalchemy import select, text

from gdi.db import session
from gdi.ingest import lang_gate
from gdi.ingest.fetch import Fetcher
from gdi.ingest.normalize import content_hash
from gdi.ingest.runner import run_ingestion
from gdi.market.lang import WAVE1, WAVE2, detect
from gdi.models import Article, ArticleProvenance, Source, SourceFeed

SAMPLES = {
    "es": "El Ministerio de Defensa firmó el contrato para la adquisición de dos fragatas que serán entregadas por la Armada",
    "fr": "Le ministère des armées a signé un contrat avec la DGA pour l'acquisition de nouveaux véhicules qui sont destinés aux forces",
    "de": "Das Bundesamt für Ausrüstung hat einen Auftrag für neue Fahrzeuge vergeben und der Vertrag wurde von der Bundeswehr unterzeichnet",
    "pt": "O Ministério da Defesa assinou o contrato para a aquisição de navios que serão entregues à Marinha e não ao Exército",
    "it": "Il ministero della Difesa ha firmato il contratto per la fornitura di nuovi elicotteri che sono destinati all'Esercito italiano",
    "pl": "Agencja Uzbrojenia podpisała umowę na dostawę nowych pojazdów dla wojska oraz dla sił zbrojnych jak i przetarg",
    "tr": "Savunma Sanayii Başkanlığı yeni zırhlı araçlar için sözleşme imzaladı ve bu ihale için çok önemli olarak değerlendiriliyor",
    "nl": "Defensie start logistieke aanbestedingen voor de nieuwe munitie en het contract wordt door het ministerie getekend",
    "sv": "Försvarsmakten och FMV har tecknat ett avtal om nya stridsfordon för armén som är en del av försvaret",
    "fi": "Puolustusvoimat on tehnyt sopimuksen uusista ajoneuvoista ja se on myös osa puolustusta",
    "ko": "국방부는 새로운 전투기 도입 계약을 체결했다", "ja": "防衛省は新型護衛艦の調達契約を締結した",
    "ru": "Министерство обороны подписало контракт на поставку новых танков", "uk": "Міністерство оборони підписало контракт на постачання нових дронів і розвідувальних засобів",
    "ar": "وزارة الدفاع وقعت عقدا جديدا لشراء طائرات مسيرة للقوات المسلحة", "zh": "国防部签署了新型无人机采购合同",
    "fa": "وزارت دفاع قرارداد جدیدی برای خرید پهپاد امضا کرد و گفت که این پروژه", "hi": "रक्षा मंत्रालय ने नई मिसाइल प्रणाली की खरीद के लिए अनुबंध पर हस्ताक्षर किए हैं",
    "id": "Kementerian Pertahanan menandatangani kontrak pengadaan kapal yang akan digunakan oleh TNI untuk pertahanan", "he": "משרד הביטחון חתם על חוזה חדש לרכש כלי רכב משוריינים",
}


@pytest.mark.parametrize("lang", sorted(SAMPLES))
def test_detects_every_wave_language(lang):
    got, conf = detect(SAMPLES[lang])
    assert got == lang and conf >= 0.6


def test_waves_are_disjoint_and_complete():
    assert not set(WAVE1) & set(WAVE2) and set(WAVE2) == {"ru", "uk", "ar", "zh", "fa", "hi", "id", "he"}
    assert set(WAVE1) >= {"es", "fr", "de", "pt", "it", "pl", "tr", "sv", "no", "fi", "nl", "ko", "ja"}


def test_gate_defaults_to_all_wave2_inactive_and_activation_is_recorded(clean_db):
    with session() as s:
        assert lang_gate.inactive_languages(s) == set(WAVE2)
        lang_gate.activate(s, "ar", "eval 2026-11-17: precision 0.9 on 40 items")
    with session() as s:
        assert "ar" not in lang_gate.inactive_languages(s)
        ev = s.execute(text("select value->'evidence'->>'ar' from settings where key = 'languages.active_wave2'")).scalar()
        assert "precision" in ev
        with pytest.raises(ValueError):
            lang_gate.activate(s, "es", "x")


RSS_ES = """<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Firma del contrato para la adquisición de dos fragatas</title><link>https://m.example/1</link><pubDate>Tue, 10 Nov 2026 08:00:00 GMT</pubDate>
<description>El Ministerio de Defensa firmó el contrato con el astillero para la Armada.</description></item>
<item><title>Defence ministry signs frigate contract</title><link>https://m.example/2</link><pubDate>Tue, 10 Nov 2026 09:00:00 GMT</pubDate><description>The ministry signed the contract.</description></item>
</channel></rss>""".encode()


def _fetcher(body):
    def h(req):
        return httpx.Response(404) if req.url.path == "/robots.txt" else httpx.Response(200, content=body, headers={"content-type": "application/rss+xml"})
    return Fetcher("GDI-Test/1.0", timeout=2, retries=1, min_interval=0, transport=httpx.MockTransport(h), sleep=lambda s: None)


def _only(s, key, lang):
    src = s.scalar(select(Source).where(Source.key == "uk_dio"))
    src.key, src.language, src.enabled, src.licence, src.terms_url = key, lang, True, "Test licence", "https://m.example/terms"
    for f in list(src.feeds):
        s.delete(f)
    s.flush()
    s.execute(text("update source_feeds set enabled = false"))
    s.add(SourceFeed(source_id=src.id, url="https://m.example/feed", enabled=True))


def test_original_text_language_and_provenance_are_stored(clean_db):
    with session() as s:
        _only(s, "es_test", "es")
    res = run_ingestion("test", fetcher=_fetcher(RSS_ES))
    assert res["new"] == 2
    with session() as s:
        arts = {a.canonical_url: a for a in s.scalars(select(Article))}
        a1, a2 = arts["https://m.example/1"], arts["https://m.example/2"]
        assert a1.title == "Firma del contrato para la adquisición de dos fragatas" and a1.language == "es"      # original kept, language as declared/detected
        assert a2.language == "en"                                                                                  # an English item in a Spanish feed is detected as such
        p = s.get(ArticleProvenance, a1.id)
        assert (p.source_key, p.channel, p.http_status, p.licence, p.original_lang, p.source_lang) == ("es_test", "rss", 200, "Test licence", "es", "es")
        assert p.robots_state in ("allowed", "unavailable-4xx") and p.terms_url == "https://m.example/terms"
        assert p.content_hash == content_hash(a1.title, a1.feed_excerpt) == hashlib.sha256((a1.title + "\x1f" + (a1.feed_excerpt or "")).encode()).hexdigest()
        assert s.scalar(select(text("count(*)")).select_from(ArticleProvenance)) == 2          # every stored item has a provenance record


def test_inactive_wave2_language_is_not_fetched_until_activated(clean_db):
    with session() as s:
        _only(s, "ar_test", "ar")
    assert run_ingestion("test", fetcher=_fetcher(RSS_ES))["feeds"] == 0
    with session() as s:
        lang_gate.activate(s, "ar", "unit test")
    assert run_ingestion("test", fetcher=_fetcher(RSS_ES))["feeds"] == 1


def test_provenance_backfill_covers_existing_articles(clean_db):
    """Articles that predate provenance (stored before 5C-2d) are covered by the migration's backfill; the same statement is re-runnable here."""
    from gdi.models import Source
    with session() as s:
        src = s.scalar(select(Source).where(Source.key == "uk_des"))
        a = Article(canonical_url="https://old.example/1", source_id=src.id, guid="1", title="Old item", title_key="k", published_at=datetime(2026, 1, 1, tzinfo=timezone.utc), language="en")
        s.add(a)
        s.flush()
        s.execute(text("""insert into article_provenance (article_id, source_key, channel, robots_state, content_hash, original_lang, source_lang, fetched_at)
                          select a.id, x.key, x.access, 'unknown', encode(sha256(convert_to(a.title || E'\\x1f' || coalesce(a.feed_excerpt, ''), 'UTF8')), 'hex'), a.language, x.language, a.fetched_at
                          from articles a join sources x on x.id = a.source_id on conflict do nothing"""))
        p = s.get(ArticleProvenance, a.id)
        assert p.robots_state == "unknown" and p.content_hash == content_hash("Old item", None)
