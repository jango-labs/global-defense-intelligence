"""National open procurement data beyond TED/OCDS (Phase 5C-2b): Brazil PNCP and Colombia SECOP II. (France's BOAMP was evaluated and not adopted: defence buyers publish through the Official Journal of the EU, which TED already carries.)
Both are documented public open-data APIs used without a key, at low volume (a few calls per run, one request per 2 s), filtered server-side to
defence buyers by official identifier where the API allows it. Status follows the evidence ladder: an official award/contract record is
'confirmed'; a tender or call for competition is 'anticipated'. Original-language title and amount are kept; nothing is translated here.
Lifecycle linking uses only the publisher's own identifiers (PNCP control number, SECOP process id, BOAMP/OJEU ids)."""
import re
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from ...db import session
from .. import defence
from . import common
from .ocds import Partial, store

# ---- Brazil: PNCP (Portal Nacional de Contratações Públicas, Lei 14.133/2021) ----
PNCP = "https://pncp.gov.br/api/consulta/v1"
BR_DEFENCE = {"00394452000103": "Comando do Exército", "00394502000144": "Comando da Marinha", "00394429000100": "Comando da Aeronáutica"}
BR_MIN_BRL = 5_000_000.0          # significant procurements only; the threshold is a documented volume/noise control, not a relevance rule
BR_LICENCE = "Brazilian public data (Lei de Acesso à Informação)"

# ---- Colombia: SECOP II electronic contracts (datos.gov.co, Socrata) ----
SECOP = "https://www.datos.gov.co/resource/jbjy-vk9h.json"
CO_MIN_COP = 1_000_000_000.0      # about USD 250k; volume/noise control, documented
CO_LICENCE = "Colombia open data (datos.gov.co)"

