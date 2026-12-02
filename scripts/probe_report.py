"""Render the latest discovery probes (source_probes + candidates.yaml) as the Markdown block used in docs/SOURCES.md.
Usage: backend/.venv/bin/python scripts/probe_report.py > /tmp/probe_report.md"""
import sys
sys.path.insert(0, "backend")
from gdi.db import session
from gdi.ingest.discover import load_candidates
from gdi.ingest.probe import latest_probes

cands = {c["key"]: c for c in load_candidates()}
with session() as s:
    lp = latest_probes(s)
rows = []
for k, c in cands.items():
    p = lp.get(k)
    rows.append((p["decision"] if p else "not-probed", k, c["country"], c["lang"], c["class"], p["channel"] if p else "-", p["reason"] if p else "not probed yet"))
order = {"adopt": 0, "retry": 1, "reject": 2, "not-probed": 3}
rows.sort(key=lambda r: (order[r[0]], r[2], r[1]))
from collections import Counter
cnt = Counter(r[0] for r in rows)
print(f"Probed {len(rows)} candidates: {dict(cnt)}\n")
print("| Decision | Key | Country | Lang | Class | Channel | Reason |\n|---|---|---|---|---|---|---|")
for d, k, co, la, cl, ch, why in rows:
    print(f"| {d} | `{k}` | {co} | {la} | {cl} | {ch} | {why.replace('|', '/')[:220]} |")
