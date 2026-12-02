"""HTTP fetching for feeds: timeouts, retries with exponential backoff + jitter, per-host rate limiting,
robots.txt enforcement (cached), conditional GET (ETag / Last-Modified). Never bypasses blocks: a 401/403/429
or a robots disallow is reported as a failure, not retried around."""
import random
import threading
import time
import urllib.robotparser
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx

RETRYABLE = {408, 425, 500, 502, 503, 504}
MAX_BYTES = 8 * 1024 * 1024


@dataclass
class FetchResult:
    url: str
    status: int | None
    content: bytes | None = None
    etag: str | None = None
    last_modified: str | None = None
    not_modified: bool = False
    error_kind: str | None = None  # robots | http | timeout | network | too_large
    error: str | None = None
    attempts: int = 0


class HostLimiter:
    def __init__(self, min_interval: float):
        self.min_interval = min_interval
        self._last: dict[str, float] = {}
        self._host_interval: dict[str, float] = {}
        self._lock = threading.Lock()

    def set_interval(self, host: str, seconds: float) -> None:
        with self._lock:
            self._host_interval[host] = seconds

    def wait(self, host: str) -> None:
        while True:
            with self._lock:
                now = time.monotonic()
                nxt = self._last.get(host, 0) + self._host_interval.get(host, self.min_interval)
                if now >= nxt:
                    self._last[host] = now
                    return
                delay = nxt - now
            time.sleep(delay)


class RobotsCache:
    """robots.txt handling per RFC 9309: 2xx parsed; 4xx = "unavailable" (access allowed, configurable via
    deny_on_4xx); 5xx/unreachable = treated as disallow-all until the next check."""

    def __init__(self, ttl: float = 6 * 3600, deny_on_4xx: bool = False):
        self.ttl = ttl
        self.deny_on_4xx = deny_on_4xx
        self._c: dict[str, tuple[float, urllib.robotparser.RobotFileParser | None]] = {}
        self.reason: dict[str, str] = {}
        self.state: dict[str, str] = {}   # allowed | unavailable-4xx | error-5xx | unreachable (per origin; "disallowed" is per path, see can_fetch)
        self.sitemaps: dict[str, list[str]] = {}
        self._lock = threading.Lock()

    def crawl_delay(self, url: str, ua: str) -> float | None:
        p = urlsplit(url)
        hit = self._c.get(f"{p.scheme}://{p.netloc}")
        if not hit or hit[1] is None:
            return None
        try:
            d = hit[1].crawl_delay(ua)
            return float(d) if d is not None else None
        except (TypeError, ValueError):
            return None

    def allowed(self, client: httpx.Client, url: str, ua: str) -> bool:
        p = urlsplit(url)
        origin = f"{p.scheme}://{p.netloc}"
        with self._lock:
            hit = self._c.get(origin)
        if not hit or time.time() - hit[0] > self.ttl:
            rp: urllib.robotparser.RobotFileParser | None = urllib.robotparser.RobotFileParser()
            try:
                r = client.get(origin + "/robots.txt", timeout=10)
                self.reason[origin] = "robots.txt disallows this feed for our user agent"
                if r.status_code >= 500:
                    self.state[origin] = "error-5xx"
                    rp.disallow_all = True  # RFC 9309 2.3.1.4: server error => assume complete disallow
                    self.reason[origin] = f"robots.txt unavailable (HTTP {r.status_code}); treated as disallow until the next check (RFC 9309)"
                elif r.status_code >= 400:
                    self.state[origin] = "unavailable-4xx"
                    if self.deny_on_4xx:
                        rp.disallow_all = True
                    else:
                        rp.allow_all = True  # RFC 9309 2.3.1.3: robots.txt unavailable => crawler may access
                else:
                    self.state[origin] = "allowed"
                    rp.parse(r.text.splitlines())
                    self.sitemaps[origin] = list(rp.site_maps() or [])
            except httpx.HTTPError:
                self.state[origin] = "unreachable"
                rp = urllib.robotparser.RobotFileParser()
                rp.disallow_all = True  # unreachable: be conservative until the next check
                self.reason[origin] = "robots.txt unreachable; treated as disallow until the next check (RFC 9309)"
            hit = (time.time(), rp)
            with self._lock:
                self._c[origin] = hit
        return hit[1].can_fetch(ua, url)


class Fetcher:
    def __init__(self, ua: str, timeout: float = 20.0, retries: int = 3, min_interval: float = 2.0, transport: httpx.BaseTransport | None = None,
                 sleep=time.sleep, robots_deny_on_4xx: bool = False):
        self.ua = ua
        self.retries = retries
        self.limiter = HostLimiter(min_interval)
        self.robots = RobotsCache(deny_on_4xx=robots_deny_on_4xx)
        self.sleep = sleep
        self.client = httpx.Client(headers={"User-Agent": ua, "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, text/xml;q=0.8, */*;q=0.3"},
                                   timeout=httpx.Timeout(timeout, connect=10.0), follow_redirects=True, transport=transport)

    def close(self):
        self.client.close()

    def fetch(self, url: str, etag: str | None = None, last_modified: str | None = None, check_robots: bool = True, max_bytes: int = MAX_BYTES,
              accept: str | None = None) -> FetchResult:
        if check_robots and not self.robots.allowed(self.client, url, self.ua):
            p = urlsplit(url)
            return FetchResult(url, None, error_kind="robots", error=self.robots.reason.get(f"{p.scheme}://{p.netloc}", "robots.txt disallows this feed"))
        headers = {"Accept": accept} if accept else {}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        host = urlsplit(url).netloc
        cd = self.robots.crawl_delay(url, self.ua) if check_robots else None
        if cd and cd > self.limiter.min_interval:
            self.limiter.set_interval(host, min(cd, 30.0))   # honour Crawl-delay (capped so one site cannot stall the worker)
        last: FetchResult | None = None
        for attempt in range(1, self.retries + 1):
            self.limiter.wait(host)
            try:
                with self.client.stream("GET", url, headers=headers) as r:
                    if r.status_code == 304:
                        return FetchResult(url, 304, not_modified=True, etag=etag, last_modified=last_modified, attempts=attempt)
                    if r.status_code == 200:
                        buf = bytearray()
                        for chunk in r.iter_bytes():
                            buf += chunk
                            if len(buf) > max_bytes:
                                return FetchResult(url, 200, error_kind="too_large", error=f"response exceeds {max_bytes // 1048576 or 1} MB", attempts=attempt)
                        return FetchResult(url, 200, bytes(buf), r.headers.get("etag"), r.headers.get("last-modified"), attempts=attempt)
                    last = FetchResult(url, r.status_code, error_kind="http", error=f"HTTP {r.status_code}", attempts=attempt)
                    if r.status_code not in RETRYABLE:
                        return last  # 4xx (incl. 401/403/429): do not hammer or work around
            except httpx.TimeoutException as e:
                last = FetchResult(url, None, error_kind="timeout", error=f"timeout: {type(e).__name__}", attempts=attempt)
            except httpx.HTTPError as e:
                last = FetchResult(url, None, error_kind="network", error=f"{type(e).__name__}: {str(e)[:160]}", attempts=attempt)
            if attempt < self.retries:
                self.sleep(min(30.0, (2 ** attempt) + random.uniform(0, 1)))
        return last  # type: ignore[return-value]
