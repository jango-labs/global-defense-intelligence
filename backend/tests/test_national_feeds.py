"""Phase 5C-2b: Brazil PNCP and Colombia SECOP II connectors against real trimmed API samples (tests/fixtures/5c2). No network."""
import json
from pathlib import Path

import pytest
from sqlalchemy import select, text

from gdi.db import session
from gdi.market import events
from gdi.market.feeds import national, ocds
from gdi.models import ProcurementEvent, Source

FX = Path(__file__).parent / "fixtures" / "5c2"


def sid(key):
    with session() as s:
        return s.scalar(select(Source.id).where(Source.key == key))


def test_brazil_contracts_are_confirmed_defence_buyer_and_threshold_applied():
    recs = json.loads((FX / "pncp_contracts.json").read_text())["data"]
    specs = [national.br_contract_to_spec(r, 1) for r in recs]
    kept = [x for x in specs if x]
    assert len(kept) >= 1 and len(kept) < len(recs)             # small contracts fall under the threshold
    for x in kept:
        f = x["fields"]
        assert x["status"] == "confirmed" and x["stage"] == "contract" and x["evidence"]["source_class"] == "government"
        assert f["currency"] == "BRL" and f["amount_original"] >= national.BR_MIN_BRL and f["language"] == "pt" and f["buyer_iso2"] == "BR"
        assert f["external_id"] and x["dedupe_key"] == f"pncp:contract:{f['external_id']}"
        assert f["title_original"] and f["supplier_name"] and f["url"].startswith("https://pncp.gov.br/")


def test_brazil_non_defence_buyer_and_unknown_cnpj_rejected():
    rec = json.loads((FX / "pncp_contracts.json").read_text())["data"][0]
    rec = json.loads(json.dumps(rec))
    rec["orgaoEntidade"] = {"cnpj": "92913318000181", "razaoSocial": "CONSELHO REGIONAL DE ADMINISTRACAO DO RIO GRANDE DO SUL"}
    rec["valorGlobal"] = 9e9
    assert national.br_contract_to_spec(rec, 1) is None


def test_brazil_tender_is_anticipated_never_confirmed():
    rec = {"orgaoEntidade": {"cnpj": "00394502000144", "razaoSocial": "COMANDO DA MARINHA"}, "valorTotalEstimado": 12_500_000.0, "dataPublicacaoPncp": "2026-11-10T09:00:00",
           "numeroControlePNCP": "00394502000144-1-000123/2026", "objetoCompra": "Aquisição de sonares para fragatas", "anoCompra": 2026, "sequencialCompra": 123,
           "dataEncerramentoProposta": "2026-12-01T10:00:00"}   # synthetic, shaped like the real tender sample
    x = national.br_tender_to_spec(rec, 1)
    assert x["status"] == "anticipated" and x["stage"] == "tender" and x["fields"]["deadline_at"].year == 2026
    assert national.br_tender_to_spec({**rec, "valorTotalEstimado": 1000.0}, 1) is None


def test_colombia_sector_defensa_excludes_police_and_small_contracts():
    recs = json.loads((FX / "secop_contracts.json").read_text())
    out = {r["nombre_entidad"]: national.co_contract_to_spec(r, 1) for r in recs}
    kept = {k: v for k, v in out.items() if v}
    assert kept and len(kept) < len(recs)
    assert not [k for k in out if "POLICIA" in k.upper() and out[k]]
    for v in kept.values():
        f = v["fields"]
        assert v["status"] == "confirmed" and f["currency"] == "COP" and f["buyer_iso2"] == "CO" and f["language"] == "es" and f["amount_original"] >= national.CO_MIN_COP
        assert f["defence_basis"] == "buyer"
    civil = {**recs[0], "sector": "salud"}
    assert national.co_contract_to_spec(civil, 1) is None


def test_store_is_idempotent_and_preserves_original_language(clean_db):
    recs = json.loads((FX / "pncp_contracts.json").read_text())["data"]
    s_id = sid("pncp_br")
    rows = [("contract", r) for r in recs]
    with session() as s:
        r1 = ocds.store(s, rows, national._mapper_br, s_id)
    with session() as s:
        r2 = ocds.store(s, rows, national._mapper_br, s_id)
        evs = s.scalars(select(ProcurementEvent)).all()
        assert r1["created"] >= 1 and r2["created"] == 0 and len(evs) == r1["created"]
        assert all(e.language == "pt" and e.currency == "BRL" and e.status == "confirmed" for e in evs)
        assert events.audit(s)["confirmed_without_official"] == 0
        assert s.scalar(text("select count(*) from procurement_evidence where is_official")) == len(evs)


def test_sources_registered_with_languages_and_tier(clean_db):
    with session() as s:
        rows = {r.key: r for r in s.scalars(select(Source).where(Source.key.in_(["pncp_br", "secop_co"])))}
    assert rows["pncp_br"].language == "pt" and rows["secop_co"].language == "es"
    assert all(r.reliability_tier == 1 and r.source_class == "government" and r.home_iso2 for r in rows.values())


