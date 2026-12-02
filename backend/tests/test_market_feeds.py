"""Phase 5B: defence-relevance rules, TED / OCDS mapping, event upsert rules, SIPRI parsing, market APIs. Real trimmed feed samples in tests/fixtures;
synthetic records (marked) cover shapes the samples lack. No network."""
import io
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from gdi.api import main as api_main
from gdi.db import session
from gdi.market import defence, events
from gdi.market.feeds import ocds, sipri, ted
from gdi.models import BudgetFigure, ProcurementEvent, ProcurementEvidence, Source

FIX = Path(__file__).parent / "fixtures"
IS = {"ITA": "IT", "ESP": "ES", "EST": "EE", "DEU": "DE", "NLD": "NL", "PRT": "PT", "CYP": "CY", "POL": "PL"}


@pytest.fixture()
def db(clean_db):
    yield


def sid(key):
    with session() as s:
        return s.scalar(select(Source.id).where(Source.key == key))


# ---------------- defence relevance ----------------
@pytest.mark.parametrize("buyer,cpv,expect", [
    ("Ministerie van Defensie", ["35500000"], "buyer+cpv"),
    ("Bundesamt für Ausrüstung, Informationstechnik und Nutzung der Bundeswehr", ["35331500"], "buyer+cpv"),
    ("Riigi Kaitseinvesteeringute Keskus", ["15000000"], "buyer"),
    ("Ministry of Defence", ["50630000"], "buyer+cpv"),
    ("Jefatura de Asuntos Económicos del Mando de Apoyo Logístico", ["50630000"], "cpv"),
    ("Heeresinstandsetzungslogistik GmbH", ["50630000"], "buyer+cpv"),
    ("Stadt Wunstorf", ["35811100"], None),                    # fire-brigade uniforms: CPV 35 but civil
    ("Gemeinde Lotte", ["35000000", "34144210"], None),
    ("SDIS76 - Service Départemental d'Incendie et de Secours", ["35111000"], None),
    ("Cyprus Police", ["35331500"], None),                       # police ammunition is not defence
    ("AgdA - Águas Públicas do Alentejo, SA", ["35711000"], None),  # water utility using a 'military electronics' CPV
    ("Salvation Army", ["15000000"], None),
    ("Department of Veterans' Affairs", [], None),
    ("Lohjan kaupunki", ["35000000"], None),
    ("Skarb Państwa - Jednostka Wojskowa Nr 2305", ["50630000"], "buyer+cpv"),
    ("Unitatea Militara 0251 Bucuresti", ["34100000"], "buyer"),
    ("MARINE/DCSSF/DSSF/Brest", ["24962000"], "buyer"),
    ("Ministério da Defesa Nacional - Marinha", ["35520000"], "buyer+cpv"),
    ("Polizei Berlin", ["35613000"], None),                      # police drones use a military-UAV CPV
    ("Komenda Wojewódzka Państwowej Straży Pożarnej w Poznaniu", ["32230000"], None),
    ("The General Secretariat of the Council of the European Union", ["35000000"], None),
    ("GEOMAR Helmholtz-Zentrum für Ozeanforschung Kiel", ["35613000"], None),
    ("Totalförsvarets Forskningsinstitut, Foi", ["35613000"], "cpv"),
    ("Hospodářská komora hlavního města Prahy", ["35613000"], None),
    ("European Space Agency", ["35620000"], None),
])
def test_defence_rule(buyer, cpv, expect):
    assert defence.classify(buyer, cpv) == expect


# ---------------- TED ----------------
def test_ted_fixture_only_keeps_defence_and_maps_status(db):
    hits = json.loads((FIX / "ted_hits.json").read_text())
    specs = [x for x in (ted.notice_to_spec(n, IS, 1) for n in hits) if x]
    names = {x["fields"]["buyer_name"] for x in specs}
    assert any("Kaitse" in n for n in names) and any("Jefatura" in n for n in names)
    assert not any(k in n for n in names for k in ("Stadt", "Ville", "kaupunki", "Policia", "Polícia", "Αστυνομία", "SDIS", "AgdA"))
    for x in specs:
        assert (x["stage"], x["status"]) in {("tender", "anticipated"), ("contract", "confirmed"), ("requirement", "anticipated")}
        assert x["evidence"]["source_class"] == "government" and x["fields"]["url"].startswith("https://ted.europa.eu/")


