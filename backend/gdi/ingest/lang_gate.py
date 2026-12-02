"""Language activation gate (Phase 5C-2d/e). Wave-2 languages (ru, uk, ar, zh, fa, hi, id, he) are registered but not ingested until their evaluation
has passed and they are listed in the `languages.active_wave2` setting. Already stored items are never removed when a language is (de)activated."""
from sqlalchemy import text

from ..market.lang import WAVE2

KEY = "languages.active_wave2"


def active_wave2(s) -> set[str]:
    v = s.execute(text("select value from settings where key = :k"), {"k": KEY}).scalar()
    return {x for x in (v or {}).get("languages", []) if x in WAVE2}


def inactive_languages(s) -> set[str]:
    return set(WAVE2) - active_wave2(s)


def activate(s, lang: str, evidence: str) -> None:
    """Record an activation with the evaluation that justified it (kept in the setting for audit)."""
    cur = s.execute(text("select value from settings where key = :k"), {"k": KEY}).scalar() or {"languages": [], "evidence": {}}
    if lang not in WAVE2:
        raise ValueError(f"{lang} is not a wave-2 language")
    cur["languages"] = sorted(set(cur.get("languages", [])) | {lang})
    cur.setdefault("evidence", {})[lang] = evidence
    s.execute(text("""insert into settings (key, value) values (:k, cast(:v as jsonb)) on conflict (key) do update set value = excluded.value, updated_at = now()"""),
              {"k": KEY, "v": __import__("json").dumps(cur)})