def _f(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def _dt(v: str | None):
    return common.parse_date(v)


# ---------------- Brazil ----------------
def br_contract_to_spec(rec: dict, source_id: int) -> dict | None:
    buyer = (rec.get("orgaoEntidade") or {}).get("razaoSocial")
    cnpj = (rec.get("orgaoEntidade") or {}).get("cnpj")
    if cnpj not in BR_DEFENCE or not defence.buyer_is_defence(buyer):
        return None
    amount = _f(rec.get("valorGlobal") or rec.get("valorInicial"))
    if amount is None or amount < BR_MIN_BRL:
        return None
    when = _dt(rec.get("dataAssinatura") or rec.get("dataPublicacaoPncp"))
    ctrl = rec.get("numeroControlePNCP")
    if when is None or not ctrl:
        return None
    title = (rec.get("objetoContrato") or "").strip()[:500] or f"Contrato {ctrl}"
    url = f"https://pncp.gov.br/app/contratos/{cnpj}/{rec.get('anoContrato')}/{rec.get('sequencialContrato')}"
    fields = dict(kind="procurement", buyer_iso2="BR", title_original=title, language="pt", buyer_name=buyer, supplier_name=rec.get("nomeRazaoSocialFornecedor"),
                  amount_original=amount, currency="BRL", amount_text=f"R$ {amount:,.2f}", classification_codes=[], announced_at=when, event_date=when,
                  source_id=source_id, url=url, external_id=ctrl, procedure_ref=rec.get("numeroControlePncpCompra") or rec.get("numeroControlePNCPCompra"), defence_basis="buyer", confidence=0.85, licence=BR_LICENCE, technology_tags=[],
                  procedure=(rec.get("tipoContrato") or {}).get("nome"))
    return {"dedupe_key": f"pncp:contract:{ctrl}", "stage": "contract", "status": "confirmed", "fields": fields,
            "evidence": dict(source_id=source_id, source_class="government", sentence=title[:600], document_ref=url, language="pt")}


def br_tender_to_spec(rec: dict, source_id: int) -> dict | None:
    buyer = (rec.get("orgaoEntidade") or {}).get("razaoSocial")
    cnpj = (rec.get("orgaoEntidade") or {}).get("cnpj")
    if cnpj not in BR_DEFENCE or not defence.buyer_is_defence(buyer):
        return None
    amount = _f(rec.get("valorTotalEstimado"))
    if amount is None or amount < BR_MIN_BRL:
        return None
    when = _dt(rec.get("dataPublicacaoPncp"))
    ctrl = rec.get("numeroControlePNCP")
    if when is None or not ctrl:
        return None
    title = (rec.get("objetoCompra") or "").strip()[:500] or f"Contratação {ctrl}"
    url = rec.get("linkSistemaOrigem") or f"https://pncp.gov.br/app/editais/{cnpj}/{rec.get('anoCompra')}/{rec.get('sequencialCompra')}"
    fields = dict(kind="procurement", buyer_iso2="BR", title_original=title, language="pt", buyer_name=buyer, amount_original=amount, currency="BRL",
                  amount_text=f"R$ {amount:,.2f}", classification_codes=[], announced_at=when, event_date=when, deadline_at=_dt(rec.get("dataEncerramentoProposta")),
                  source_id=source_id, url=url, external_id=ctrl, procedure_ref=ctrl, defence_basis="buyer", confidence=0.8, licence=BR_LICENCE, technology_tags=[],
                  procedure=(rec.get("modalidadeNome") or None))
    return {"dedupe_key": f"pncp:tender:{ctrl}", "stage": "tender", "status": "anticipated", "fields": fields,
            "evidence": dict(source_id=source_id, source_class="government", sentence=title[:600], document_ref=url, language="pt")}


def fetch_br(since: datetime, until: datetime, *, c=None, sleep=time.sleep, max_pages: int = 6) -> list[tuple[str, dict]]:
    own = c is None
    c = c or common.client()
    out: list[tuple[str, dict]] = []
    a, b = since.strftime("%Y%m%d"), until.strftime("%Y%m%d")
    try:
        for cnpj in BR_DEFENCE:
            for kind, path, extra in (("contract", "/contratos", {"cnpjOrgao": cnpj}), ("tender", "/contratacoes/publicacao", {"cnpj": cnpj})):
                for mod in ([None] if kind == "contract" else (4, 6, 8)):   # 4 concorrência eletrônica, 6 pregão eletrônico, 8 dispensa
                    for page in range(1, max_pages + 1):
                        params = {"dataInicial": a, "dataFinal": b, "pagina": page, "tamanhoPagina": 50, **extra}
                        if mod:
                            params["codigoModalidadeContratacao"] = mod
                        try:
                            d = common.get_json(c, PNCP + path, params=params, retries=3, sleep=sleep)
                        except Exception as e:  # noqa: BLE001
                            if out:
                                raise Partial(out, e) from e   # keep what was read; retried next cycle
                            raise
                        out += [(kind, r) for r in d.get("data") or []]
                        if page >= int(d.get("totalPaginas") or 1):
                            break
                        sleep(2.0)
                    sleep(2.0)
        return out
    finally:
        if own:
            c.close()


# ---------------- Colombia ----------------
def co_contract_to_spec(rec: dict, source_id: int) -> dict | None:
    if (rec.get("sector") or "").lower() != "defensa":
        return None
    buyer = rec.get("nombre_entidad")
    # 'sector = defensa' also holds the National Police, health, protection and housing bodies (acronyms such as UNP or DILOF): a buyer must also read as
    # a defence body, and obvious civil functions are excluded.
    if not buyer or not defence.buyer_is_defence(buyer) or re.search(r"(?i)polic[ií]a|sanidad|salud|aseguramiento|hospital|cl[ií]nica|colegio|universidad|protecci[oó]n|vivienda|casas fiscales", buyer):
        return None
    basis = "buyer"
    amount = _f(rec.get("valor_del_contrato"))
    if amount is None or amount < CO_MIN_COP:
        return None
    when = _dt(rec.get("fecha_de_firma") or rec.get("fecha_de_inicio_del_contrato"))
    cid = rec.get("id_contrato")
    if when is None or not cid:
        return None
    title = (rec.get("objeto_del_contrato") or rec.get("descripcion_del_proceso") or "").strip()[:500] or f"Contrato {cid}"
    url = (rec.get("urlproceso") or {}).get("url") if isinstance(rec.get("urlproceso"), dict) else rec.get("urlproceso")
    fields = dict(kind="procurement", buyer_iso2="CO", title_original=title, language="es", buyer_name=buyer, supplier_name=rec.get("proveedor_adjudicado"),
                  amount_original=amount, currency="COP", amount_text=f"COP {amount:,.0f}", classification_codes=[str(rec["codigo_de_categoria_principal"])] if rec.get("codigo_de_categoria_principal") else [],
                  announced_at=when, event_date=when, source_id=source_id, url=url, external_id=str(cid), procedure_ref=(rec.get("proceso_de_compra") or None), defence_basis=basis, confidence=0.85, licence=CO_LICENCE,
                  technology_tags=[], procedure=rec.get("modalidad_de_contratacion"))
    return {"dedupe_key": f"secop:contract:{cid}", "stage": "contract", "status": "confirmed", "fields": fields,
            "evidence": dict(source_id=source_id, source_class="government", sentence=title[:600], document_ref=url, language="es")}


def fetch_co(since: datetime, until: datetime, *, c=None, sleep=time.sleep, **_) -> list[dict]:
    own = c is None
    c = c or common.client()
    try:
        out: list[dict] = []
        for off in range(0, 5000, 1000):
            d = common.get_json(c, SECOP, params={"$limit": 1000, "$offset": off, "$order": "fecha_de_firma DESC",
                                                 "$where": f"sector = 'defensa' AND fecha_de_firma > '{since.strftime('%Y-%m-%dT00:00:00')}'"}, retries=3, sleep=sleep)
            out += d if isinstance(d, list) else []
            if not isinstance(d, list) or len(d) < 1000:
                break
            sleep(2.0)
        return out
    finally:
        if own:
            c.close()


# ---------------- runners ----------------
def _mapper_br(rec_kind, source_id):
    kind, rec = rec_kind
    return (br_contract_to_spec if kind == "contract" else br_tender_to_spec)(rec, source_id)


def _run(key: str, fetcher, mapper, days: int, wrap=None) -> dict:
    with session() as s:
        sid = common.source_id(s, key)
    if not sid:
        return {"skipped": "source disabled"}
    now = datetime.now(timezone.utc)
    partial = None
    try:
        rows = fetcher(now - timedelta(days=days), now)
    except Partial as p:
        rows, partial = p.releases, str(p)
    except Exception as e:  # noqa: BLE001
        with session() as s:
            common.record_error(s, key, f"{type(e).__name__}: {str(e)[:200]}")
        return {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    with session() as s:
        res = store(s, rows, mapper, sid)
    if partial:
        res["partial"] = partial
    return res


def run_br(days: int = 4) -> dict:
    return _run("pncp_br", fetch_br, _mapper_br, days)


def run_co(days: int = 4) -> dict:
    return _run("secop_co", fetch_co, co_contract_to_spec, days)
