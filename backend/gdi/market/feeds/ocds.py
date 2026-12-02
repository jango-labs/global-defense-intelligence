"""Open Contracting (OCDS) feeds: UK Find a Tender (award notices) and AusTender (contract notices). Documented public APIs, no key.

OCDS releases carry the buyer, suppliers, values with currency, CPV/UNSPSC codes and tags. Mapping to the evidence ladder:
award/contract tags -> contract stage, 'confirmed' (official notice of the award); tender/planning tags -> 'anticipated'."""
import re
import time
from datetime import date, datetime, timedelta, timezone

from sqlalchemy.orm import Session

from ...db import session
from .. import defence, events
from . import common

UK_API = "https://www.find-tender.service.gov.uk/api/1.0/ocdsReleasePackages"
AU_API = "https://api.tenders.gov.au/ocds/findByDates/contractPublished/{a}/{b}"
AU_MIN_AUD = 1_000_000.0


def _num(v) -> float | None:
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _value(rel: dict) -> tuple[float | None, str | None]:
    cands = []
    for a in rel.get("awards") or []:
        cands.append(a.get("value"))
    for c in rel.get("contracts") or []:
        cands.append(c.get("value"))
    cands.append((rel.get("tender") or {}).get("value"))
    for v in cands:
        if isinstance(v, dict) and _num(v.get("amount")) is not None and v.get("currency"):
            return _num(v["amount"]), str(v["currency"]).upper()
    return None, None


def _cpvs(rel: dict) -> list[str]:
    t = rel.get("tender") or {}
    out = []
    if (t.get("classification") or {}).get("scheme") == "CPV":
        out.append(str(t["classification"].get("id")))
    for it in t.get("items") or []:
        c = it.get("classification") or {}
        if c.get("scheme") == "CPV":
            out.append(str(c.get("id")))
    for lot in t.get("lots") or []:
        for it in lot.get("items") or []:
            c = it.get("classification") or {}
            if c.get("scheme") == "CPV":
                out.append(str(c.get("id")))
    return sorted(set(out))


def _party(rel: dict, role: str) -> dict | None:
    for p in rel.get("parties") or []:
        if role in (p.get("roles") or []):
            return p
    return None


def _suppliers(rel: dict) -> str | None:
    names = []
    for a in rel.get("awards") or []:
        names += [x.get("name") for x in a.get("suppliers") or [] if x.get("name")]
    if not names:
        p = [x.get("name") for x in rel.get("parties") or [] if "supplier" in (x.get("roles") or []) and x.get("name")]
        names = p
    return ", ".join(dict.fromkeys(names)) or None


def uk_release_to_spec(rel: dict, source_id: int) -> dict | None:
    b = (rel.get("buyer") or {}).get("name") or (_party(rel, "buyer") or {}).get("name")
    cpvs = _cpvs(rel)
    basis = defence.classify(b, cpvs)
    if not basis:
        return None
    tags = rel.get("tag") or []
    awarded = any(t in tags for t in ("award", "contract", "awardUpdate", "contractUpdate"))
    stage, status = ("contract", "confirmed") if awarded else ("tender", "anticipated")
    t = rel.get("tender") or {}
    title = t.get("title") or ((rel.get("awards") or [{}])[0].get("title")) or f"Notice {rel.get('id')}"
    amount, cur = _value(rel)
    date_ = common.parse_date(rel.get("date"))
    if date_ is None:
        return None
    nid = rel.get("id") or rel.get("ocid")
    url = f"https://www.find-tender.service.gov.uk/Notice/{str(nid).split('-')[0]}-{str(nid).split('-')[1]}" if nid and "-" in str(nid) else "https://www.find-tender.service.gov.uk"
    lang = (rel.get("language") or "en").lower()[:2]
    fields = dict(kind="procurement", buyer_iso2="GB", title_original=title, title_en=None, language=lang, description=(t.get("description") or None) and t["description"][:1500],
                  buyer_name=b, supplier_name=_suppliers(rel), amount_original=amount, currency=cur, amount_text=f"{amount:,.2f} {cur}" if amount is not None and cur else None,
                  classification_codes=cpvs, procedure=t.get("procurementMethodDetails") or t.get("procurementMethod"), announced_at=date_, event_date=date_,
                  source_id=source_id, url=url, external_id=str(rel.get("ocid")), procedure_ref=str(rel.get("ocid")), defence_basis=basis, confidence={"buyer+cpv": 0.9, "buyer": 0.85, "cpv": 0.6}[basis],
                  licence="Open Government Licence v3.0", technology_tags=[])
    return {"dedupe_key": f"ocds:uk_fts:{rel.get('ocid')}:{stage}", "stage": stage, "status": status, "fields": fields,
            "evidence": dict(source_id=source_id, source_class="government", sentence=title[:600], document_ref=url, language=lang)}