def _ted(**kw):
    n = {"publication-number": "999001-2026", "notice-type": "can-standard", "publication-date": "2026-11-03+01:00", "buyer-name": {"nld": ["Ministerie van Defensie"]},   # SYNTHETIC
         "buyer-country": ["NLD"], "winner-name": {"nld": ["Damen", "Damen"]}, "winner-country": ["NLD"], "total-value": 76000000.0, "total-value-cur": ["EUR"],
         "classification-cpv": ["35500000", "35500000"], "notice-title": {"nld": "Nederland – Schepen – Levering LAC", "eng": "Netherlands – Ships – Delivery of LAC"}, "procedure-type": "open"}
    n.update(kw)
    return n


def test_ted_award_vs_tender_status_and_fields():
    a = ted.notice_to_spec(_ted(), IS, 7)
    assert (a["stage"], a["status"]) == ("contract", "confirmed")
    f = a["fields"]
    assert f["buyer_iso2"] == "NL" and f["language"] == "nl" and f["title_en"].startswith("Netherlands") and f["title_original"].startswith("Nederland")
    assert f["amount_original"] == 76000000.0 and f["currency"] == "EUR" and f["supplier_name"] == "Damen" and f["defence_basis"] == "buyer+cpv"
    t = ted.notice_to_spec(_ted(**{"notice-type": "cn-standard", "deadline-receipt-tender-date-lot": ["2026-12-01+01:00", "2026-11-25+01:00"], "total-value": None}), IS, 7)
    assert (t["stage"], t["status"]) == ("tender", "anticipated")                      # a tender is never 'confirmed'
    assert t["fields"]["deadline_at"].day == 25 and t["fields"]["amount_original"] is None and t["fields"]["currency"] is None
    assert ted.notice_to_spec(_ted(**{"notice-type": "mod-standard"}), IS, 7) is None  # unsupported type
    assert ted.notice_to_spec(_ted(**{"buyer-name": {"deu": ["Gemeinde Lotte"]}, "classification-cpv": ["35000000"]}), IS, 7) is None


def test_ted_store_is_idempotent_and_upgrade_needs_evidence(db):
    with session() as s:
        s.add(Source(key="ted-test", name="t", kind="official", homepage="x", access="api"))
    t = sid("ted")
    cn = _ted(**{"notice-type": "cn-standard", "publication-number": "999002-2026"})
    can = _ted(**{"publication-number": "999002-2026"})
    with session() as s:
        assert ted.store(s, [cn], t)["created"] == 1
        assert ted.store(s, [cn], t)["created"] == 0 and ted.store(s, [cn], t)["updated"] == 0
        e = s.scalar(select(ProcurementEvent).where(ProcurementEvent.external_id == "999002-2026"))
        assert e.status == "anticipated"
        # the same publication number arriving as an award notice raises the status only by attaching official evidence
        assert ted.store(s, [can], t)["updated"] == 1
        s.refresh(e)
        assert e.status == "confirmed"
        assert s.scalar(select(func.count()).select_from(ProcurementEvidence).where(ProcurementEvidence.event_id == e.id)) == 2
        assert events.audit(s)["confirmed_without_official"] == 0
        # a re-fetch of the older tender never downgrades it
        ted.store(s, [cn], t)
        s.refresh(e)
        assert e.status == "confirmed"


