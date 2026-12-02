"""Runs discovery probes for registry candidates (`candidates.yaml`) and for robots-unreachable retries. Bounded and polite: one site at a time
through the shared Fetcher (per-host interval, robots.txt first)."""
import logging
from pathlib import Path

import yaml

from ..config import settings
from ..db import session
from . import probe
from .fetch import Fetcher

log = logging.getLogger("gdi.discover")
CANDIDATES = Path(__file__).resolve().parents[1] / "candidates.yaml"


def load_candidates() -> list[dict]:
    return yaml.safe_load(CANDIDATES.read_text())["candidates"]


def probe_candidates(keys: list[str] | None = None, fetcher: Fetcher | None = None, prior: dict[str, int] | None = None) -> list[probe.Probe]:
    cfg = settings()
    own = fetcher is None
    f = fetcher or Fetcher(cfg.user_agent, cfg.fetch_timeout_s, 2, cfg.per_host_min_interval_s, robots_deny_on_4xx=cfg.robots_deny_on_4xx)
    out = []
    try:
        for c in load_candidates():
            if keys and c["key"] not in keys:
                continue
            try:
                p = probe.probe_source(f, c["key"], c["home"], feeds=c.get("feeds"), sitemap_url=c.get("sitemap"), list_url=c.get("list"),
                                       selectors=c.get("sel"), lang=c.get("lang", "en"), prior_retries=(prior or {}).get(c["key"], 0))
            except Exception as e:  # noqa: BLE001 - one site never stops the sweep
                p = probe.Probe(c["key"], decision="reject", reason=f"probe error: {type(e).__name__}: {str(e)[:160]}")
            with session() as s:
                probe.record(s, p)
            out.append(p)
            log.info("probe %s -> %s (%s)", c["key"], p.decision, p.reason[:100])
    finally:
        if own:
            f.close()
    return out


def run_retries(limit: int = 5) -> dict:
    """Re-probe sites whose robots.txt was unreachable (queued with exponential backoff). Part of the normal worker cycle; bounded."""
    with session() as s:
        due = probe.retries_due(s)[:limit]
    if not due:
        return {"due": 0}
    res = probe_candidates([k for k, _ in due], prior=dict(due))
    return {"due": len(due), "adopted": [p.source_key for p in res if p.decision == "adopt"], "still_retry": [p.source_key for p in res if p.decision == "retry"]}
