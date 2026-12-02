"""Shared test setup.

* Points DATABASE_PATH at a throw-away SQLite file BEFORE the app is imported, so tests never
  touch the user's real data/db/living_book.db.
* Removes LLM keys so no test can call the real Gemini API by accident.
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

_TMP = Path(tempfile.mkdtemp(prefix="livingbook-tests-"))
os.environ["DATABASE_PATH"] = str(_TMP / "test.db")

# Load .env first (config does this on import), then scrub every LLM key from the environment.
from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND_DIR / ".env")
for k in list(os.environ):
    if k.startswith("GEMINI_API_KEY") or k in {"OPENAI_API_KEY", "ANTHROPIC_API_KEY"}:
        os.environ[k] = ""

import pytest  # noqa: E402


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "slow: loads the embedding/reranker models (~30-60 s on CPU)")


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.db import init_db
    from app.main import app

    init_db()
    # Do not use `with TestClient(app)`: startup would pre-warm the ML models in a thread.
    return TestClient(app)
