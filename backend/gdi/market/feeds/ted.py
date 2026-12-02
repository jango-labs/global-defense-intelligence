"""EU Tenders Electronic Daily (TED) search API v3: official EU/EEA public-procurement notices (no key, documented public API).

Query: military/defence CPV groups, then the defence-relevance rule (`market/defence.py`) decides what is kept. Notice types map to the
evidence ladder: contract notice (cn-*) and prior information notice (pin-*) are 'anticipated' (a tender, not an award); contract award
notice (can-*) is 'confirmed' (an official record of the award). Titles are kept in the buyer's language; TED's own English title is
stored as title_en (it is published by TED, not machine-translated by GDI)."""
import logging
import time
from datetime import date, timedelta

from sqlalchemy.orm import Session

from ...db import session
from .. import defence, events
from . import common

API = "https://api.ted.europa.eu/v3/notices/search"
FIELDS = ["publication-number", "notice-type", "notice-title", "buyer-name", "buyer-country", "publication-date", "classification-cpv", "total-value",
          "total-value-cur", "winner-name", "winner-country", "deadline-receipt-tender-date-lot", "procedure-type", "procedure-identifier", "links"]
QUERY = "(classification-cpv=35* OR classification-cpv=50630* OR classification-cpv=7522*) AND publication-date>={a} AND publication-date<={b}"
LANG3 = {"bul": "bg", "spa": "es", "ces": "cs", "dan": "da", "deu": "de", "est": "et", "ell": "el", "eng": "en", "fra": "fr", "gle": "ga", "hrv": "hr",
         "ita": "it", "lav": "lv", "lit": "lt", "hun": "hu", "mlt": "mt", "nld": "nl", "pol": "pl", "por": "pt", "ron": "ro", "slk": "sk", "slv": "sl",
         "fin": "fi", "swe": "sv"}
STAGE = {"cn": ("tender", "anticipated"), "pin": ("requirement", "anticipated"), "can": ("contract", "confirmed")}
log = logging.getLogger("gdi.market.ted")


def _first(v):
    return v[0] if isinstance(v, list) and v else (v if not isinstance(v, list) else None)


def notice_to_spec(n: dict, iso3: dict[str, str], source_id: int) -> dict | None:
    """Map one TED search hit to event fields; None when it is not a defence notice or not a supported notice type."""
    pn = n.get("publication-number")
    ntype = (n.get("notice-type") or "").split("-")[0]
    if not pn or ntype not in STAGE:
        return None
    buyer_names = n.get("buyer-name") or {}
    blang = next(iter(buyer_names), None)
    buyer = (buyer_names.get(blang) or [None])[0] if blang else None
    cpvs = sorted({c for c in (n.get("classification-cpv") or [])})
    basis = defence.classify(buyer, cpvs)
    if not basis:
        return None
    stage, status = STAGE[ntype]
    titles = n.get("notice-title") or {}
    original = titles.get(blang) or next(iter(titles.values()), None) or f"TED notice {pn}"
    winners = n.get("winner-name") or {}
    wl = next(iter(winners), None)
    supplier = ", ".join(dict.fromkeys(winners.get(wl) or [])) if wl else None
    cur = _first(n.get("total-value-cur"))
    val = n.get("total-value")
    val = _first(val) if isinstance(val, list) else val
    deadlines = [d for d in (common.parse_date(x) for x in (n.get("deadline-receipt-tender-date-lot") or [])) if d]
    html = ((n.get("links") or {}).get("html") or {}).get("ENG") or f"https://ted.europa.eu/en/notice/-/detail/{pn}"
    pub = common.parse_date(n.get("publication-date"))
    if pub is None:
        return None
    lang = LANG3.get(blang or "", None)
    fields = dict(kind="procurement", buyer_iso2=iso3.get(_first(n.get("buyer-country")) or ""), supplier_iso2=iso3.get(_first(n.get("winner-country")) or ""),
                  title_original=original, title_en=titles.get("eng") if lang != "en" else None, language=lang, buyer_name=buyer, supplier_name=supplier,
                  amount_original=float(val) if isinstance(val, (int, float)) else None, currency=cur if isinstance(val, (int, float)) and cur else None,
                  amount_text=f"{val:,.2f} {cur}" if isinstance(val, (int, float)) and cur else None, deadline_at=deadlines and min(deadlines) or None,
                  classification_codes=cpvs, procedure=(n.get("procedure-type") or None), announced_at=pub, event_date=pub, source_id=source_id, url=html,
                  external_id=pn, procedure_ref=_first(n.get("procedure-identifier")), defence_basis=basis, confidence={"buyer+cpv": 0.9, "buyer": 0.8, "cpv": 0.6}[basis], licence="TED / EU Publications Office", technology_tags=[])
    return {"dedupe_key": f"ted:{pn}", "stage": stage, "status": status, "fields": fields,
            "evidence": dict(source_id=source_id, source_class="government", sentence=original[:600], document_ref=html, language=lang)}


def fetch(since: date, until: date, *, max_pages: int = 30, c=None, sleep=time.sleep) -> list[dict]:
    own = c is None
    c = c or common.client()
    out: list[dict] = []
    try:
        for page in range(1, max_pages + 1):
            body = {"query": QUERY.format(a=since.strftime("%Y%m%d"), b=until.strftime("%Y%m%d")), "fields": FIELDS, "limit": 100, "page": page}
            d = common.get_json(c, API, json=body, sleep=sleep)
            hits = d.get("notices") or []
            out += hits
            if len(hits) < 100:
                break
            sleep(1.0)
    finally:
        if own:
            c.close()
    return out


def store(s: Session, hits: list[dict], source_id: int) -> dict:
    iso3 = common.iso3_map(s)
    res = {"seen": len(hits), "defence": 0, "created": 0, "updated": 0}
    for n in hits:
        spec = notice_to_spec(n, iso3, source_id)
        if not spec:
            continue
        res["defence"] += 1
        f = spec["fields"]
        f["procedure"] = (f.get("procedure") or None) and str(f["procedure"])[:60]
        try:
            with s.begin_nested():  # one malformed record never discards the rest of the batch
                _, how = events.upsert_event(s, dedupe_key=spec["dedupe_key"], stage=spec["stage"], status=spec["status"], evidence=spec["evidence"], **f)
        except Exception as e:  # noqa: BLE001
            res["errors"] = res.get("errors", 0) + 1
            res["last_error"] = f"{type(e).__name__}: {str(e)[:120]}"
            continue
        if how in ("created", "updated"):
            res[how] += 1
    return res


def run(days: int = 4) -> dict:
    with session() as s:
        sid = common.source_id(s, "ted")
    if not sid:
        return {"skipped": "source disabled"}
    until = date.today()
    try:
        hits = fetch(until - timedelta(days=days), until)
    except Exception as e:  # noqa: BLE001
        with session() as s:
            common.record_error(s, "ted", f"{type(e).__name__}: {str(e)[:200]}")
        return {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    with session() as s:
        return store(s, hits, sid)
