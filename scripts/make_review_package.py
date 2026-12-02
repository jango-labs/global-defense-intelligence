"""Build the 100-item human-review package from the labelled sample.
Priority: ambiguous > rules disagree with the proposed label > high-impact (procurement/contract/budget terms) > multilingual. At least 60 non-English.
Everything machine-made is labelled: proposed labels are model-assisted (Claude), translations are machine translation (local qwen), neither is verified."""
import csv, json, re, sys
sys.path.insert(0, "backend")
from sqlalchemy import text
from gdi.db import session
from gdi import relevance2, translate

lab = {l["id"]: l for l in json.load(open("docs/eval/relevance_labels.json"))["labels"]}
with session() as s:
    rows = s.execute(text("""select a.id, a.title, coalesce(a.feed_excerpt,'') exc, a.language, a.primary_iso2 c, a.canonical_url url, x.key src, x.kind, x.filter_relevance fr
                             from articles a join sources x on x.id=a.source_id where a.id = any(:ids)"""), {"ids": list(lab)}).mappings().all()
HI = re.compile(r"(?i)contract|contrato|contrat|vertrag|kontrakt|sözleşme|procure|adquisici|beschaff|tender|budget|presupuesto|haushalt|billion|million|milj|milyon|milhões|millones|f-?35|submarin|frigat|fragata|missile|misil")
scored = []
for r in rows:
    l = lab[r["id"]]
    d = relevance2.score(r["title"], r["exc"], r["language"], relevance2.source_prior(r["kind"], r["fr"]))
    disagree = d["relevant"] != bool(l["label"])
    pri = (3 if l["ambiguous"] else 0) + (3 if disagree else 0) + (2 if HI.search(r["title"] + " " + r["exc"]) else 0) + (1.5 if r["language"] != "en" else 0) + (1 if d["uncertain"] else 0)
    reasons = [x for x, c in (("labeller flagged ambiguous", l["ambiguous"]), ("rules disagree with the proposed label", disagree), ("score near threshold", d["uncertain"]),
                              ("high-impact terms (procurement/contract/budget/major platform)", bool(HI.search(r["title"] + " " + r["exc"]))), ("non-English", r["language"] != "en")) if c]
    scored.append((pri, r, l, d, reasons))
scored.sort(key=lambda x: (-x[0], x[1]["id"]))
pick, nonen = [], 0
for item in scored:
    if len(pick) >= 100:
        break
    pick.append(item)
if sum(1 for p in pick if p[1]["language"] != "en") < 60:
    en = [p for p in pick if p[1]["language"] == "en"]; others = [p for p in scored[100:] if p[1]["language"] != "en"]
    need = 60 - sum(1 for p in pick if p[1]["language"] != "en")
    drop = en[-need:]
    pick = [p for p in pick if p not in drop] + others[:need]
out = []
for n, (pri, r, l, d, reasons) in enumerate(pick, 1):
    tr = None
    if r["language"] != "en":
        try:
            t, model, why = translate.translate_text(r["title"], r["exc"])
            tr = t and {"title": t["title"], "text": t["text"], "model": model}
        except Exception:
            tr = None
    out.append({"n": n, "article_id": r["id"], "language": r["language"], "country": r["c"], "source": r["src"], "url": r["url"],
                "original_title": r["title"], "original_excerpt": r["exc"][:400],
                "machine_translation_title": tr and tr["title"] or "", "machine_translation_excerpt": tr and tr["text"] or "",
                "proposed_label": "defence-relevant" if l["label"] else "not defence-relevant", "proposed_by": "model-assisted labeller (Claude); NOT human-verified",
                "rules_v2_decision": "defence-relevant" if d["relevant"] else "not defence-relevant", "rules_v2_score": d["score"],
                "why_in_this_package": "; ".join(reasons), "reviewer_label": "", "reviewer_note": ""})
with open("docs/review/PHASE5C2_HUMAN_REVIEW.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
with open("docs/review/PHASE5C2_HUMAN_REVIEW.md", "w") as f:
    f.write("# Phase 5C-2 human-review package (100 items)\n\nPlease fill `reviewer_label` (defence-relevant / not defence-relevant) and an optional note in `PHASE5C2_HUMAN_REVIEW.csv`.\n"
            "Proposed labels are **model-assisted and not human-verified**; translations are **machine translation** by the local model. Original text is shown first and is the evidence.\n\n"
            "Rubric: defence-relevant = armed forces, military capability, defence policy, defence procurement or industry, military operations or security assistance; "
            "not = civil, ceremonial, community, sport, education, HR/admin or general news without a defence-capability angle.\n\n")
    for o in out:
        f.write(f"## {o['n']}. [{o['language']}/{o['country']}] {o['source']}\n- Original: **{o['original_title']}** — {o['original_excerpt'][:240]}\n")
        if o["machine_translation_title"]:
            f.write(f"- Machine translation: {o['machine_translation_title']} — {o['machine_translation_excerpt'][:240]}\n")
        f.write(f"- Proposed: {o['proposed_label']} (rules v2: {o['rules_v2_decision']}, {o['rules_v2_score']})\n- Why here: {o['why_in_this_package']}\n- Link: {o['url']}\n\n")
print(len(out), "items;", sum(1 for o in out if o["language"] != "en"), "non-English;", sum(1 for o in out if o["machine_translation_title"]), "with translation")
