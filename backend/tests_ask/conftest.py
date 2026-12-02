"""Ask GDI tests run against gdi_eval: a snapshot of the live database made by scripts/make_eval_db.sh, so retrieval, citation and
navigation tests use real stored articles, official award records and relationships - never the live database, never invented rows.
The language model is replaced by deterministic stubs except in test_live_model (opt-in: GDI_ASK_LIVE=1).
Run: .venv/bin/python -m pytest tests_ask"""
import os
from pathlib import Path

os.environ["GDI_DATABASE_URL"] = f"postgresql+psycopg://gdi@/gdi_eval?host={Path.home() / 'GDIState' / 'run'}&port=5450"
os.environ["GDI_ANTHROPIC_API_KEY"] = ""
os.environ["GDI_ADMIN_TOKEN"] = "test-admin-token-not-secret"

import pytest  # noqa: E402
from sqlalchemy import text  # noqa: E402

from gdi.config import settings  # noqa: E402

settings.cache_clear()
assert "gdi_eval" in settings().database_url

from gdi.db import session  # noqa: E402

try:
    with session() as _s:
        _s.execute(text("select 1 from eval_snapshot"))
except Exception:  # noqa: BLE001
    pytest.exit("gdi_eval snapshot missing: run scripts/make_eval_db.sh first", returncode=4)


def entity_id(name: str) -> int:
    with session() as s:
        return s.execute(text("select id from entities where name = :n"), {"n": name}).scalar_one()


@pytest.fixture(scope="session")
def lockheed() -> int:
    return entity_id("Lockheed Martin")


@pytest.fixture(scope="session")
def mda() -> int:
    return entity_id("Missile Defense Agency")


@pytest.fixture(autouse=True)
def _fresh_answer_cache():
    """Each test sees the pipeline, not an answer cached by another test (stubs differ between tests)."""
    from gdi.ask import answer
    answer._cache.clear()
    yield
    answer._cache.clear()
