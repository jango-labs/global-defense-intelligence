"""Apply classification to stored articles. Step order per article: normalize (done at ingest) -> countries ->
domains -> entities -> type -> relevance -> store with provenance. AI runs afterwards, in small batches, only where
it adds value (summaries for items with enough feed text; domain fallback for items the rules could not place),
and never twice for unchanged input (ai_input_hash)."""
import hashlib
import logging
from datetime import datetime, timezone

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from ..config import settings
from ..db import session
from ..models import AiRun, Article, ArticleCountry, ArticleDomain, ArticleEntity, Country, Entity, Source
from . import ai
from .gazetteer import Gazetteer
from .rules import VERSION, SourceMeta, classify

log = logging.getLogger("gdi.classify")
_gz: Gazetteer | None = None


def gazetteer() -> Gazetteer:
    global _gz
    if _gz is None:
        with session() as s:
            _gz = Gazetteer({c.iso2: c.name for c in s.scalars(select(Country))})
    return _gz


def _src_meta(src: Source) -> SourceMeta:
    return SourceMeta(kind=src.kind, home_iso2=src.home_iso2, hint_domains=list(src.hint_domains or []), us_centric=src.us_centric,
                      general_interest=src.filter_relevance)


def classify_pending(limit: int = 2000, reclassify: bool = False) -> dict:
    gz = gazetteer()
    done = uncertain = 0
    with session() as s:
        q = select(Article).order_by(Article.id).limit(limit)
        q = q.where(Article.classifier_version.is_distinct_from(VERSION)) if reclassify else q.where(Article.classification_status == "pending")
        arts = list(s.scalars(q))
        for a in arts:
            c = classify(gz, a.title, a.feed_excerpt, _src_meta(a.source))
            s.execute(delete(ArticleCountry).where(ArticleCountry.article_id == a.id))
            # rule-based domains replace earlier ones; an AI-assigned domain survives only while the rules still find none
            s.execute(delete(ArticleDomain).where(ArticleDomain.article_id == a.id, ArticleDomain.method != "ai") if not c.domains
                      else delete(ArticleDomain).where(ArticleDomain.article_id == a.id))
            for k in c.countries:
                s.add(ArticleCountry(article_id=a.id, iso2=k["iso2"], role=k["role"], score=k["score"], method=k["method"]))
            for d in c.domains:
                s.add(ArticleDomain(article_id=a.id, domain=d["domain"], score=d["score"], method=d["method"]))
            a.primary_iso2 = c.primary_iso2
            a.scope = c.scope
            a.region_codes = c.region_codes
            a.article_type = c.article_type
            a.relevance = c.relevance
            a.relevance_basis = c.relevance_basis | {"notes": c.notes, "defense_signal": c.defense_signal}
            a.confidence = c.confidence
            kept_ai = not c.domains and s.scalar(select(ArticleDomain.domain).where(ArticleDomain.article_id == a.id, ArticleDomain.method == "ai").limit(1))
            a.classification_status = "classified" if kept_ai and (c.primary_iso2 or c.scope != "global") else c.status
            a.classifier_version = VERSION
            a.classified_at = datetime.now(timezone.utc)
            a.kg_version = None  # entities/relationships are (re)extracted by the knowledge-graph step (gdi.kg.store)
            done += 1
            uncertain += c.status == "uncertain"
    return {"classified": done, "uncertain": uncertain}


def ai_pass(batch: int | None = None) -> dict:
    """Summaries + domain fallback for a bounded batch, newest first. Safe to run repeatedly."""
    cfg = settings()
    batch = batch or cfg.ai_batch
    stats = {"summaries": 0, "summary_rejected": 0, "domains": 0, "domain_rejected": 0, "skipped": 0, "errors": 0}
    if not cfg.ai_summaries:
        return stats | {"disabled": True}
    with session() as s:
        rows = list(s.scalars(select(Article).where(Article.duplicate_of.is_(None), Article.classification_status != "pending",
                                                    Article.ai_input_hash.is_(None), Article.language == "en")
                              .order_by(Article.published_at.desc()).limit(batch)))
        for a in rows:
            h = hashlib.sha256(f"{ai.PROMPT_VERSION}|{a.title}|{a.feed_excerpt}".encode()).hexdigest()
            summ, r, outcome = ai.summarize(a.title, a.feed_excerpt or "")
            if outcome.startswith("error"):
                stats["errors"] += 1
                s.add(AiRun(task="summary", article_id=a.id, provider="ollama", model=cfg.ollama_model, prompt_version=ai.PROMPT_VERSION, ok=False, outcome=outcome[:300]))
                break  # model unavailable: stop the batch, try again next cycle
            if r:
                s.add(AiRun(task="summary", article_id=a.id, provider=r.provider, model=r.model, prompt_version=ai.PROMPT_VERSION, ms=r.ms,
                            ok=summ is not None, outcome=outcome[:300], input_tokens=r.input_tokens, output_tokens=r.output_tokens))
            if summ:
                a.ai_summary, a.ai_summary_model, a.ai_summary_at = summ, f"{r.provider}:{r.model}", datetime.now(timezone.utc)
                stats["summaries"] += 1
            elif r:
                stats["summary_rejected"] += 1
            else:
                stats["skipped"] += 1
            # domain fallback only where the rules found none
            if not a.domains:
                doms, conf, r2, out2 = ai.classify_domains_ai(a.title, a.feed_excerpt or "")
                if r2:
                    s.add(AiRun(task="domain", article_id=a.id, provider=r2.provider, model=r2.model, prompt_version=ai.DOMAIN_PROMPT_VERSION, ms=r2.ms,
                                ok=bool(doms), outcome=out2[:300]))
                if doms:
                    for d in doms:
                        s.add(ArticleDomain(article_id=a.id, domain=d, score=round(conf * 3, 2), method="ai"))
                    a.classification_status = "classified" if a.primary_iso2 or a.scope != "global" else "uncertain"
                    a.relevance_basis = (a.relevance_basis or {}) | {"domain_by_ai": {"model": r2.model, "confidence": conf}}
                    stats["domains"] += 1
                else:
                    stats["domain_rejected"] += 1
            a.ai_input_hash = h
            s.flush()
    return stats
