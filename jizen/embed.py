"""Embeddings at 1024 dims (Qwen3-Embedding supports Matryoshka dims) via Nebius, with a fake for tests."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np

from itsumono.llm import LLMError, _reason
from jizen.data import EMBED_DIM, QUERY_INSTRUCT, unit


def _fake_vec(text: str) -> np.ndarray:
    v = np.zeros(EMBED_DIM, dtype=np.float32)
    t = text.lower()
    for i in range(len(t) - 2):
        v[hash(t[i:i + 3]) % EMBED_DIM] += 1.0
    return unit(v)


class Embedder:
    def __init__(self, settings, llm):
        self.model = settings.embed_model
        self.fake = settings.llm != "nebius"
        self._client = getattr(llm, "_client", None)

    def embed_docs(self, texts: list[str], batch: int = 96, workers: int = 4) -> np.ndarray:
        if self.fake:
            return np.stack([_fake_vec(t) for t in texts]) if texts else np.zeros((0, EMBED_DIM), np.float32)
        chunks = [texts[i:i + batch] for i in range(0, len(texts), batch)]

        def one(ch):
            for attempt in range(3):
                try:
                    r = self._client.embeddings.create(model=self.model, input=ch, dimensions=EMBED_DIM, timeout=60)
                    return [d.embedding for d in r.data]
                except Exception as exc:  # retry transient errors
                    last = exc
            raise LLMError(f"{self.model}: {_reason(last)}")

        with ThreadPoolExecutor(workers) as pool:
            parts = list(pool.map(one, chunks))
        mat = np.asarray([v for p in parts for v in p], dtype=np.float32)
        return mat / np.clip(np.linalg.norm(mat, axis=1, keepdims=True), 1e-9, None)

    _cache: dict[str, np.ndarray] = {}

    def embed_query(self, text: str) -> np.ndarray:
        if self.fake:
            return _fake_vec(text)
        if self._client is None:
            raise LLMError(f"{self.model}: provider not configured")
        key = text.strip().lower()
        if key in self._cache:
            return self._cache[key]
        last = None
        for timeout in (25,):  # callers bound their own wait (resolver.search_hs); a late answer still fills the cache
            try:
                r = self._client.embeddings.create(model=self.model, input=[QUERY_INSTRUCT + text], dimensions=EMBED_DIM,
                                                   timeout=timeout)
                v = unit(r.data[0].embedding)
                self._cache[key] = v
                return v
            except Exception as exc:
                last = exc
        raise LLMError(f"{self.model}: {_reason(last)}")