def test_upsert_caps_status_at_evidence_class(db):
    with session() as s:
        e, how = events.upsert_event(s, dedupe_key="k1", stage="contract", status="confirmed", evidence={"source_class": "media", "sentence": "x"},
                                     title_original="A", announced_at=datetime.now(timezone.utc), kind="procurement")
        assert how == "created" and e.status == "reported"
        e2, _ = events.upsert_event(s, dedupe_key="k2", stage="contract", status="confirmed", evidence={"source_class": "company", "sentence": "x"},
                                    title_original="B", announced_at=datetime.now(timezone.utc), kind="procurement")
        assert e2.status == "announced"
        e3, _ = events.upsert_event(s, dedupe_key="k3", stage="tender", status="confirmed", evidence={"source_class": "government", "sentence": "x"},
                                    title_original="C", announced_at=datetime.now(timezone.utc), kind="procurement")
        assert e3.status == "anticipated"


# ---------------- OCDS (UK Find a Tender, AusTender) ----------------
def test_uk_fixture():
    rel = json.loads((FIX / "ocds_samples.json").read_text())["uk"][0]
    x = ocds.uk_release_to_spec(rel, 3)
    f = x["fields"]
    assert (x["stage"], x["status"]) == ("contract", "confirmed") and f["buyer_iso2"] == "GB" and f["currency"] == "GBP"
    assert "Ministry of Defence" in f["buyer_name"] and f["supplier_name"] and f["url"].startswith("https://www.find-tender.service.gov.uk/Notice/")
    rel2 = dict(rel, buyer={"name": "Leeds City Council"}, tender=dict(rel["tender"], classification={"scheme": "CPV", "id": "45000000"}))
    assert ocds.uk_release_to_spec(rel2, 3) is None


def test_austender_fixture_and_threshold():
    rels = json.loads((FIX / "ocds_samples.json").read_text())["au"]
    specs = [ocds.au_release_to_spec(r, 4) for r in rels]
    assert all(x and x["fields"]["currency"] == "AUD" and x["fields"]["buyer_iso2"] == "AU" and x["status"] == "confirmed" for x in specs)
    small = json.loads(json.dumps(rels[0]))
    small["contracts"][0]["value"]["amount"] = "999999.00"
    assert ocds.au_release_to_spec(small, 4) is None
    civil = json.loads(json.dumps(rels[0]))
    for p in civil["parties"]:
        if "procuringEntity" in p.get("roles", []):
            p["name"] = "Department of Veterans' Affairs"
    assert ocds.au_release_to_spec(civil, 4) is None


# ---------------- SIPRI ----------------
def _xlsx(sheets: dict[str, list[list]]) -> bytes:
    strings: list[str] = []

    def si(v):
        if v not in strings:
            strings.append(v)
        return strings.index(v)
    sheet_xml, wb_sheets, rels = [], [], []
    for n, (name, rows) in enumerate(sheets.items(), 1):
        out = []
        for r, row in enumerate(rows, 1):
            cells = []
            for c, v in enumerate(row):
                if v is None:
                    continue
                ref = "ABCDEFGH"[c] + str(r)
                cells.append(f'<c r="{ref}" t="s"><v>{si(v)}</v></c>' if isinstance(v, str) else f'<c r="{ref}"><v>{v}</v></c>')
            out.append(f'<row r="{r}">{"".join(cells)}</row>')
        sheet_xml.append(f'<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>{"".join(out)}</sheetData></worksheet>')
        wb_sheets.append(f'<sheet name="{name}" sheetId="{n}" r:id="rId{n}"/>')
        rels.append(f'<Relationship Id="rId{n}" Target="worksheets/sheet{n}.xml"/>')
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>' + "".join(wb_sheets) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", "<Relationships>" + "".join(rels) + "</Relationships>")
        z.writestr("xl/sharedStrings.xml", '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">' + "".join(f"<si><t>{x}</t></si>" for x in strings) + "</sst>")
        for n, x in enumerate(sheet_xml, 1):
            z.writestr(f"xl/worksheets/sheet{n}.xml", x)
    return buf.getvalue()


