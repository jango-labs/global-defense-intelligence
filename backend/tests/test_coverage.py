"""Phase 5C-1: source registry rules for official ministries, and the coverage / freshness API."""
from datetime import datetime, timedelta, timezone

import yaml
from fastapi.testclient import TestClient
from sqlalchemy import select

from gdi.api import main as api_main
from gdi.api.coverage import FRESH_DAYS, source_states
from gdi.ingest import lang_gate
from gdi.db import session
from gdi.models import Source, SourceFeed
from pathlib import Path

REG = yaml.safe_load((Path(__file__).parent.parent / "gdi" / "sources.yaml").read_text())["sources"]


def test_registry_rules_for_official_sources():
    """Every official source names the country it speaks for, and nothing automated is configured for a link-only source."""
    keys = [x["key"] for x in REG]
    assert len(keys) == len(set(keys))
    for x in REG:
        if x["kind"] == "official" and x["access"] != "api" and x["key"] not in {"nato", "eda", "eu_defis"}:   # intergovernmental bodies have no single home country
            assert x.get("home"), x["key"]
        if x["access"] == "link-only":
            assert not x.get("feeds"), x["key"]
        if x["access"] == "rss":
            assert x["feeds"] and all(f.startswith("https://") for f in x["feeds"]), x["key"]
        if x.get("language") and x["language"] != "en":
            assert len(x["language"]) <= 5
    # 5C-1 additions are in the registry with their languages preserved
    new = {x["key"]: x for x in REG if x["key"] in {"br_defesa", "hu_honvedelem", "id_kemhan", "ec_defensa", "sg_mindef", "gh_mod", "ke_mod", "uk_des", "uk_dstl", "uk_dio"}}
    assert len(new) == 10 and new["br_defesa"]["language"] == "pt" and new["hu_honvedelem"]["language"] == "hu"
    assert {x["home"] for x in new.values()} >= {"BR", "HU", "ID", "EC", "SG", "GH", "KE", "GB"}


def _feed(s, key, *, newest, fails=0, ok=True):
    src = s.scalar(select(Source).where(Source.key == key))
    src.enabled = True
    f = SourceFeed(source_id=src.id, url=f"https://example.test/{key}", enabled=True, consecutive_failures=fails, newest_item_at=newest,
                   last_success_at=datetime.now(timezone.utc) if ok else None)
    s.add(f)


def test_freshness_states_and_country_coverage(clean_db):
    now = datetime.now(timezone.utc)
    with session() as s:
        _feed(s, "br_defesa", newest=now - timedelta(days=2))                        # fresh
        _feed(s, "id_kemhan", newest=now - timedelta(days=FRESH_DAYS + 5))           # answering but quiet
        _feed(s, "gh_mod", newest=now, fails=3)                                      # failing
        _feed(s, "ke_mod", newest=None, ok=False)                                    # never succeeded
    with session() as s:      # Indonesian is a wave-2 language: inactive until evaluated, so it is not counted as coverage
        assert {r["key"]: r for r in source_states(s)}["id_kemhan"]["state"] == "inactive"
        lang_gate.activate(s, "id", "test activation")
    with session() as s:
        st = {r["key"]: r for r in source_states(s)}
    assert st["br_defesa"]["state"] == "fresh" and st["id_kemhan"]["state"] == "quiet"
    assert st["gh_mod"]["state"] == "failing" and st["ke_mod"]["state"] == "unknown"
    assert st["canadabuys"]["state"] == "link-only"        # never fetched, listed as a gap
    assert st["sipri_milex"]["countries"] == []           # statistics are not a per-country news/procurement source
    c = TestClient(api_main.app)
    api_main.cache._d.clear()
    cov = c.get("/api/coverage").json()
    assert cov["states"]["br_defesa"] == "fresh" and cov["by_state"]["failing"] == 1 and cov["by_state"]["link-only"] >= 1
    by = {d["iso2"]: d for d in cov["countries"]}
    assert by["BR"]["fresh"] == 1 and by["ID"]["fresh"] == 0 and by["ID"]["sources"] == 1
    assert "CA" not in by                                   # Canada is link-only: a gap, not coverage
    assert cov["countries_total"] > 200 and 0 <= cov["us_share_of_automated_sources"] <= 1
    # an uncovered country says so; a covered one lists its sources
    api_main.cache._d.clear()
    assert c.get("/api/market/countries/mx").json()["source_coverage"] == []
    assert [x["kind"] for x in c.get("/api/market/countries/fr").json()["source_coverage"]] == ["journalism"]    # regional press is listed, but is not an official source
    br = c.get("/api/market/countries/br").json()["source_coverage"]
    byk = {x["key"]: x for x in br}
    assert set(byk) == {"br_defesa", "pncp_br"} and byk["br_defesa"]["language"] == "pt" and byk["br_defesa"]["state"] == "fresh"   # pncp_br (5C-2b) has no events here: state unknown


def test_inactive_sources_are_listed_but_not_counted(clean_db):
    from gdi.api.coverage import source_states
    with session() as s:
        st = {r["key"]: r for r in source_states(s)}
    assert st["sa_gami"]["state"] == "inactive"
    c = TestClient(api_main.app)
    api_main.cache._d.clear()
    d = c.get("/api/coverage").json()
    assert d["states"]["sa_gami"] == "inactive" and "ar" not in d["languages"] and all(x["iso2"] != "SA" for x in d["countries"])
