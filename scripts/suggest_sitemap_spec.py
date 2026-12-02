"""For each adopted sitemap probe, suggest a news-like url_include prefix (news|press|nyheder|nieuws|noticias|...) with >=8 URLs and an item dated within 30 days,
then fetch 2 sample pages to confirm a title is extractable. Prints candidate YAML lines for manual review (nothing is written to the registry).
Usage: backend/.venv/bin/python scripts/suggest_sitemap_spec.py [key ...]"""
import collections, re, sys
from datetime import datetime, timedelta, timezone
sys.path.insert(0, "backend")
from urllib.parse import urlsplit
from gdi.config import settings
from gdi.db import session
from gdi.ingest import channels, listing
from gdi.ingest.discover import load_candidates
from gdi.ingest.fetch import Fetcher
from gdi.ingest.probe import latest_probes

NEWS = re.compile(r"(?i)(news|press|media|nyheder|nyheter|nieuws|noticia|noticias|notizie|actualit|actu\b|presse|aktuell|aktualn|haber|berita|komunikat|stiri|vesti|comunicad|pressemeld|newsroom|stories|releases)")
cands = {c["key"]: c for c in load_candidates()}
with session() as s:
    lp = latest_probes(s)
keys = sys.argv[1:] or [k for k, v in lp.items() if v["decision"] == "adopt" and v["channel"] == "sitemap"]
cfg = settings()
f = Fetcher(cfg.user_agent, cfg.fetch_timeout_s, 2, cfg.per_host_min_interval_s)
now = datetime.now(timezone.utc)
for k in keys:
    url = lp[k]["url"]
    r = f.fetch(url, max_bytes=6 * 1048576)
    items, kids, _ = channels.parse_sitemap(r.content or b"", url)
    for kid in sorted(kids, reverse=True)[:2]:
        rk = f.fetch(kid, max_bytes=6 * 1048576)
        items += channels.parse_sitemap(rk.content or b"", kid)[0]
    best = None
    groups = collections.defaultdict(list)
    for i in items:
        path = urlsplit(i.url).path
        segs = [p for p in path.split("/") if p]
        for depth in (1, 2, 3):
            if len(segs) > depth and NEWS.search(segs[depth - 1]):
                groups["/" + "/".join(segs[:depth]) + "/"].append(i)
                break
    for pre, its in groups.items():
        dated = [i.published for i in its if i.published]
        if len(its) >= 8 and dated and max(dated) > now - timedelta(days=30):
            sc = len(its)
            if not best or sc > best[0]:
                best = (sc, pre, its, max(dated))
    if not best:
        print(f"# {k}: no news-like prefix with >=8 recent URLs ({len(items)} URLs)")
        continue
    sc, pre, its, nw = best
    its.sort(key=lambda i: i.published or now, reverse=True)
    titles = []
    for i in its[:2]:
        rr = f.fetch(i.url, accept="text/html", max_bytes=1048576)
        m = listing.page_meta(rr.content.decode("utf-8", "replace")) if rr.content else {}
        titles.append((m.get("title"), bool(m.get("when") or i.published)))
    c = cands[k]
    print(f"# {k} [{c['country']}/{c['lang']}/{c['class']}] {sc} URLs under {pre}, newest {nw.date()}; sample titles: {titles}")
    print(f"  spec: {{url: {url}, url_include: \"{re.escape(pre)}.+\"}}")
