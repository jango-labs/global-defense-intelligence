"""Reference exchange rates from the European Central Bank (free, public). Used only to show a labelled *indicative* conversion;
the original amount and currency are always kept. No rate -> no conversion (never a guess)."""
import re
from datetime import date, datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from ..models import FxRate

ECB_90D = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml"
ECB_HIST = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.xml"
TOLERANCE_DAYS = 7
_CUBE_DAY = re.compile(r"<Cube time=['\"](\d{4}-\d{2}-\d{2})['\"]>(.*?)</Cube>", re.S)
_CUBE_RATE = re.compile(r"<Cube currency=['\"]([A-Z]{3})['\"] rate=['\"]([\d.]+)['\"]")


def parse_ecb(xml: str) -> list[tuple[date, str, float]]:
    out = []
    for day, body in _CUBE_DAY.findall(xml):
        d = date.fromisoformat(day)
        out += [(d, cur, float(r)) for cur, r in _CUBE_RATE.findall(body)]
    return out


def store(s: Session, rows: list[tuple[date, str, float]]) -> int:
    n = 0
    for i in range(0, len(rows), 500):
        chunk = [{"day": d, "currency": c, "per_eur": r, "source": "ecb"} for d, c, r in rows[i:i + 500]]
        stmt = insert(FxRate).values(chunk).on_conflict_do_nothing().returning(FxRate.day)
        n += len(s.execute(stmt).all())
    return n


def refresh(s: Session, history: bool = False) -> dict:
    """Fetch the ECB reference rates (last 90 days daily; full history on request). Failures are reported, not raised."""
    try:
        r = httpx.get(ECB_HIST if history else ECB_90D, timeout=30, headers={"User-Agent": "GDI/1.0 (defense news aggregator)"})
        r.raise_for_status()
        rows = parse_ecb(r.text)
    except Exception as e:  # noqa: BLE001
        return {"error": f"{type(e).__name__}: {str(e)[:120]}"}
    return {"fetched": len(rows), "inserted": store(s, rows)}


def rate_on(s: Session, currency: str, day: date) -> tuple[float, date] | None:
    """Units of `currency` per 1 EUR on `day` (or the nearest earlier day within the tolerance)."""
    if currency == "EUR":
        return 1.0, day
    row = s.execute(select(FxRate.per_eur, FxRate.day).where(FxRate.currency == currency, FxRate.day <= day,
                                                              FxRate.day >= day - timedelta(days=TOLERANCE_DAYS))
                    .order_by(FxRate.day.desc()).limit(1)).first()
    return (row[0], row[1]) if row else None


def convert(s: Session, amount: float | None, src: str | None, dst: str, day: date | datetime | None) -> dict | None:
    """Indicative conversion via EUR. Returns None when the amount/currency/date is missing or a rate is unavailable."""
    if amount is None or not src or day is None:
        return None
    day = day.date() if isinstance(day, datetime) else day
    a, b = rate_on(s, src, day), rate_on(s, dst, day)
    if not a or not b:
        return None
    return {"amount": round(amount / a[0] * b[0], 2), "currency": dst, "rate_date": max(a[1], b[1]).isoformat(), "indicative": True, "source": "ECB"}
