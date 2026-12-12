"""Seed Neo4j with the HS tree (+ vector index), importers, suppliers, add-ons and precedents. --reset drops Jizen nodes first."""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from itsumono.config import load_settings  # noqa: E402
from jizen.graph import Neo4jGraph  # noqa: E402


def main() -> int:
    s = load_settings()
    if not s.neo4j_uri:
        print("need NEO4J_URI")
        return 2
    g = Neo4jGraph(s)
    t0 = time.time()
    try:
        log = lambda m: print(f"[{time.time() - t0:5.1f}s] {m}", flush=True)  # noqa: E731
        if "--demo-reset" in sys.argv:
            g.demo_reset(log=log)
        else:
            g.seed(reset="--reset" in sys.argv, log=log)
    finally:
        g.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