def test_sipri_parse_and_store(db):
    hdr = ["Country", 2022.0, 2023.0, 2024.0, 2025.0, 2026.0, 2027.0]
    rows = [["note row"], hdr, ["Poland", 100.5, 200.5, 300.5, "...", 400.5, 500.5], ["Türkiye", 10.0, 11.0, 12.0, 13.0, 14.0, 15.0], ["Atlantis", 1.0, 2.0, 3.0, 4.0, 5.0, 6.0],
            ["USSR", 1.0, 1.0, 1.0, 1.0, 1.0, 1.0], ["Europe", None, None, None, None, None, None]]
    data = _xlsx({"Constant (2024) US$": rows, "Current US$": rows, "Share of GDP": [hdr, ["Poland", 0.0325, 0.0375, 0.045, 0.05, 0.05, 0.05]]})
    sheets = sipri.read_sheets(data)
    assert set(sheets) == {"Constant (2024) US$", "Current US$", "Share of GDP"}
    with session() as s:
        s.add(Source(key="sipri_x", name="x", kind="analysis", homepage="x", access="api"))
    with session() as s:
        r = sipri.store(s, sheets, sid("sipri_milex"))
        assert r["countries"] == 2 and "Atlantis" in r["unmatched"] and "USSR" in r["unmatched"]   # unknown / defunct names are reported, never guessed
        pl = {(b.metric, b.year): b.value for b in s.scalars(select(BudgetFigure).where(BudgetFigure.iso2 == "PL"))}
        assert pl[("milex_constant_usd", 2023)] == 200.5 and ("milex_constant_usd", 2025) not in pl     # "..." skipped
        assert pl[("milex_gdp_share", 2024)] == pytest.approx(4.5)                                       # fraction -> percent
        assert s.scalar(select(func.count()).select_from(BudgetFigure).where(BudgetFigure.iso2 == "TR")) > 0
        r2 = sipri.store(s, sheets, sid("sipri_milex"))
        assert s.scalar(select(func.count()).select_from(BudgetFigure)) == r["figures"] == r2["figures"]  # idempotent upsert


def test_sipri_find_link():
    assert sipri.find_xlsx_url('<a href="//www.sipri.org/sites/default/files/SIPRI-Milex-data-1949-2025_v1.2.xlsx">x</a>') == "https://www.sipri.org/sites/default/files/SIPRI-Milex-data-1949-2025_v1.2.xlsx"
    assert sipri.find_xlsx_url("<a href='nothing'>") is None


# ---------------- API ----------------
def test_market_overview_and_country(db):
    now = datetime.now(timezone.utc)
    with session() as s:
        s.add(Source(key="sipri_y", name="y", kind="analysis", homepage="x", access="api"))
        tid = s.scalar(select(Source.id).where(Source.key == "ted"))
        events.upsert_event(s, dedupe_key="a", stage="contract", status="confirmed", evidence={"source_class": "government", "source_id": tid, "sentence": "s"},
                            title_original="Award", announced_at=now, kind="procurement", buyer_iso2="NL", source_id=tid, supplier_name="Damen", amount_original=5.0, currency="EUR")
        events.upsert_event(s, dedupe_key="b", stage="tender", status="anticipated", evidence={"source_class": "government", "source_id": tid, "sentence": "s"},
                            title_original="Tender", announced_at=now, kind="procurement", buyer_iso2="NL", source_id=tid)
        s.add(BudgetFigure(iso2="NL", year=2024, metric="milex_constant_usd", value=1000.0, unit="US$ million", basis="b", source_id=sid("sipri_milex")))
    c = TestClient(api_main.app)
    api_main.cache._d.clear()
    o = c.get("/api/market/overview").json()
    assert o["total_events"] == 2 and o["countries_with_official_records"] == 1 and o["budget_countries"] == 1
    assert o["countries"][0]["iso2"] == "NL" and o["countries"][0]["confirmed"] == 1 and o["countries"][0]["anticipated"] == 1
    assert {x["key"] for x in o["sources"]} >= {"ted", "canadabuys"}
    nl = c.get("/api/market/countries/nl").json()
    assert nl["total"] == 2 and nl["by_status"] == {"confirmed": 1, "anticipated": 1} and nl["top_suppliers"][0]["name"] == "Damen"
    assert nl["budget"]["milex_constant_usd"]["points"] == [{"year": 2024, "value": 1000.0}] and nl["budget_attribution"]
    zz = c.get("/api/market/countries/fr").json()
    assert zz["total"] == 0 and zz["coverage"].startswith("none")
    assert c.get("/api/market/countries/ZZ").status_code == 404


