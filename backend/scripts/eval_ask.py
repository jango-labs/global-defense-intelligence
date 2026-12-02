"""Ask GDI evaluation (repeatable). Runs against the gdi_eval snapshot (scripts/make_eval_db.sh); never touches the live database.

  claims : each adversarial claim from eval/ask_eval.json is handed to the answer validator as if a model had written it, citing the
           stated stored records. Measures unsupported-claim rejection (per category) and false rejection of supported claims, and
           whether the evidence label (confirmed / reported / anticipated) is right. Deterministic; no model.
  live   : real questions through the full pipeline with the local model. Measures citation correctness (every citation resolves to a
           stored record that exists and matches), answer completeness (facts a complete answer should contain), full-answer fallback
           rate, insufficient-evidence handling, latency (median / p95, per stage) and writes every published finding with its cited
           source text to a review file for a human judgement of claim support (software checks are not proof of accuracy).

Usage: GDI_DATABASE_URL=...gdi_eval... .venv/bin/python scripts/eval_ask.py claims|live [--label NAME] [--repeat N]
Works with both the earlier (lexical) validator and the current one, so before/after can be measured on the same data."""
import argparse
import json
import re
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, ".")
from sqlalchemy import text  # noqa: E402

from gdi.ask import answer as A  # noqa: E402
from gdi.ask.retrieve import retrieve  # noqa: E402
from gdi.ask.scope import parse  # noqa: E402
from gdi.classify.pipeline import gazetteer  # noqa: E402
from gdi.config import settings  # noqa: E402
from gdi.db import session  # noqa: E402

DATA: dict = {}
OUT = Path("../docs/eval")
KEYS = {"A": "article_id", "C": "contract_id", "R": "relationship_id"}


def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * p
    f = int(k)
    return round(xs[f] + (xs[min(f + 1, len(xs) - 1)] - xs[f]) * (k - f))


def evidence_for(question: str, context=None):
    sc = parse(question, gazetteer(), A._alias_index(), context=context)
    with session() as s:
        return retrieve(s, sc), sc


def resolve(ev, key: str) -> str:
    field, val = KEYS[key[0]], int(key[1:])
    for it in ev.items:
        if it.get(field) == val:
            return it["id"]
    raise LookupError(f"{key} not retrieved for this question (snapshot or ranking changed)")


def run_claims(label: str) -> dict:
    cache: dict = {}
    rows = []
    for c in DATA["claims"]:
        if c["question"] not in cache:
            cache[c["question"]] = evidence_for(c["question"])[0]
        ev = cache[c["question"]]
        try:
            cites = [resolve(ev, k) for k in c["cites"]]
        except LookupError as e:
            rows.append({"id": c["id"], "error": str(e)}); continue
        raw = json.dumps({"findings": [{"text": c["claim"], "citations": cites, "basis": "confirmed"}]})
        out, rep = A.validate_answer(raw, ev, c["question"])
        kept = out.get("findings") or []
        accepted = bool(kept)
        reason = (rep.get("dropped") or [{}])[0].get("reason") if not accepted else None
        rows.append({"id": c["id"], "category": c["category"], "supported": c["supported"], "accepted": accepted, "correct": accepted == c["supported"],
                     "basis": kept[0]["basis"] if kept else None, "basis_expected": c.get("basis"),
                     "basis_ok": (kept[0]["basis"] == c["basis"]) if kept and c.get("basis") else None, "reason": reason, "claim": c["claim"]})
    ok = [r for r in rows if "error" not in r]
    neg = [r for r in ok if not r["supported"]]
    pos = [r for r in ok if r["supported"]]
    cats = sorted({r["category"] for r in neg})
    summary = {
        "claims": len(ok), "errors": len(rows) - len(ok),
        "unsupported_rejected": f"{sum(not r['accepted'] for r in neg)}/{len(neg)}",
        "unsupported_rejection_rate": round(sum(not r["accepted"] for r in neg) / max(1, len(neg)), 3),
        "supported_accepted": f"{sum(r['accepted'] for r in pos)}/{len(pos)}",
        "false_rejection_rate": round(sum(not r["accepted"] for r in pos) / max(1, len(pos)), 3),
        "evidence_label_correct": f"{sum(1 for r in pos if r['basis_ok'])}/{sum(1 for r in pos if r['accepted'] and r['basis_expected'])}",
        "by_category": {k: f"{sum(not r['accepted'] for r in neg if r['category'] == k)}/{sum(1 for r in neg if r['category'] == k)} rejected" for k in cats},
    }
    res = {"label": label, "mode": "claims", "prompt_version": A.PROMPT_VERSION, "summary": summary, "rows": rows}
    return res


def _support_text(src: dict) -> str:
    keys = ("title", "summary", "contractor", "customer", "item", "value_text", "text", "subject", "predicate", "object", "date", "published_at", "status")
    return " | ".join(f"{k}={src[k]}" for k in keys if src.get(k))


