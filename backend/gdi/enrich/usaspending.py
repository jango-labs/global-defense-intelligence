"""USAspending.gov (official U.S. federal award data, public domain, documented public API; no key).

Ingests NEW Department of Defense contract awards (award types A-D) at or above a threshold, signed in a rolling window.
Records are stored as published, with the public permalink. Rate-limited and bounded; failures are isolated and logged."""
import logging
import time
from datetime import date, datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from ..config import settings
from ..db import session
from ..models import IngestionError, ProcurementAward, Source

API = "https://api.usaspending.gov/api/v2/search/spending_by_award/"
FIELDS = ["Award ID", "Recipient Name", "Award Amount", "Awarding Agency", "Awarding Sub Agency", "Start Date", "Base Obligation Date", "Description",
          "generated_internal_id", "Place of Performance Country Code"]
log = logging.getLogger("gdi.enrich.usaspending")


def fetch_awards(since: date, until: date, min_amount: float = 7_500_000, max_pages: int = 15, client: httpx.Client | None = None,
                 sleep=time.sleep) -> list[dict]:
    own = client is None
    client = client or httpx.Client(headers={"User-Agent": settings().user_agent}, timeout=httpx.Timeout(60, connect=15))
    out: list[dict] = []
    try:
        for page in range(1, max_pages + 1):
            body = {"filters": {"award_type_codes": ["A", "B", "C", "D"],
                                "agencies": [{"type": "awarding", "tier": "toptier", "name": "Department of Defense"}],
                                "time_period": [{"start_date": since.isoformat(), "end_date": until.isoformat(), "date_type": "new_awards_only"}],
                                "award_amounts": [{"lower_bound": min_amount}]},
                    "fields": FIELDS, "page": page, "limit": 100, "sort": "Award Amount", "order": "desc"}
            for attempt in range(3):
                try:
                    r = client.post(API, json=body)
                    if r.status_code in (429, 500, 502, 503, 504):
                        raise httpx.HTTPStatusError("retryable", request=r.request, response=r)
                    r.raise_for_status()
                    break
                except (httpx.HTTPError,) as e:
                    if attempt == 2:
                        raise
                    sleep(2 ** (attempt + 1))
            d = r.json()
            out += d.get("results", [])
            if not d.get("page_metadata", {}).get("hasNext"):
                break
            sleep(1.0)  # polite pacing
    finally:
        if own:
            client.close()
    return out


def _date(x: str | None) -> datetime | None:
    if not x:
        return None
    try:
        return datetime.fromisoformat(x[:10]).replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def store_awards(rows: list[dict]) -> dict:
    new = upd = skipped = 0
    with session() as s:
        src = s.scalar(select(Source.id).where(Source.key == "usaspending"))
        for x in rows:
            gid = x.get("generated_internal_id")
            when = _date(x.get("Base Obligation Date")) or _date(x.get("Start Date"))
            if not gid or not x.get("Recipient Name") or not when:
                skipped += 1
                continue
            vals = dict(source_id=src, external_id=gid, award_ref=x.get("Award ID"), recipient_name=x["Recipient Name"].strip(),
                        awarding_agency=x.get("Awarding Agency"), awarding_subagency=x.get("Awarding Sub Agency"), customer_iso2="US",
                        amount=x.get("Award Amount"), currency="USD", action_date=when, description=(x.get("Description") or "").strip()[:2000] or None,
                        place_iso3=x.get("Place of Performance Country Code"), url=f"https://www.usaspending.gov/award/{gid}", raw=x)
            res = s.execute(insert(ProcurementAward).values(**vals).on_conflict_do_update(
                index_elements=["external_id"], set_={k: v for k, v in vals.items() if k not in ("source_id", "external_id")} | {"kg_version": None},
                where=(ProcurementAward.amount.is_distinct_from(vals["amount"]) | ProcurementAward.description.is_distinct_from(vals["description"])))
                .returning(ProcurementAward.id, ProcurementAward.fetched_at)).first()
            if res is None:
                continue
            new += 1
    return {"stored_or_updated": new, "skipped": skipped, "received": len(rows)}


def run(days: int = 200) -> dict:
    until = date.today()
    try:
        rows = fetch_awards(until - timedelta(days=days), until)
    except httpx.HTTPError as e:
        with session() as s:
            s.add(IngestionError(kind="api", message=f"usaspending: {type(e).__name__}: {str(e)[:300]}"))
        return {"error": f"{type(e).__name__}"}
    return store_awards(rows)
