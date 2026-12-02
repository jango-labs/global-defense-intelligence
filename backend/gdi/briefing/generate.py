"""Daily global defense briefing (format v2: synthesized developments; see v2.py).

Selection and structure are deterministic (ranked, de-duplicated, diversity-constrained stored articles), so every
statement in the overview, regional, domain and industry sections is the cited article's own headline/summary.
A model is used only for the two synthesis sections (strategic implications, inferred procurement signals); each of
its statements must cite the numbered items it was given and may not introduce numbers or names absent from them.
Anything that fails validation is dropped. If generation fails, the previous briefing stays in place."""
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import and_, delete, exists, select
from sqlalchemy.orm import selectinload

from ..classify import ai
from ..config import settings
from ..db import session
from ..models import AiRun, Article, ArticleEntity, Briefing, BriefingCitation, Country, Entity
from .common import CONFIRMED_RE, ITEM_REF, _call, _validate, first_sentence, synthesize, synthesize_analysis  # noqa: F401
from .v2 import build_sections

ET = ZoneInfo("America/New_York")
REGIONS = ["NORTH_AMERICA", "EUROPE_NATO", "ASIA_PACIFIC", "MIDDLE_EAST", "AFRICA", "LATIN_AMERICA"]
DOMAINS = ["air", "land", "sea", "space", "cyber_ai"]
PROMPT_VERSION = "brief-2.0"
PARTNER_RE = re.compile(r"partnership|partner(s|ed)? with|teaming|team(s|ed)? (up )?with|joint venture|MoU|memorandum|agreement|collaborat", re.I)
MERGER_RE = re.compile(r"merger|merge[sd]?|acquires|acquired|acquisition of|to acquire|buyout|takeover|takes over|stake in", re.I)
PROGRAM_TYPES = {"research_development", "technology", "procurement", "contract_award"}


class Builder:
    def __init__(self):
        self.cites: dict[int, int] = {}

    def n(self, a: Article) -> int:
        if a.id not in self.cites:
            self.cites[a.id] = len(self.cites) + 1
        return self.cites[a.id]

    def point(self, a: Article, basis: str | None = None) -> dict:
        summ = first_sentence(a.ai_summary or a.feed_excerpt)
        txt = a.title.rstrip(".") + "." + (f" {summ}" if summ and summ.lower()[:40] != a.title.lower()[:40] else "")
        p = {"text": txt, "cites": [self.n(a)]}
        if basis:
            p["basis"] = basis
        return p


def pick(arts, k, key=None, cap_per: int | None = None, seen: set | None = None):
    out, per = [], defaultdict(int)
    for a in arts:
        if seen is not None and a.id in seen:
            continue
        if cap_per and key and per[key(a)] >= cap_per:
            continue
        out.append(a)
        if key:
            per[key(a)] += 1
        if len(out) >= k:
            break
    return out


def generate_briefing(trigger: str = "schedule", now: datetime | None = None, use_model: bool = True) -> dict:
    now = now or datetime.now(timezone.utc)
    bdate = now.astimezone(ET).date()
    try:
        return _generate(trigger, now, bdate, use_model)
    except Exception as e:
        with session() as s:  # keep any previous good briefing; only record a failure if there is nothing for today
            existing = s.scalar(select(Briefing).where(Briefing.briefing_date == bdate))
            if existing is None:
                s.add(Briefing(briefing_date=bdate, window_start=now - timedelta(hours=24), window_end=now, status="failed",
                               generator="-", error=f"{type(e).__name__}: {str(e)[:300]}", trigger=trigger))
            elif existing.status == "failed":
                existing.error = f"{type(e).__name__}: {str(e)[:300]}"
        raise


def _generate(trigger: str, now: datetime, bdate, use_model: bool) -> dict:
    with session() as s:
        countries = list(s.scalars(select(Country)))
        regions = {c.iso2: c.region_code for c in countries}
        names = {c.iso2: c.name for c in countries}
        hours = 24
        base = and_(Article.duplicate_of.is_(None), Article.classification_status == "classified")
        while True:
            start = now - timedelta(hours=hours)
            arts = list(s.scalars(select(Article).where(base, Article.published_at > start, Article.published_at <= now)
                                  .options(selectinload(Article.domains), selectinload(Article.source), selectinload(Article.countries))
                                  .order_by(Article.relevance.desc().nulls_last(), Article.published_at.desc())))
            if len(arts) >= 15 or hours >= 72:
                break
            hours += 24
        if not arts:
            raise RuntimeError("no classified articles in the last 72 hours; ingestion may be failing")
        seen, uniq = set(), []
        for a in arts:  # one record per story
            if a.title_key not in seen:
                seen.add(a.title_key); uniq.append(a)
        arts = uniq
        ents: dict[int, set[str]] = defaultdict(set)
        # only specific entities link stories: services/agencies/technologies (e.g. "Royal Navy") are too broad to mean "same development"
        for aid, name in s.execute(select(ArticleEntity.article_id, Entity.name).join(Entity).where(
                ArticleEntity.article_id.in_([a.id for a in arts]), Entity.kind.in_(("contractor", "program", "platform")))):
            ents[aid].add(name)
        B = Builder()
        sections, generator, stats = build_sections(arts, ents, regions, names, B.n, use_model, hours)
        status = "ok"
        if use_model and (not sections["implications"] or stats.get("synthesis_failed", 0) > stats.get("synthesized", 0)):
            status = "partial"
        s.add(AiRun(task="briefing", provider=generator.split(":")[0].replace("rules + ", "") if ":" in generator else "none",
                    model=generator.split(":")[-1] if ":" in generator else "-", prompt_version=PROMPT_VERSION, ok=status == "ok",
                    outcome=json.dumps(dict(stats))[:300]))
        old = s.scalar(select(Briefing).where(Briefing.briefing_date == bdate))
        if old is not None:  # replace only once the new briefing is complete
            s.execute(delete(BriefingCitation).where(BriefingCitation.briefing_id == old.id))
            s.delete(old)
            s.flush()
        b = Briefing(briefing_date=bdate, generated_at=datetime.now(timezone.utc), window_start=now - timedelta(hours=hours), window_end=now,
                     status=status, generator=generator, article_count=len(B.cites), sections=sections, trigger=trigger)
        s.add(b)
        s.flush()
        for aid, n in B.cites.items():
            s.add(BriefingCitation(briefing_id=b.id, n=n, article_id=aid))
        return {"briefing_date": bdate.isoformat(), "status": status, "generator": generator, "citations": len(B.cites), "window_hours": hours,
                "executive": len(sections["executive"]), "implications": len(sections["implications"]), "trends": len(sections["trends"]),
                "synthesis": dict(stats), "notes": sections["meta"]["notes"][:5]}
