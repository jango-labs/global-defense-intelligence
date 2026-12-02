"""5C-2a: probe every candidate in backend/gdi/candidates.yaml and record the result in source_probes (live DB).
Usage: backend/.venv/bin/python scripts/probe_5c2.py [key ...]   Writes ~/GDIState/probe_5c2.json"""
import json, sys
sys.path.insert(0, "backend")
import logging
logging.basicConfig(level=logging.INFO, format="%(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
from pathlib import Path
from gdi.ingest.discover import probe_candidates
res = probe_candidates(sys.argv[1:] or None)
out = [{"key": p.source_key, "channel": p.channel, "url": p.url, "robots": p.robots_state, "status": p.http_status, "items": p.items_found,
        "newest": p.newest_item_at.isoformat() if p.newest_item_at else None, "decision": p.decision, "reason": p.reason} for p in res]
(Path.home() / "GDIState" / "probe_5c2.json").write_text(json.dumps(out, indent=1))
from collections import Counter
print(Counter(o["decision"] for o in out), Counter(o["channel"] for o in out if o["decision"] == "adopt"))
