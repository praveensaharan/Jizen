"""System check: is every part alive right now? Runs all probes in parallel, each with a short timeout."""
from __future__ import annotations

import io
import os
import time
from concurrent.futures import ThreadPoolExecutor

from PIL import Image, ImageDraw


class _Warn(Exception):
    """Working, but through a fallback."""


def _tiny_invoice() -> bytes:
    img = Image.new("RGB", (480, 160), "white")
    d = ImageDraw.Draw(img)
    d.text((10, 10), "COMMERCIAL INVOICE   Consignee code: IM-101", fill="black")
    d.text((10, 60), "1  Glass tumbler 300ml   300 pcs   0.85   255.00", fill="black")
    b = io.BytesIO()
    img.save(b, "JPEG", quality=90)
    return b.getvalue()


def run(deps) -> list[dict]:
    s = deps.settings
    pick_model = os.getenv("JIZEN_PICK_MODEL", "openai/gpt-oss-120b")
    img = _tiny_invoice()
    schema = {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}

    def neo4j():
        g = deps.graph
        if hasattr(g, "_run"):
            r = g._run("MATCH (h:HS6) WITH count(h) AS hs MATCH ()-[e:CLASSIFIED_AS]->() RETURN hs, count(e) AS prec")[0]
            return f"HS6 {r['hs']:,} · approved {r['prec']}"
        return "memory graph (offline mode)"

    def vector():
        from jizen.resolver import heading_hits
        pool = ThreadPoolExecutor(1)
        try:
            fut = pool.submit(lambda: deps.graph.vector(deps.embedder.embed_query("glass tumbler"), 3))
            try:
                hits = fut.result(timeout=10)
            except Exception:
                hits = []
        finally:
            pool.shutdown(wait=False)
        if hits:
            return "glass tumbler → " + ", ".join(f"{c[:4]}.{c[4:]}" for c, _ in hits)
        hh = heading_hits("glass tumbler", deps.llm, 10)
        if not hh:
            raise RuntimeError("embedding and heading search both failed")
        raise _Warn("embedding slow (>10 s) → heading search via the HS tree is covering: glass tumbler → "
                    + ", ".join(f"{c[:4]}.{c[4:]}" for c, _ in hh[:3]))

    def reader(model):
        def f():
            out = deps.llm.vision_json(model, img, "Read the image. Reply JSON {\"text\": <the line that starts with 1>}.",
                                       "What does line 1 say?", schema, 25)
            return str(out.get("text", ""))[:60]
        return f

    def picker():
        out = deps.llm.chat_json(pick_model, "Reply JSON {\"text\": \"ok\"}.", "ping", schema, 20)
        return str(out.get("text", ""))[:20]

    probes = [
        ("neo4j", "グラフDB (Neo4j)", "Graph database (Neo4j)", "graph", "Neo4j Aura", neo4j),
        ("vector", "HSベクトル検索", "HS vector search", "graph", f"{s.embed_model} + Neo4j vector index", vector),
        ("reader_a", "読み取りA", "Reader A", "model", s.reader_a, reader(s.reader_a)),
        ("reader_b", "読み取りB", "Reader B", "model", s.reader_b, reader(s.reader_b)),
        ("picker", "分類候補の選定", "Classification picker", "model", pick_model, picker),
    ]

    def one(p):
        pid, ja, en, kind, model, fn = p
        t0 = time.monotonic()
        status = "ok"
        try:
            detail, ok = fn(), True
        except _Warn as w:
            detail, ok, status = str(w), True, "warn"
        except Exception as e:  # report, never raise
            detail, ok, status = f"{type(e).__name__}: {str(e)[:120]}", False, "fail"
        return {"id": pid, "name_ja": ja, "name_en": en, "kind": kind, "model": model, "ok": ok, "status": status,
                "ms": int((time.monotonic() - t0) * 1000), "detail": detail}

    with ThreadPoolExecutor(len(probes)) as pool:
        return list(pool.map(one, probes))
