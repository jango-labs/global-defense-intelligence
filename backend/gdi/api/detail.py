"""Original-language evidence block for the article detail: provenance, original text, machine translation (labelled), verified facts."""
from sqlalchemy.orm import Session

from .. import extract
from ..models import Article, ArticleProvenance, DocumentTranslation


def evidence_block(s: Session, a: Article) -> dict:
    prov = s.get(ArticleProvenance, a.id)
    tr = s.get(DocumentTranslation, (a.id, "en"))
    lang = (prov.original_lang if prov else a.language) or "en"
    cur = extract.source_hash(a.title, a.feed_excerpt or "")
    ex = extract.extract(a.title, a.feed_excerpt or "", None, lang)
    return {
        "original": {"lang": lang, "title": a.title, "excerpt": a.feed_excerpt},
        "translation": ({"lang": "en", "label": "machine translation", "title": tr.title, "text": tr.text, "model": tr.model,
                         "stale": tr.source_hash != cur} if tr else None),
        "provenance": ({"channel": prov.channel, "robots_state": prov.robots_state, "http_status": prov.http_status, "licence": prov.licence,
                        "content_hash": prov.content_hash, "fetched_at": prov.fetched_at.isoformat(), "lang_confidence": prov.lang_confidence} if prov else None),
        "facts": [{k: v for k, v in f.items() if k != "method"} | {"verified_in_original": True} for f in ex["facts"]],
    }
