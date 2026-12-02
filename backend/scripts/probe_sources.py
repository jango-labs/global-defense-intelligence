"""Probe candidate feed URLs: HTTP status, parse result, entry count, newest date, robots.txt permission.

Usage: .venv/bin/python scripts/probe_sources.py candidates.txt > probe.json
Each input line: <key> <url>   (lines starting with # ignored)
"""
import concurrent.futures as cf
import json
import sys
import time
import urllib.robotparser
from urllib.parse import urlsplit

import feedparser
import httpx

UA = "GDI-NewsReader/0.1 (personal research feed reader; respects robots.txt)"


def robots_ok(client: httpx.Client, url: str) -> tuple[bool | None, str]:
    parts = urlsplit(url)
    robots_url = f"{parts.scheme}://{parts.netloc}/robots.txt"
    try:
        r = client.get(robots_url, timeout=10)
    except Exception as e:  # noqa: BLE001
        return None, f"robots fetch failed: {type(e).__name__}"
    if r.status_code >= 400:
        return True, f"robots.txt {r.status_code} (none)"
    rp = urllib.robotparser.RobotFileParser()
    rp.parse(r.text.splitlines())
    return rp.can_fetch(UA, url), "robots.txt parsed"


def probe(key: str, url: str) -> dict:
    out: dict = {"key": key, "url": url}
    with httpx.Client(headers={"User-Agent": UA, "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, */*;q=0.5"}, follow_redirects=True, timeout=20) as c:
        out["robots_allowed"], out["robots_note"] = robots_ok(c, url)
        t = time.time()
        try:
            r = c.get(url)
        except Exception as e:  # noqa: BLE001
            out["error"] = f"{type(e).__name__}: {e}"[:200]
            return out
        out["status"] = r.status_code
        out["final_url"] = str(r.url)
        out["ms"] = int((time.time() - t) * 1000)
        out["content_type"] = r.headers.get("content-type", "")
        if r.status_code != 200:
            return out
        f = feedparser.parse(r.content)
        out["bozo"] = bool(f.bozo)
        out["entries"] = len(f.entries)
        out["title"] = f.feed.get("title")
        dates = [e.get("published_parsed") or e.get("updated_parsed") for e in f.entries]
        dates = [d for d in dates if d]
        if dates:
            out["newest"] = time.strftime("%Y-%m-%dT%H:%MZ", max(dates))
        if f.entries:
            e = f.entries[0]
            out["sample_title"] = e.get("title", "")[:120]
            out["has_summary"] = bool(e.get("summary"))
            out["has_media"] = bool(e.get("media_content") or e.get("media_thumbnail") or any(l.get("type", "").startswith("image") for l in e.get("links", [])))
    return out


if __name__ == "__main__":
    rows = [l.split() for l in open(sys.argv[1]) if l.strip() and not l.startswith("#")]
    with cf.ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda kv: probe(kv[0], kv[1]), rows))
    json.dump(res, sys.stdout, indent=1)
