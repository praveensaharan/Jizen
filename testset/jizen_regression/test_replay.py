"""Offline replay of the live regression run: cached readings → current pipeline code → same statuses and flags.

  .venv/bin/python -m pytest testset/jizen_regression/test_replay.py -q

No network and no Neo4j: readers come from testset/jizen_regression/cache (written by run_regression.py live), HS search
uses fake embeddings. golden.json is the snapshot of the last live run. A difference means a code change altered what
the broker sees for a real photo (a line's green/amber/red, a document check, the importer or supplier match).
After an intended change, refresh with a live run (or `run_regression.py --offline --update-golden`).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import run_regression as rr  # noqa: E402

GOLDEN = json.loads((HERE / "golden.json").read_text(encoding="utf-8")) if (HERE / "golden.json").is_file() else {}
LIVE = json.loads((HERE / "results.json").read_text(encoding="utf-8")) if (HERE / "results.json").is_file() else {}


def _timing_dependent(cid: str) -> bool:
    """A reader that missed the live deadline still finishes and fills the cache, so replay sees a reading live didn't."""
    r = LIVE.get(cid) or {}
    return r.get("http") == 503 or (r.get("decl") or {}).get("readers_ok", 2) < 2


@pytest.fixture(scope="module")
def env():
    return rr.Env(offline=True, cache_dir=HERE / "cache")


def _cached(env, case) -> bool:
    r = rr.cached_readings(env, (rr.ROOT / case["image"]).read_bytes(), rr.ctype_of(case["image"], case))
    return any(r.values())


CASES = [c for c in rr.load_cases() if c["id"] in GOLDEN]


@pytest.mark.skipif(not GOLDEN, reason="no golden.json yet: run run_regression.py live first")
@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_case_replays_like_the_live_run(env, case):
    if not _cached(env, case) and GOLDEN[case["id"]].get("http") != 422:
        pytest.skip("no cached reading")
    if _timing_dependent(case["id"]):
        pytest.skip("a reader timed out in the live run; not replayable")
    rec, gold = rr.run_case(env, case)
    for k, v in gold.items():
        assert v == GOLDEN.get(k, v), f"{k}: live {GOLDEN.get(k)} vs replay {v}"


@pytest.mark.skipif(not GOLDEN, reason="no golden.json yet")
@pytest.mark.parametrize("name", list(rr.SEQUENCES))
def test_sequence_replays_like_the_live_run(env, name):
    cases = {c["id"]: c for c in rr.load_cases()}
    keys = [f"{name}:{i}" for i in rr.SEQUENCES[name]]
    if not all(k in GOLDEN for k in keys):
        pytest.skip("sequence not in golden")
    rec, gold = rr.run_sequence(env, name, rr.SEQUENCES[name], cases)
    assert not [f for f in rec["fails"] if "sequence:" in f], rec["fails"]
    for k in keys:
        assert gold[k] == GOLDEN[k], f"{k}: live {GOLDEN[k]} vs replay {gold[k]}"


def test_duplicate_detection(env):
    cases = {c["id"]: c for c in rr.load_cases()}
    if not _cached(env, cases["g01_kirari_all_green"]):
        pytest.skip("no cached reading")
    assert rr.run_duplicate(env, cases)["fails"] == []