def test_new_alert_ignores_old_backfilled_notices(db):
    from gdi.market import watch
    from gdi.models import AlertRule, Watchlist, WatchItem
    with session() as s:
        wl = Watchlist(name="nl")
        s.add(wl)
        s.flush()
        wl.items.append(WatchItem(target_type="country", target_ref="NL"))
        wl.rule = AlertRule(triggers=["new"], include_articles=False)
        s.flush()
        watch.evaluate_rule(s, wl.rule)
        old = datetime(2026, 1, 1, tzinfo=timezone.utc)
        events.upsert_event(s, dedupe_key="old", stage="contract", status="confirmed", evidence={"source_class": "government", "sentence": "s"},
                            title_original="Old award", announced_at=old, kind="procurement", buyer_iso2="NL")
        events.upsert_event(s, dedupe_key="new", stage="contract", status="confirmed", evidence={"source_class": "government", "sentence": "s"},
                            title_original="New award", announced_at=datetime.now(timezone.utc), kind="procurement", buyer_iso2="NL")
        assert watch.evaluate_rule(s, wl.rule)["created"] == 1


def test_paged_fetch_keeps_partial_results(monkeypatch):
    pages = [{"releases": [{"id": "1"}], "links": {"next": "http://x/2"}}, None]

    def fake(c, url, params=None, json=None, retries=3, sleep=None):
        p = pages.pop(0)
        if p is None:
            raise RuntimeError("503 from server")
        return p
    monkeypatch.setattr(ocds.common, "get_json", fake)
    with pytest.raises(ocds.Partial) as ei:
        ocds._pages(object(), "http://x/1", None, max_pages=5, sleep=lambda *_: None)
    assert ei.value.releases == [{"id": "1"}]


def test_reclassify_is_soft_dry_run_first_and_keeps_history(db):
    from gdi.market import feeds
    with session() as s:
        tid = s.scalar(select(Source.id).where(Source.key == "ted"))
        for k, buyer, cpv in [("r1", "Ministerie van Defensie", ["35500000"]), ("r2", "GEOMAR Helmholtz-Zentrum", ["35613000"])]:
            events.upsert_event(s, dedupe_key=k, stage="tender", status="anticipated", evidence={"source_class": "government", "sentence": "s"}, title_original=k,
                                announced_at=datetime.now(timezone.utc), kind="procurement", source_id=tid, buyer_name=buyer, classification_codes=cpv, defence_basis="cpv")
        dry = feeds.reclassify(s)  # default is a dry run
        assert dry["dry_run"] and dry["would_exclude"] == 1 and dry["would_relabel"] == 1
        assert s.scalar(select(func.count()).select_from(ProcurementEvent).where(ProcurementEvent.relevance_state == "excluded")) == 0
        r = feeds.reclassify(s, dry_run=False)
        assert r["excluded"] == 1 and r["relabelled"] == 1
        ev = s.scalar(select(ProcurementEvent).where(ProcurementEvent.dedupe_key == "r2"))
        assert ev is not None and ev.relevance_state == "excluded"  # never deleted
        n_hist = s.scalar(text("select count(*) from procurement_relevance_history where event_id = :i and to_state = 'excluded'"), {"i": ev.id})
        assert n_hist == 1
        assert s.scalar(text("select count(*) from procurement_evidence where event_id = :i"), {"i": ev.id}) >= 1  # evidence preserved
        ev.buyer_name = "Ministry of Defence"  # a corrected rule/buyer re-activates it, again with history
        s.flush()
        back = feeds.reclassify(s, dry_run=False)
        s.refresh(ev)
        assert back["reactivated"] == 1 and ev.relevance_state == "active"
