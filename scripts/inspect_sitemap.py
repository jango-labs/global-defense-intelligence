"""Helper for adopting a sitemap source: shows the path-prefix histogram, newest dates and a few sample URLs, so a `url_include` pattern can be chosen
and spot-checked. Read-only, polite (Fetcher). Usage: backend/.venv/bin/python scripts/inspect_sitemap.py <candidate-key> [<sitemap-url>]"""
import collections, re, sys
sys.path.insert(0, "backend")
from urllib.parse import urlsplit
from gdi.config import settings
from gdi.db import session
from gdi.ingest import channels
from gdi.ingest.fetch import Fetcher
from gdi.ingest.probe import latest_probes

key = sys.argv[1]
url = sys.argv[2] if len(sys.argv) > 2 else None
if not url:
    with session() as s:
        url = (latest_probes(s).get(key) or {}).get("url")
cfg = settings()
f = Fetcher(cfg.user_agent, cfg.fetch_timeout_s, 2, cfg.per_host_min_interval_s)
r = f.fetch(url, max_bytes=6 * 1048576)
items, kids, prob = channels.parse_sitemap(r.content or b"", url)
for kid in sorted(kids, reverse=True)[:2]:
    rk = f.fetch(kid, max_bytes=6 * 1048576)
    more, _, _ = channels.parse_sitemap(rk.content or b"", kid)
    items += more
print(url, len(items), prob)
h = collections.Counter()
newest = {}
for i in items:
    parts = [p for p in urlsplit(i.url).path.split("/") if p][:2]
    k = "/" + "/".join(parts)
    h[k] += 1
    if i.published and (k not in newest or i.published > newest[k]):
        newest[k] = i.published
for k, n in h.most_common(14):
    ex = next(i.url for i in items if urlsplit(i.url).path.startswith(k))
    print(f"{n:6d} {k:40s} newest={newest.get(k).date() if newest.get(k) else '-'}  e.g. {ex[:90]}")
