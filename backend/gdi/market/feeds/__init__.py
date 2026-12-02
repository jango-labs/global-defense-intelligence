"""Official international procurement notice connectors (open data / documented public APIs, no scraping)."""
import logging
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import text

from ...db import session

log = logging.getLogger("gdi.market.feeds")
MIN_INTERVAL_H = 6


def _due(s, key: str) -> bool:
    row = s.execute(text("select value from settings where key = :k"), {"k": f"market.feeds.{key}"}).scalar()
    if not row:
        return True
    try:
        return datetime.now(timezone.utc) - datetime.fromisoformat(row["at"]) >= timedelta(hours=MIN_INTERVAL_H)
    except (KeyError, ValueError):
        return True


def _mark(s, key: str, detail: dict) -> None:
    s.execute(text("""insert into settings (key, value) values (:k, cast(:v as jsonb))
                      on conflict (key) do update set value = excluded.value, updated_at = now()"""),
              {"k": f"market.feeds.{key}", "v": __import__("json").dumps({"at": datetime.now(timezone.utc).isoformat(), **{k: v for k, v in detail.items() if k != "unmatched"}})})


def run_all(force: bool = False) -> dict:
    """Run every adopted feed that is due (at most every 6 h; SIPRI weekly). Each feed is isolated: one failing never blocks the others.
    The first run of a feed looks back further (backfill); later runs look back 4 days (overlap is idempotent)."""
    from . import national, ocds, sipri, ted
    out: dict = {}
    plan = [("ted", lambda first: ted.run(days=30 if first else 4)), ("uk_fts", lambda first: ocds.run_uk(days=30 if first else 4)),
            ("austender", lambda first: ocds.run_au(days=14 if first else 4)), ("pncp_br", lambda first: national.run_br(days=21 if first else 4)),
            ("secop_co", lambda first: national.run_co(days=21 if first else 4)), ("sipri_milex", lambda first: sipri.run())]
    for key, fn in plan:
        with session() as s:
            if not force and not _due(s, key):
                continue
            first = s.scalar(text("select count(*) from procurement_events e join sources x on x.id = e.source_id where x.key = :k"), {"k": key}) == 0 \
                and key != "sipri_milex"
        t = time.time()
        try:
            res = fn(first)
        except Exception as e:  # noqa: BLE001
            res = {"error": f"{type(e).__name__}: {str(e)[:160]}"}
        res["seconds"] = round(time.time() - t, 1)
        out[key] = res
        if "error" not in res and "partial" not in res and "skipped" not in res:   # a skipped feed (source disabled) must not be marked done
            with session() as s:
                _mark(s, key, res)
    return out


def reclassify(s, dry_run: bool = True) -> dict:
    """Re-apply the current defence rule to stored feed events. Nothing is ever deleted: an event that no longer qualifies becomes
    relevance_state='excluded' (hidden from lists, counts, alerts; evidence and history intact) and one that qualifies again is re-activated.
    Every transition is written to procurement_relevance_history with the rule version. Defaults to a dry run that only reports."""
    from .. import defence
    rows = s.execute(text("""select e.id, e.buyer_name, e.classification_codes, e.defence_basis, e.relevance_state from procurement_events e
                             where e.defence_basis is not null or e.relevance_state = 'excluded'""")).all()
    to_exclude, to_activate, relabel, stamped = [], [], [], 0
    for r in rows:
        basis = defence.classify(r.buyer_name, [str(c) for c in (r.classification_codes or [])])
        if basis is None and r.relevance_state == "active":
            to_exclude.append((r.id, r.defence_basis))
        elif basis is not None and r.relevance_state == "excluded":
            to_activate.append((r.id, basis))
        elif basis is not None and basis != r.defence_basis:
            relabel.append((r.id, basis))
    out = {"dry_run": dry_run, "checked": len(rows), "would_exclude": len(to_exclude), "would_reactivate": len(to_activate), "would_relabel": len(relabel),
           "rule_version": defence.RULE_VERSION, "exclude_ids": [i for i, _ in to_exclude][:50]}
    if dry_run:
        return out
    ver = defence.RULE_VERSION
    for i, before in to_exclude:
        s.execute(text("update procurement_events set relevance_state='excluded', defence_score=0, defence_rule_version=:v where id=:i"), {"i": i, "v": ver})
        s.execute(text("""insert into procurement_relevance_history (event_id, from_state, to_state, basis_before, basis_after, rule_version, reason)
                          values (:i,'active','excluded',:b,null,:v,'no longer qualifies under the current defence rule')"""), {"i": i, "b": before, "v": ver})
    for i, basis in to_activate:
        s.execute(text("update procurement_events set relevance_state='active', defence_basis=:b, defence_rule_version=:v where id=:i"), {"i": i, "b": basis, "v": ver})
        s.execute(text("""insert into procurement_relevance_history (event_id, from_state, to_state, basis_before, basis_after, rule_version, reason)
                          values (:i,'excluded','active',null,:b,:v,'qualifies again under the current defence rule')"""), {"i": i, "b": basis, "v": ver})
    for i, basis in relabel:
        s.execute(text("update procurement_events set defence_basis=:b, defence_rule_version=:v where id=:i"), {"i": i, "b": basis, "v": ver})
    out["excluded"], out["reactivated"], out["relabelled"] = len(to_exclude), len(to_activate), len(relabel)
    return out
