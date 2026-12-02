"""Evaluate relevance v2 against the labelled sample. Labels are model-assisted (not human-verified); results say so.
Usage: eval_relevance.py [dev|heldout|all] [--model]"""
import json, sys, collections
sys.path.insert(0, "backend")
from sqlalchemy import text
from gdi.db import session
from gdi import relevance2

split = sys.argv[1] if len(sys.argv) > 1 else "all"
use_model = "--model" in sys.argv
lab = json.load(open("docs/eval/relevance_labels.json"))
labels = {l["id"]: l for l in lab["labels"] if split == "all" or l["split"] == split}
with session() as s:
    rows = s.execute(text("""select a.id, a.title, coalesce(a.feed_excerpt,'') exc, a.language, a.primary_iso2 c, x.kind, x.filter_relevance fr,
                             (select count(*) from article_entities ae where ae.article_id=a.id) kg from articles a join sources x on x.id=a.source_id
                             where a.id = any(:ids)"""), {"ids": list(labels)}).mappings().all()
REGION = {}
def prf(pairs):
    tp = sum(1 for p, y in pairs if p and y); fp = sum(1 for p, y in pairs if p and not y); fn = sum(1 for p, y in pairs if not p and y)
    pr = tp / (tp + fp) if tp + fp else None; rc = tp / (tp + fn) if tp + fn else None
    return {"n": len(pairs), "precision": pr and round(pr, 3), "recall": rc and round(rc, 3), "tp": tp, "fp": fp, "fn": fn}
res = []; errs = []
for r in rows:
    d = relevance2.decide(r["title"], r["exc"], r["language"], relevance2.source_prior(r["kind"], r["fr"]), 0, use_model=use_model)
    y = bool(labels[r["id"]]["label"]); res.append((d["relevant"], y, r["language"], r["c"], labels[r["id"]]["ambiguous"]))
    if d["relevant"] != y:
        errs.append((r["id"], y, d["score"], r["language"], r["title"][:80], d["layers"]["rules"]["neg_terms"][:2], d["layers"]["rules"]["pos_terms"][:2]))
out = {"split": split, "model_tiebreak": use_model, "label_status": "model-assisted; not human-verified", "overall": prf([(a, b) for a, b, *_ in res])}
by = collections.defaultdict(list)
for p, y, lang, c, amb in res:
    by[lang].append((p, y))
out["by_language"] = {k: prf(v) for k, v in sorted(by.items())}
out["unambiguous_only"] = prf([(p, y) for p, y, _, _, amb in res if not amb])
print(json.dumps(out, indent=1))
if "--errors" in sys.argv:
    for e in errs: print(e)
