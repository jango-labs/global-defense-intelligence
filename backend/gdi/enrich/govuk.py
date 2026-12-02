"""GOV.UK Content API (authorised public API; content under the Open Government Licence v3.0, which permits storage and reuse
with attribution). Adds the full text of UK Ministry of Defence announcements already ingested from the official Atom feed."""
import html
import re
import time

import httpx
from sqlalchemy import select

from ..config import settings
from ..db import session
from ..models import Article, ArticleText, IngestionError, Source

LICENSE = "Open Government Licence v3.0 (GOV.UK)"


def html_to_text(h: str) -> str:
    h = re.sub(r"(?is)<(script|style).*?</\1>", " ", h)
    h = re.sub(r"(?i)</(p|li|h\d|div|tr)>", "\n", h)
    t = html.unescape(re.sub(r"<[^>]+>", " ", h))
    t = re.sub(r"[ \t]+", " ", t)
    return re.sub(r"\n\s*\n+", "\n", t).strip()


def run(limit: int = 60, sleep=time.sleep) -> dict:
    done = failed = 0
    with session() as s:
        rows = s.execute(select(Article.id, Article.raw_meta).join(Source).where(Source.key == "ukmod")
                         .where(~Article.id.in_(select(ArticleText.article_id))).order_by(Article.published_at.desc()).limit(limit)).all()
    with httpx.Client(headers={"User-Agent": settings().user_agent}, timeout=30, follow_redirects=True) as c:
        for aid, meta in rows:
            link = (meta or {}).get("link") or ""
            if "gov.uk/" not in link:
                continue
            api = "https://www.gov.uk/api/content" + link.split("gov.uk", 1)[1].split("?")[0]
            try:
                r = c.get(api)
                r.raise_for_status()
                body = (r.json().get("details") or {}).get("body") or ""
                text = html_to_text(body)[:30000] if isinstance(body, str) else ""
                if len(text) < 80:
                    continue
                with session() as s:
                    s.merge(ArticleText(article_id=aid, text=text, license=LICENSE, source_url=api, method="govuk-content-api"))
                    s.execute(Article.__table__.update().where(Article.id == aid).values(kg_version=None))  # re-extract with full text
                done += 1
            except (httpx.HTTPError, ValueError) as e:
                failed += 1
                with session() as s:
                    s.add(IngestionError(kind="api", message=f"govuk content {api[:120]}: {type(e).__name__}"))
            sleep(0.5)
    return {"enriched": done, "failed": failed, "candidates": len(rows)}
