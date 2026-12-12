"""Seed Neo4j with the Itsumono data set. Idempotent.

Run: .venv/bin/python -I scripts/seed_graph.py [--reset]
--reset deletes all Itsumono nodes and drops the vector indexes first (needed if the embedding model changes).
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from itsumono.config import load_settings  # noqa: E402
from itsumono.data import load_aliases, load_catalog, load_customers, load_history  # noqa: E402
from itsumono.graph import Neo4jGraph, build_embeddings, embeddings_cache_path, seed  # noqa: E402
from itsumono.llm import LLMError, make_llm  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--reset", action="store_true", help="delete Itsumono nodes and vector indexes before seeding")
    args = ap.parse_args()
    s = load_settings()
    if not s.neo4j_uri:
        print("NEO4J_URI is not set (put it in .env)", file=sys.stderr)
        return 2
    if s.llm != "nebius":
        print("real embeddings need NEBIUS_API_KEY (ITSUMONO_LLM=nebius)", file=sys.stderr)
        return 2
    cat, cust, al, hist = load_catalog(), load_customers(), load_aliases(), load_history()
    try:
        emb = build_embeddings(make_llm(s), cat, al, embeddings_cache_path(s), s.embed_model)
    except (LLMError, ValueError) as exc:
        print(f"embedding failed: {exc}", file=sys.stderr)
        return 1
    g = Neo4jGraph(s)
    seed(g, cat, cust, al, hist, emb, reset=args.reset)
    for k, v in g.counts().items():
        print(f"{k:16} {v}")
    g.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
