"""Background worker: one process, one job at a time (keeps the shared Mac mini quiet).

Schedule (America/New_York):
  * ingest + classify + bounded AI pass every GDI_INGEST_INTERVAL_MIN minutes (default 180 = 8x/day)
  * full refresh (ignores ETag/Last-Modified) daily at GDI_FULL_REFRESH_HOUR_ET:30 (default 05:30)
  * daily briefing at GDI_BRIEFING_HOUR_ET:00 (default 06:00), with catch-up if the machine was asleep/off
  * database backup daily at 03:30, 14 kept
A Postgres advisory lock guarantees a single worker instance."""
import gc
import logging
import resource
import signal
import subprocess
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import select, text

from .config import STATE, settings
from .db import engine, session
from .models import Briefing, JobRun

ET = ZoneInfo("America/New_York")
log = logging.getLogger("gdi.worker")
_stop = False


def record_job(name: str, fn) -> dict:
    with session() as s:
        j = JobRun(job=name)
        s.add(j)
        s.flush()
        jid = j.id
    t = time.time()
    status, detail = "ok", {}
    try:
        detail = fn() or {}
    except Exception as e:  # noqa: BLE001
        status, detail = "failed", {"error": f"{type(e).__name__}: {str(e)[:400]}", "trace": traceback.format_exc()[-1500:]}
        log.exception("job %s failed", name)
    detail = dict(detail) | {"seconds": round(time.time() - t, 1), "max_rss_mb": round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1048576, 1)}
    with session() as s:
        j = s.get(JobRun, jid)
        j.finished_at, j.status, j.detail = datetime.now(timezone.utc), status, _jsonable(detail)
    return detail


def _jsonable(d):
    import json
    return json.loads(json.dumps(d, default=str))


