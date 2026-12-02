"""Tests run against the isolated gdi_test database (never the live gdi database) and never call real feeds or models."""
import os
from pathlib import Path

os.environ["GDI_DATABASE_URL"] = os.environ.get("GDI_TEST_DATABASE_URL", f"postgresql+psycopg://gdi@/gdi_test?host={Path.home() / 'GDIState' / 'run'}&port=5450")
os.environ["GDI_ADMIN_TOKEN"] = "test-admin-token-not-secret"
os.environ["GDI_WORKSPACE_TOKEN"] = "test-workspace-token-not-secret"
os.environ["GDI_ANTHROPIC_API_KEY"] = ""
os.environ["GDI_AI_SUMMARIES"] = "true"

import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from gdi.config import settings  # noqa: E402

settings.cache_clear()
assert "gdi_test" in settings().database_url

from gdi.db import engine, session  # noqa: E402
from gdi.seed import seed_reference, seed_sources  # noqa: E402

FIX = Path(__file__).parent / "fixtures"


@pytest.fixture()
def clean_db():
    eng = engine()
    with eng.begin() as c:
        c.execute(text("truncate procurement_links, ask_runs, settings, alerts, alert_rules, watch_items, watchlists, procurement_status_history, procurement_evidence, procurement_events, fx_rates, procurement_awards, briefing_citations, briefings, ai_runs, relationship_evidence, relationships, contracts, entity_aliases, country_day_stats, "
                       "article_entities, entities, article_domains, article_countries, articles, ingestion_errors, ingestion_runs, job_runs, source_probes, article_provenance, procurement_relevance_history, document_translations, article_extractions, source_feeds, "
                       "sources restart identity cascade"))
    with session() as s:
        seed_reference(s)
        seed_sources(s)
    yield