def au_release_to_spec(rel: dict, source_id: int) -> dict | None:
    buyer = _party(rel, "procuringEntity") or _party(rel, "buyer") or {}
    b = buyer.get("name")
    if not defence.buyer_is_defence(b):
        return None
    amount, cur = _value(rel)
    if amount is None or cur != "AUD" or amount < AU_MIN_AUD:
        return None
    c = (rel.get("contracts") or [{}])[0]
    cn = c.get("id") or rel.get("ocid")
    title = c.get("description") or c.get("title") or f"Contract {cn}"
    date_ = common.parse_date(c.get("dateSigned") or rel.get("date"))
    if date_ is None:
        return None
    codes = sorted({str(i["classification"]["id"]) for i in (c.get("items") or []) if (i.get("classification") or {}).get("id")})
    url = f"https://api.tenders.gov.au/ocds/findById/{cn}"
    fields = dict(kind="procurement", buyer_iso2="AU", title_original=title, language="en", buyer_name=b, supplier_name=_suppliers(rel), amount_original=amount, currency=cur,
                  amount_text=f"{amount:,.2f} {cur}", classification_codes=codes, procedure=(rel.get("tender") or {}).get("procurementMethodDetails"),
                  announced_at=date_, event_date=date_, source_id=source_id, url=url, external_id=str(cn), procedure_ref=re.sub(r"-A\d+$", "", str(cn)), defence_basis="buyer", confidence=0.85,
                  licence="CC BY 3.0 AU", technology_tags=[])
    return {"dedupe_key": f"ocds:austender:{cn}:contract", "stage": "contract", "status": "confirmed", "fields": fields,
            "evidence": dict(source_id=source_id, source_class="government", sentence=title[:600], document_ref=url, language="en")}


class Partial(Exception):
    """A paged fetch failed after returning some pages; the pages already read are kept and the run is retried at the next cycle."""

    def __init__(self, releases: list[dict], cause: Exception):
        super().__init__(f"{type(cause).__name__}: {str(cause)[:120]}")
        self.releases = releases


def _pages(c, url, params, *, max_pages: int, sleep) -> list[dict]:
    out, n = [], 0
    while url and n < max_pages:
        try:
            d = common.get_json(c, url, params=params if n == 0 else None, retries=4, sleep=sleep)
        except Exception as e:  # noqa: BLE001
            if out:
                raise Partial(out, e) from e
            raise
        out += d.get("releases") or []
        url = (d.get("links") or {}).get("next")
        n += 1
        if url:
            sleep(1.0)
    return out


def fetch_uk(since: datetime, until: datetime, *, max_pages: int = 40, c=None, sleep=time.sleep) -> list[dict]:
    own = c is None
    c = c or common.client()
    try:
        return _pages(c, UK_API, {"updatedFrom": since.strftime("%Y-%m-%dT%H:%M:%S"), "updatedTo": until.strftime("%Y-%m-%dT%H:%M:%S"), "limit": 100, "stages": "award"},
                      max_pages=max_pages, sleep=sleep)
    finally:
        if own:
            c.close()


def fetch_au(since: datetime, until: datetime, *, max_pages: int = 60, c=None, sleep=time.sleep) -> list[dict]:
    own = c is None
    c = c or common.client()
    try:
        return _pages(c, AU_API.format(a=since.strftime("%Y-%m-%dT%H:%M:%SZ"), b=until.strftime("%Y-%m-%dT%H:%M:%SZ")), None, max_pages=max_pages, sleep=sleep)
    finally:
        if own:
            c.close()


def store(s: Session, rels: list[dict], mapper, source_id: int) -> dict:
    res = {"seen": len(rels), "defence": 0, "created": 0, "updated": 0}
    for rel in rels:
        spec = mapper(rel, source_id)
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


def _run(key: str, fetcher, mapper, days: int) -> dict:
    with session() as s:
        sid = common.source_id(s, key)
    if not sid:
        return {"skipped": "source disabled"}
    now = datetime.now(timezone.utc)
    partial = None
    try:
        rels = fetcher(now - timedelta(days=days), now)
    except Partial as p:
        rels, partial = p.releases, str(p)
    except Exception as e:  # noqa: BLE001
        with session() as s:
            common.record_error(s, key, f"{type(e).__name__}: {str(e)[:200]}")
        return {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    with session() as s:
        res = store(s, rels, mapper, sid)
    if partial:
        res["partial"] = partial  # not marked done: the next cycle retries
    return res


def run_uk(days: int = 4) -> dict:
    return _run("uk_fts", fetch_uk, uk_release_to_spec, days)


def run_au(days: int = 4) -> dict:
    return _run("austender", fetch_au, au_release_to_spec, days)