def ingest_cycle(trigger: str = "schedule", full: bool = False) -> dict:
    from .classify.pipeline import ai_pass, classify_pending
    from .ingest.runner import run_ingestion
    out = {"ingest": run_ingestion(trigger, full=full)}
    out["classify"] = classify_pending()
    from .kg.store import process_pending as kg_pending
    out["kg"] = kg_pending()
    try:  # official procurement + licensed full text enrichment (bounded; failures never stop the cycle)
        from .enrich import govuk, usaspending
        from .kg.awards import process_awards
        if trigger == "full":
            out["usaspending"] = usaspending.run(days=200)
        out["govuk"] = govuk.run(limit=30)
        out["awards"] = process_awards()
        out["kg_text"] = kg_pending()
    except Exception as e:  # noqa: BLE001
        out["enrich_error"] = f"{type(e).__name__}: {str(e)[:200]}"
    try:
        out["ai"] = ai_pass()
    except Exception as e:  # noqa: BLE001 - AI is optional; never fail the cycle because of it
        out["ai"] = {"error": f"{type(e).__name__}: {str(e)[:200]}"}
    try:  # lazy machine translation of relevant non-English items; bounded, yields to Ask GDI
        from . import translate
        out["translate"] = translate.run(20)
    except Exception as e:  # noqa: BLE001
        out["translate"] = {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    out["market"] = market_cycle(trigger)
    try:  # identifier-based lifecycle links (verified) and unverified suggestions
        from .db import session as _sess
        from .market import links
        with _sess() as s:
            out["links"] = {**links.link_by_identifier(s), **links.suggest_possible(s, 100)}
    except Exception as e:  # noqa: BLE001
        out["links"] = {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    try:  # robots.txt-unreachable sites queued for a polite retry (bounded, backoff 1/2/4/7/14 days)
        from .ingest.discover import run_retries
        out["discovery_retries"] = run_retries(3)
    except Exception as e:  # noqa: BLE001
        out["discovery_retries"] = {"error": f"{type(e).__name__}: {str(e)[:160]}"}
    return out


def market_cycle(trigger: str) -> dict:
    """Phase 5: sync procurement events, refresh ECB rates (daily), evaluate watchlist alert rules. Bounded and failure-isolated."""
    out: dict = {}
    try:
        from .market import events, fx, watch
        with session() as s:
            out["events"] = events.sync_events(s)
        from .market import feeds
        out["feeds"] = feeds.run_all()
        with session() as s:
            if trigger == "full" or not s.scalar(text("select 1 from fx_rates limit 1")):
                out["fx"] = fx.refresh(s)
        with session() as s:
            out["alerts"] = watch.evaluate_all(s)
    except Exception as e:  # noqa: BLE001
        out["error"] = f"{type(e).__name__}: {str(e)[:200]}"
    return out


def reprocess_uncertain() -> dict:
    """Daily data-quality pass: re-run the rules + knowledge-graph step on uncertain articles (they may now resolve, e.g. through
    a verified headquarters), and re-queue the AI domain fallback for uncertain items not attempted in the last 7 days."""
    from .classify.pipeline import ai_pass, classify_pending
    from .kg.store import process_pending
    with session() as s:
        n = s.execute(text("""update articles set classifier_version = null where classification_status = 'uncertain' and duplicate_of is null""")).rowcount
        q = s.execute(text("""update articles a set ai_input_hash = null where classification_status = 'uncertain' and duplicate_of is null
            and not exists (select 1 from ai_runs r where r.article_id = a.id and r.at > now() - interval '7 days')""")).rowcount
    with session() as s:
        before = s.scalar(text("select count(*) from articles where classification_status='uncertain' and duplicate_of is null"))
    from .classify.rules import VERSION
    with session() as s:  # reclassify only the reset (uncertain) set
        s.execute(text("update articles set classifier_version = 'reprocess' where classifier_version is null"))
    out = {"reclassify": _reclassify_marked(), "kg": process_pending(), "ai": ai_pass(60), "reset_uncertain": n, "requeued_ai": q}
    with session() as s:
        out["uncertain_before"] = before
        out["uncertain_after"] = s.scalar(text("select count(*) from articles where classification_status='uncertain' and duplicate_of is null"))
    return out


def _reclassify_marked() -> dict:
    from .classify.pipeline import classify_pending
    return classify_pending(5000, reclassify=True)


def backup() -> dict:
    d = STATE / "backups"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"gdi-{datetime.now(ET):%Y%m%d-%H%M}.dump"
    subprocess.run(["/opt/homebrew/opt/postgresql@17/bin/pg_dump", "-h", str(STATE / "run"), "-p", "5450", "-U", "gdi", "-Fc", "-f", str(f), "gdi"],
                   check=True, timeout=600)
    old = sorted(d.glob("gdi-*.dump"))[:-14]
    for o in old:
        o.unlink()
    return {"file": f.name, "bytes": f.stat().st_size, "pruned": len(old)}


def last_job(name: str, ok_only: bool = True) -> datetime | None:
    with session() as s:
        q = select(JobRun.started_at).where(JobRun.job == name)
        if ok_only:
            q = q.where(JobRun.status == "ok")
        return s.scalar(q.order_by(JobRun.started_at.desc()).limit(1))


def due(now_et: datetime) -> list[str]:
    cfg = settings()
    jobs = []
    li = last_job("ingest", ok_only=False)
    full_at = now_et.replace(hour=cfg.full_refresh_hour_et, minute=30, second=0, microsecond=0)
    lf = last_job("ingest_full", ok_only=False)
    if now_et >= full_at and (lf is None or lf < full_at):
        jobs.append("ingest_full")
    elif li is None or datetime.now(timezone.utc) - li >= timedelta(minutes=cfg.ingest_interval_min):
        jobs.append("ingest")
    b_at = now_et.replace(hour=cfg.briefing_hour_et, minute=0, second=0, microsecond=0)
    if now_et >= b_at:
        with session() as s:
            have = s.scalar(select(Briefing.status).where(Briefing.briefing_date == now_et.date()))
        lb = last_job("briefing", ok_only=False)
        # one automatic attempt per hour until today's briefing exists (failures keep the previous one visible)
        if have not in ("ok", "partial") and (lb is None or datetime.now(timezone.utc) - lb > timedelta(hours=1)):
            jobs.append("briefing")
    rp_at = now_et.replace(hour=4, minute=30, second=0, microsecond=0)
    lrp = last_job("reprocess", ok_only=False)
    if now_et >= rp_at and (lrp is None or lrp < rp_at):
        jobs.append("reprocess")
    bk_at = now_et.replace(hour=3, minute=30, second=0, microsecond=0)
    lbk = last_job("backup", ok_only=False)
    if now_et >= bk_at and (lbk is None or lbk < bk_at):
        jobs.append("backup")
    return jobs


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    signal.signal(signal.SIGTERM, lambda *_: globals().__setitem__("_stop", True))
    signal.signal(signal.SIGINT, lambda *_: globals().__setitem__("_stop", True))
    conn = engine().connect()
    if not conn.execute(text("select pg_try_advisory_lock(424242)")).scalar():
        log.error("another GDI worker holds the lock; exiting")
        return
    with session() as s:  # jobs cut off by a previous stop/restart
        s.execute(text("update job_runs set status='interrupted', finished_at=now() where status='running'"))
    log.info("GDI worker started")
    from .briefing.generate import generate_briefing
    runners = {
        "ingest": lambda: ingest_cycle("schedule"),
        "ingest_full": lambda: ingest_cycle("full", full=True),
        "briefing": lambda: generate_briefing(trigger="schedule"),
        "backup": backup,
        "reprocess": reprocess_uncertain,
    }
    while not _stop:
        try:
            for job in due(datetime.now(ET)):
                if _stop:
                    break
                log.info("running %s", job)
                d = record_job(job, runners[job])
                log.info("%s done: %s", job, {k: v for k, v in d.items() if k != "trace"})
                gc.collect()
        except Exception:  # noqa: BLE001 - the loop itself must survive (e.g. database restart)
            log.exception("scheduler loop error")
        for _ in range(60):  # check every minute, wake promptly on SIGTERM
            if _stop:
                break
            time.sleep(1)
    log.info("GDI worker stopped")


if __name__ == "__main__":
    main()
