"""Shared helpers for official procurement feeds."""
import logging
import time
from datetime import datetime, timezone

import httpx
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ...config import settings
from ...models import IngestionError, Source

log = logging.getLogger("gdi.market.feeds")


def client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": settings().user_agent, "Accept": "application/json"}, timeout=httpx.Timeout(60, connect=15), follow_redirects=True)


def get_json(c: httpx.Client, url: str, *, params=None, json=None, retries: int = 3, sleep=time.sleep) -> dict:
    last: Exception | None = None
    for attempt in range(retries):
        try:
            r = c.post(url, json=json) if json is not None else c.get(url, params=params)
            if r.status_code in (429, 500, 502, 503, 504):
                raise httpx.HTTPStatusError("retryable", request=r.request, response=r)
            r.raise_for_status()
            if r.status_code == 204 or not r.content:
                return {}      # 'no results' (for example PNCP answers 204 with an empty body)
            return r.json()
        except (httpx.HTTPError, ValueError) as e:
            last = e
            sleep(2 ** attempt * 2)
    raise last  # type: ignore[misc]


def source_id(s: Session, key: str) -> int | None:
    return s.scalar(select(Source.id).where(Source.key == key, Source.enabled.is_(True)))


def iso3_map(s: Session) -> dict[str, str]:
    return {a: b for a, b in s.execute(text("select iso3, iso2 from countries where iso3 is not null")).all()}


def record_error(s: Session, source_key: str, message: str) -> None:
    s.add(IngestionError(kind="http", message=f"[{source_key}] {message}"[:500]))


def parse_date(v: str | None) -> datetime | None:
    """ISO dates with optional timezone suffix ('2026-10-01+02:00', '2026-11-12T05:16:33Z') -> aware UTC datetime."""
    if not v:
        return None
    t = v.strip()
    try:
        if "T" not in t:
            return datetime.fromisoformat(t[:10]).replace(tzinfo=timezone.utc)
        return datetime.fromisoformat(t.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None