def _client(handler):
    import httpx
    return httpx.Client(transport=httpx.MockTransport(handler), headers={"Accept": "application/json"})


def test_fetch_br_paginates_and_filters_by_official_cnpj():
    import httpx
    seen = []

    def h(req: httpx.Request):
        q = dict(req.url.params)
        seen.append((req.url.path, q.get("cnpjOrgao") or q.get("cnpj"), q.get("pagina"), q.get("codigoModalidadeContratacao")))
        page = int(q["pagina"])
        return httpx.Response(200, json={"data": [{"numeroControlePNCP": f"x{page}"}], "totalPaginas": 2 if "contratos" in req.url.path else 1})
    out = national.fetch_br(national.datetime(2026, 11, 1), national.datetime(2026, 11, 16), c=_client(h), sleep=lambda s: None)
    kinds = {k for k, _ in out}
    assert kinds == {"contract", "tender"}
    assert {c for _, c, _, _ in seen} == set(national.BR_DEFENCE)                   # only the three official defence CNPJs are ever queried
    assert any(pg == "2" for path, _c, pg, _m in seen if path == "/api/consulta/v1/contratos")  # paging followed


def test_fetch_br_failure_keeps_pages_already_read():
    import httpx
    n = {"i": 0}

    def h(req):
        n["i"] += 1
        return httpx.Response(200, json={"data": [{"k": n["i"]}], "totalPaginas": 1}) if n["i"] <= 2 else httpx.Response(500)
    with pytest.raises(ocds.Partial) as e:
        national.fetch_br(national.datetime(2026, 11, 1), national.datetime(2026, 11, 16), c=_client(h), sleep=lambda s: None)
    assert len(e.value.releases) == 2


def test_fetch_co_uses_sector_filter_and_window():
    import httpx
    got = {}

    def h(req):
        got.update(dict(req.url.params))
        return httpx.Response(200, json=[{"id_contrato": "a"}])
    out = national.fetch_co(national.datetime(2026, 11, 1), national.datetime(2026, 11, 16), c=_client(h), sleep=lambda s: None)
    assert out == [{"id_contrato": "a"}] and "sector = 'defensa'" in got["$where"] and "2026-11-01" in got["$where"]


def test_reseed_keeps_api_sources_enabled_and_link_only_disabled(clean_db):
    """Regression: re-seeding once disabled every 'api' source, so TED/UK/AU/SIPRI silently stopped ingesting ('skipped: source disabled')."""
    from gdi.seed import seed_sources
    with session() as s:
        seed_sources(s)
        seed_sources(s)
    with session() as s:
        en = {r.key: r.enabled for r in s.scalars(select(Source))}
    assert all(en[k] for k in ("ted", "uk_fts", "austender", "sipri_milex", "pncp_br", "secop_co", "uk_des", "be_defence"))
    assert not en["canadabuys"] and not en["janes"] and not en["sa_gami"]       # link-only and explicitly disabled stay off


def test_colombia_civil_bodies_inside_sector_defensa_are_excluded():
    base = {"sector": "defensa", "id_contrato": "CO1.PCCNTR.1", "fecha_de_firma": "2026-11-05T00:00:00.000", "valor_del_contrato": "9000000000", "objeto_del_contrato": "x"}
    for civil in ("UNP", "DILOF", "REGIONAL DE ASEGURAMIENTO EN SALUD N 1", "INSTITUTO DE CASAS FISCALES DE EJERCITO", "HOSPITAL MILITAR CENTRAL", "DIRECCION DE SANIDAD DE LA POLICIA NACIONAL"):
        assert national.co_contract_to_spec({**base, "nombre_entidad": civil}, 1) is None, civil
    for mil in ("ARMADA NACIONAL BASE NAVAL No. 6 ARC BOGOTA", "FUERZA AEROESPACIAL COLOMBIANA", "EJERCITO NACIONAL - BATALLON DE INGENIEROS", "MINISTERIO DE DEFENSA NACIONAL"):
        assert national.co_contract_to_spec({**base, "nombre_entidad": mil}, 1), mil


def test_204_no_results_is_an_empty_page_not_an_error():
    import httpx
    from gdi.market.feeds import common
    assert common.get_json(_client(lambda r: httpx.Response(204)), "https://x.test/a") == {}


def test_run_all_does_not_mark_skipped_feeds_done(clean_db, monkeypatch):
    """A feed skipped because its source was disabled must be retried at the next cycle, not blocked for six hours."""
    from gdi.market import feeds
    monkeypatch.setattr(feeds, "_mark", lambda s, key, detail: marked.append(key))
    marked: list[str] = []
    from gdi.market.feeds import national as n, ocds as o, sipri as sp, ted as t
    for mod, names in ((t, ["run"]), (o, ["run_uk", "run_au"]), (sp, ["run"]), (n, ["run_br", "run_co"])):
        for name in names:
            monkeypatch.setattr(mod, name, lambda *a, **k: {"skipped": "source disabled"})
    feeds.run_all(force=True)
    assert marked == []
