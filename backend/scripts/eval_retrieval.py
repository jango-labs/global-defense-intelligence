"""Retrieval evaluation: PostgreSQL full-text (the Ask GDI retriever) vs embedding similarity (Ollama nomic-embed-text) vs hybrid (RRF).

Ground truth is an *oracle written independently of the search terms*: per question, a regular expression over title + excerpt that
captures the concept including paraphrases. Metric: recall@12 and precision@12 against oracle-relevant, de-duplicated articles.
Usage: .venv/bin/python scripts/eval_retrieval.py   (reads the live gdi database; writes nothing)"""
import json
import math
import re
import sys
import time

import httpx
from sqlalchemy import text

sys.path.insert(0, ".")
from gdi.ask.retrieve import retrieve  # noqa: E402
from gdi.ask.scope import parse  # noqa: E402
from gdi.classify.pipeline import gazetteer  # noqa: E402
from gdi.db import session  # noqa: E402
from gdi.kg.store import build_index  # noqa: E402

K = 12
EVAL = [
    ("Which countries are buying Apache helicopters?", r"apache|ah-64"),
    ("Underwater drones and uncrewed submarines", r"\buuv|unmanned underwater|uncrewed underwater|undersea drone|underwater drone|xluuv|autonomous submarine|undersea vehicle"),
    ("Counter-drone systems and air defence against drones", r"counter-drone|counter-uas|c-uas|anti-drone|drone defen|interceptor drone|shoot down drones"),
    ("Hypersonic weapons development", r"hypersonic|scramjet|glide vehicle|dark eagle|lrhw"),
    ("Artificial intelligence in military command and control", r"\bai\b|artificial intelligence|machine learning|c2\b|command and control|cjadc2|maven"),
    ("Submarine construction and shipyards", r"submarine|shipyard|electric boat|columbia-class|virginia-class|ssn"),
    ("Military satellites and space launch", r"satellite|launch|orbit|space force|starshield|spacex"),
    ("Ammunition and artillery shell production", r"ammunition|munitions? (production|plant|factory)|155 ?mm|artillery shell|shells"),
    ("Fighter jet procurement", r"fighter|f-35|f-16|rafale|gripen|typhoon|kf-21|su-57|j-20"),
    ("Defence budgets and spending increases", r"budget|spending|appropriation|ndaa|fiscal"),
    ("Naval exercises and drills", r"exercise|drill|wargame|maneuver|manoeuvre"),
    ("Electronic warfare and jamming", r"electronic warfare|jamming|jammer|\bew\b|spectrum"),
    ("Helicopter purchases", r"helicopter|apache|black hawk|chinook|s-92|nh90|mi-17|rotorcraft"),
    ("Cybersecurity threats to defense networks", r"cyber|hack|ransomware|zero trust|network security"),
    ("Laser and directed energy weapons", r"laser|directed energy|high-energy"),
    ("Arms exports and foreign military sales", r"export|foreign military sale|fms|arms sale|offset"),
]


def embed(texts: list[str]) -> list[list[float]]:
    out = []
    for i in range(0, len(texts), 32):
        r = httpx.post("http://127.0.0.1:11434/api/embed", json={"model": "nomic-embed-text", "input": texts[i:i + 32]}, timeout=120)
        r.raise_for_status()
        out += r.json()["embeddings"]
    return out


def cos(a, b):
    return sum(x * y for x, y in zip(a, b)) / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)) + 1e-9)


def main():
    with session() as s:
        rows = s.execute(text("""select id, title, coalesce(ai_summary, feed_excerpt, '') from articles
                                 where duplicate_of is null and classification_status <> 'pending' and language = 'en'""")).all()
        idx, _, _ = build_index(s)
    gz = gazetteer()
    ids = [r[0] for r in rows]
    docs = {r[0]: f"{r[1]}. {r[2]}" for r in rows}
    t = time.time()
    vecs = dict(zip(ids, embed([f"search_document: {docs[i][:1500]}" for i in ids])))
    embed_s = time.time() - t
    res = {"fts": [], "emb": [], "hybrid": []}
    for q, rx in EVAL:
        rel = {i for i in ids if re.search(rx, docs[i], re.I)}
        if not rel:
            continue
        sc = parse(q, gz, idx)
        with session() as s:
            ev = retrieve(s, sc)
        fts = [it["article_id"] for it in ev.items if it["type"] == "article"][:K]
        qv = embed([f"search_query: {q}"])[0]
        emb = [i for i, _ in sorted(((i, cos(qv, vecs[i])) for i in ids), key=lambda x: -x[1])[:K]]
        rrf = {}
        for rank, i in enumerate(fts):
            rrf[i] = rrf.get(i, 0) + 1 / (60 + rank)
        for rank, i in enumerate(emb):
            rrf[i] = rrf.get(i, 0) + 1 / (60 + rank)
        hyb = [i for i, _ in sorted(rrf.items(), key=lambda x: -x[1])[:K]]
        for name, got in (("fts", fts), ("emb", emb), ("hybrid", hyb)):
            hit = len(set(got) & rel)
            res[name].append({"q": q, "relevant": len(rel), "retrieved": len(got), "recall": hit / min(K, len(rel)), "precision": hit / max(1, len(got))})
    summary = {k: {"recall@12": round(sum(x["recall"] for x in v) / len(v), 3), "precision@12": round(sum(x["precision"] for x in v) / len(v), 3)} for k, v in res.items()}
    print(json.dumps({"articles": len(ids), "questions": len(res["fts"]), "embedding_seconds": round(embed_s, 1), "summary": summary,
                      "per_question": [{"q": a["q"], "relevant": a["relevant"], "fts": round(a["recall"], 2), "emb": round(b["recall"], 2), "hybrid": round(c["recall"], 2)}
                                       for a, b, c in zip(res["fts"], res["emb"], res["hybrid"])]}, indent=1))


if __name__ == "__main__":
    main()
