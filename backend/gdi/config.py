"""Runtime configuration. Secrets come only from the environment (loaded by the launchd wrapper from
~/GDIState/gdi.env, mode 0600, never committed). Nothing here is sent to browsers."""
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

import os

STATE = Path(os.environ.get("GDI_STATE_DIR", str(Path.home() / "GDIState")))


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="GDI_", env_file=str(STATE / "gdi.env"), extra="ignore")

    database_url: str = f"postgresql+psycopg://gdi@/gdi?host={STATE / 'run'}&port=5450"
    host: str = "127.0.0.1"
    port: int = 8880
    web_dist: Path = Path(__file__).resolve().parents[2] / "web" / "dist"
    admin_token: str = ""  # required for /api/admin/*; empty disables admin endpoints entirely
    trusted_tailscale_logins: str = ""  # comma-separated Tailscale logins trusted for the Watchlist session (set via GDI_TRUSTED_TAILSCALE_LOGINS); empty = none
    trust_loopback: bool = False  # trust a plain loopback browser on this machine for the Watchlist session (Tailscale path is always supported)
    workspace_token: str = ""  # required for watchlist/alert writes (/api/watch/*); empty disables those writes

    # ingestion
    user_agent: str = "GDI-NewsReader/0.1 (personal research feed reader; respects robots.txt)"
    fetch_timeout_s: float = 20.0
    fetch_retries: int = 3
    max_workers: int = 2   # plan 5C-2 section 8: global concurrency 2
    per_host_min_interval_s: float = 2.0
    robots_deny_on_4xx: bool = False  # RFC 9309 default: a 4xx robots.txt means "no rules"; set true for the stricter legacy reading
    ingest_interval_min: int = 180
    full_refresh_hour_et: int = 5
    summary_max_chars: int = 700

    # freshness windows for the globe
    fresh_hours: int = 24
    recent_days: int = 7

    # AI
    ollama_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "qwen3.5:9b"
    ai_summaries: bool = True
    ai_batch: int = 40
    anthropic_api_key: str = ""
    claude_model: str = "claude-sonnet-5-5"
    briefing_hour_et: int = 6
    # Ask GDI
    ask_retrieval_timeout_ms: int = 4000
    ask_model_timeout_s: float = 150.0
    ask_queue_timeout_s: float = 45.0
    ask_claude_daily_cap: int = 50


@lru_cache
def settings() -> Settings:
    return Settings()
