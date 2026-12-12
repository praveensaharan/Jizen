"""Embed every HS6 subheading once (Nebius Qwen3-Embedding-8B, 1024 dims) into jizen/data/embeddings/."""
from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from itsumono.config import load_settings  # noqa: E402
from itsumono.llm import make_llm  # noqa: E402
from jizen.data import hs6_codes, hs_text, load_hs_embeddings, save_hs_embeddings  # noqa: E402
from jizen.embed import Embedder  # noqa: E402


def main() -> int:
    s = load_settings()
    if s.llm != "nebius":
        print("need NEBIUS_API_KEY (llm=nebius)")
        return 2
    if load_hs_embeddings(s.embed_model) and "--force" not in sys.argv:
        print("cache exists; use --force to rebuild")
        return 0
    codes = hs6_codes()
    t0 = time.time()
    mat = Embedder(s, make_llm(s)).embed_docs([hs_text(c) for c in codes])
    save_hs_embeddings(s.embed_model, codes, mat)
    print(f"embedded {len(codes)} HS6 in {time.time() - t0:.0f}s, shape {mat.shape}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
