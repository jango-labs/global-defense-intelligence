"""Draw the 5C-2f relevance evaluation sample: stratified by language, spread across countries, deterministic (seeded). Writes JSONL for labelling."""
import json, random, sys
from sqlalchemy import text
sys.path.insert(0, "backend")
from gdi.db import session

QUOTA = {"en": 120, "es": 60, "pt": 50, "de": 40, "fr": 20, "nl": 20, "tr": 20, "it": 10, "pl": 4, "hu": 20, "hr": 15, "id": 12, "da": 9}
rnd = random.Random(52)
out = []
with session() as s:
    for lang, n in QUOTA.items():
        rows = s.execute(text("""select a.id, a.language, a.primary_iso2 c, x.key src, x.kind, x.filter_relevance f, a.title, left(coalesce(a.feed_excerpt,''),320) exc, a.relevance
                                 from articles a join sources x on x.id=a.source_id where a.language=:l and a.duplicate_of is null"""), {"l": lang}).mappings().all()
        rows = list(rows); rnd.shuffle(rows)
        # round-robin over countries/sources so one outlet cannot dominate
        by = {}
        for r in rows:
            by.setdefault(r["src"], []).append(r)
        pick = []
        while len(pick) < min(n, len(rows)):
            for k in list(by):
                if by[k] and len(pick) < n:
                    pick.append(by[k].pop())
                if not by[k]:
                    del by[k]
        out += [dict(r) for r in pick]
rnd.shuffle(out)
for i, r in enumerate(out):
    r["n"] = i + 1
with open("docs/eval/relevance_sample.jsonl", "w") as f:
    for r in out:
        f.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
print(len(out), len({r["c"] for r in out}), "countries")
