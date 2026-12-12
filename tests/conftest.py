"""Shared test setup: offline isolation, a seeded MemoryGraph and catalog-code constants."""
from __future__ import annotations

from datetime import datetime

import pytest

from itsumono.data import JST, load_catalog
from itsumono.graph import memory_graph
from itsumono.llm import FakeLLM

NOW = datetime(2026, 12, 12, 9, 0, tzinfo=JST)


def _code_by_prefix(prefix: str) -> str:
    hits = [c for c, s in load_catalog().items() if s.name_ja.startswith(prefix)]
    assert len(hits) == 1, f"{prefix!r} must match exactly one SKU, got {hits}"
    return hits[0]


CODE_KEG = _code_by_prefix("生ビール樽10L")
CODE_HAKUSAI = _code_by_prefix("白菜")
CODE_DAIKON = _code_by_prefix("大根")

_SCRUB = ["NEBIUS_API_KEY", "NEO4J_URI", "NEO4J_USERNAME", "NEO4J_PASSWORD", "NEO4J_DATABASE",
          "AZURE_AI_ENDPOINT", "AZURE_AI_API_KEY", "MODEL_DEPLOYMENT"]


@pytest.fixture(autouse=True)
def _isolated_env(request, monkeypatch):
    if request.node.get_closest_marker("neo4j") or request.node.get_closest_marker("nebius"):
        return
    monkeypatch.setenv("ITSUMONO_NO_DOTENV", "1")
    for k in _SCRUB:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("ITSUMONO_GRAPH", "memory")
    monkeypatch.setenv("ITSUMONO_LLM", "fake")


@pytest.fixture
def llm():
    return FakeLLM()


@pytest.fixture
def g(llm):
    return memory_graph(llm)  # embeddings held in memory; no cache file is written


@pytest.fixture
def deps(tmp_path):
    from itsumono.config import load_settings
    from itsumono.pipeline import Deps
    from itsumono.store import OrderStore
    from tests.helpers import ScriptedLLM

    settings = load_settings(None)
    llm = ScriptedLLM(settings)
    return Deps(graph=memory_graph(llm), llm=llm, settings=settings,
                store=OrderStore(log_path=tmp_path / "orders.jsonl"))