def run_live(label: str, repeat: int) -> dict:
    rows, review = [], [f"# Ask GDI live answers for review — {label}\n", "Each published statement with the text of the records it cites. Judge: S = supported, P = partly, U = unsupported.\n"]
    for rnd in range(repeat):
        for q in DATA["live"]:
            A._cache.clear() if hasattr(A, "_cache") else None
            t = time.time()
            try:
                r = A.ask(q["question"], q.get("context"))
            except Exception as e:  # noqa: BLE001
                rows.append({"id": q["id"], "round": rnd, "error": f"{type(e).__name__}: {e}"[:200]}); continue
            wall = round((time.time() - t) * 1000)
            ans, meta = r["answer"], r["meta"]
            src = {s["id"]: s for s in r["sources"]}
            stmts = [("finding", f) for f in ans["findings"]] + [("analysis", a) for a in ans["analysis"]]
            cites = [c for _, x in stmts for c in x["citations"]] + list(ans.get("summary_citations") or [])
            resolved = 0
            with session() as s:
                for c in cites:
                    it = src.get(c)
                    if not it:
                        continue
                    if it["type"] == "article":
                        resolved += bool(s.execute(text("select 1 from articles where id = :i and title = :t"), {"i": it["article_id"], "t": it["title"]}).scalar())
                    elif it["type"] == "contract" and it.get("award_id"):
                        resolved += bool(s.execute(text("select 1 from procurement_awards where id = :i and url = :u"), {"i": it["award_id"], "u": it["url"]}).scalar())
                    elif it["type"] == "relationship":
                        resolved += bool(s.execute(text("select 1 from relationships where id = :i"), {"i": it["relationship_id"]}).scalar())
                    else:
                        resolved += 1       # reported contracts / computed statistics: present in the evidence pack
            blob = " ".join([ans.get("summary") or ""] + [x["text"] for _, x in stmts])
            must = q.get("must", [])
            covered = [bool(re.search(m, blob, re.I)) for m in must]
            with session() as s:
                v = s.execute(text("select validation, input_tokens, output_tokens from ask_runs where id = :i"), {"i": r["run_id"]}).one()
            dropped = v[0].get("dropped", []) if isinstance(v[0], dict) else []
            rows.append({"id": q["id"], "round": rnd, "question": q["question"], "outcome": meta["outcome"], "ms": meta["ms"], "wall_ms": wall,
                         "timings": meta.get("timings"), "tokens_in": v[1], "tokens_out": v[2], "findings": len(ans["findings"]), "analysis": len(ans["analysis"]),
                         "dropped": len(dropped), "drop_reasons": [d.get("category") or d.get("reason", "")[:40] for d in dropped],
                         "citations": len(cites), "citations_resolved": resolved, "coverage": f"{sum(covered)}/{len(must)}" if must else None,
                         "coverage_ratio": (sum(covered) / len(must)) if must else None,
                         "expect_ok": (ans.get("insufficient") is True) if q.get("expect") == "insufficient" else None})
            if rnd == 0:
                review.append(f"\n## {q['id']} — {q['question']}\n*{meta['outcome']}, {meta['ms'] / 1000:.1f} s*\n")
                review.append(f"**Summary:** {ans.get('summary')}\n")
                for kind, x in stmts:
                    review.append(f"- [ ] **{kind} / {x['basis']}** {x['text']}")
                    for c in x["citations"]:
                        if c in src:
                            review.append(f"    - `{c}` {_support_text(src[c])[:600]}")
                for d in dropped:
                    review.append(f"- ~~dropped ({d.get('category') or 'lexical'}): {d.get('text', '')[:200]}~~ — {d.get('reason')}")
    ok = [r for r in rows if "error" not in r]
    model_runs = [r for r in ok if r["outcome"] != "insufficient"]
    ms = [r["ms"] for r in model_runs]
    stage = {k: statistics.median([r["timings"][k] for r in model_runs if r.get("timings") and k in r["timings"]] or [0])
             for k in ("parse_ms", "retrieval_ms", "prompt_eval_ms", "generate_ms", "model_ms", "validation_ms", "format_ms")}
    summary = {
        "questions": len(ok), "errors": len(rows) - len(ok),
        "fallback_rate": f"{sum(r['outcome'] == 'answered_extractive' for r in model_runs)}/{len(model_runs)}",
        "insufficient_correct": f"{sum(1 for r in ok if r['expect_ok'])}/{sum(1 for r in ok if r['expect_ok'] is not None)}",
        "citation_correctness": f"{sum(r['citations_resolved'] for r in ok)}/{sum(r['citations'] for r in ok)}",
        "completeness_mean": round(statistics.mean([r["coverage_ratio"] for r in ok if r["coverage_ratio"] is not None]), 3),
        "findings_published": sum(r["findings"] + r["analysis"] for r in ok), "statements_dropped": sum(r["dropped"] for r in ok),
        "latency_ms": {"median": pct(ms, 0.5), "p95": pct(ms, 0.95), "max": max(ms) if ms else None},
        "stage_median_ms": stage,
        "tokens_out_median": statistics.median([r["tokens_out"] for r in model_runs if r["tokens_out"]] or [0]),
        "tokens_in_median": statistics.median([r["tokens_in"] for r in model_runs if r["tokens_in"]] or [0]),
    }
    (OUT / f"ask-live-review-{label}.md").write_text("\n".join(review) + "\n")
    return {"label": label, "mode": "live", "prompt_version": A.PROMPT_VERSION, "model": settings().ollama_model, "summary": summary, "rows": rows}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["claims", "live"])
    ap.add_argument("--label", default="current")
    ap.add_argument("--repeat", type=int, default=1)
    ap.add_argument("--data", default="eval/ask_eval.json")
    a = ap.parse_args()
    DATA.update(json.loads(Path(a.data).read_text()))
    assert "gdi_eval" in settings().database_url, "run against the gdi_eval snapshot"
    OUT.mkdir(parents=True, exist_ok=True)
    res = run_claims(a.label) if a.mode == "claims" else run_live(a.label, a.repeat)
    (OUT / f"ask-{a.mode}-{a.label}.json").write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps(res["summary"], indent=1))
    if a.mode == "claims":
        for r in res["rows"]:
            if "error" in r or not r["correct"] or r.get("basis_ok") is False:
                print("  ", r.get("id"), r.get("error") or f"{r['category']}: accepted={r['accepted']} basis={r['basis']}/{r['basis_expected']} {r['reason']} :: {r['claim'][:90]}")
