"""Live trace of one scan: which agent ran, on which model, what it found, how long it took.

The pipeline gets a Trace and wraps the LLM, embedder and graph in thin proxies, so every model call and graph
query appears as an event without changing the agents themselves. Events are appended under a lock because the
two readers run in 2 threads and the lines resolve in a 4-thread pool. The UI polls GET /api/trace/{id}.
"""
from __future__ import annotations

import threading
import time
from collections import OrderedDict

# Who decides what (same colour language as the home page): model = proposes, graph = remembers, code = proves.
AGENTS = {
    "intake":    {"kind": "code",  "ja": "受付",          "en": "Intake"},
    "reader_a":  {"kind": "model", "ja": "読み取りA",     "en": "Reader A"},
    "reader_b":  {"kind": "model", "ja": "読み取りB",     "en": "Reader B"},
    "importer":  {"kind": "code",  "ja": "輸入者の特定",  "en": "Importer"},
    "align":     {"kind": "code",  "ja": "照合",          "en": "Align"},
    "memory":    {"kind": "graph", "ja": "承認履歴",      "en": "Memory"},
    "search":    {"kind": "model", "ja": "HS検索",        "en": "HS search"},
    "pick":      {"kind": "model", "ja": "分類の提案",    "en": "Classifier"},
    "checks":    {"kind": "code",  "ja": "検算",          "en": "Checks"},
    "valuation": {"kind": "graph", "ja": "課税価格",      "en": "Valuation"},
    "result":    {"kind": "human", "ja": "通関士へ",      "en": "To the broker"},
}


class Trace:
    def __init__(self, trace_id: str, models: dict[str, str] | None = None):
        self.id = trace_id
        self.t0 = time.monotonic()
        self.events: list[dict] = []
        self.done = False
        self.decl_id: str | None = None
        self.done_ms: int | None = None
        self.models = models or {}
        self._lock = threading.Lock()

    def emit(self, agent: str, status: str, en: str, ja: str = "", model: str | None = None,
             detail: dict | None = None, ms: int | None = None) -> None:
        meta = AGENTS.get(agent, {"kind": "code", "ja": agent, "en": agent})
        ev = {"t_ms": int((time.monotonic() - self.t0) * 1000), "agent": agent, "kind": meta["kind"],
              "agent_ja": meta["ja"], "agent_en": meta["en"], "status": status, "en": en, "ja": ja or en,
              "model": model, "ms": ms, "detail": detail or {}}
        with self._lock:
            self.events.append(ev)

    def finish(self, decl_id: str | None = None, error: str | None = None) -> None:
        if error:
            self.emit("result", "fail", error, error)
        with self._lock:
            self.decl_id = decl_id
            self.done = True
            self.done_ms = int((time.monotonic() - self.t0) * 1000)

    def snapshot(self, since: int = 0) -> dict:
        with self._lock:
            return {"trace_id": self.id, "done": self.done, "decl_id": self.decl_id, "models": self.models,
                    "elapsed_ms": self.done_ms if self.done_ms is not None else int((time.monotonic() - self.t0) * 1000),
                    "events": self.events[since:],
                    "next": len(self.events)}


class TraceStore:
    """Recent traces by trace id and by declaration id (kept in memory, newest 200)."""

    def __init__(self, keep: int = 200):
        self._t: OrderedDict[str, Trace] = OrderedDict()
        self._by_decl: dict[str, str] = {}
        self._keep = keep
        self._lock = threading.Lock()

    def new(self, trace_id: str, models: dict[str, str]) -> Trace:
        t = Trace(trace_id, models)
        with self._lock:
            self._t[trace_id] = t
            while len(self._t) > self._keep:
                self._t.popitem(last=False)
        return t

    def get(self, trace_id: str) -> Trace | None:
        return self._t.get(trace_id)

    def link(self, decl_id: str, trace_id: str) -> None:
        with self._lock:
            self._by_decl[decl_id] = trace_id

    def for_decl(self, decl_id: str) -> Trace | None:
        tid = self._by_decl.get(decl_id)
        return self._t.get(tid) if tid else None


# --------------------------------------------------------------------------- proxies
def _short(s: str, n: int = 40) -> str:
    s = s or ""
    return s if len(s) <= n else s[: n - 1] + "…"


class TracedLLM:
    """Wraps the LLM: each vision call is a reader, each chat call is the classifier."""

    def __init__(self, inner, trace: Trace, reader_a: str, reader_b: str):
        self._inner, self._t = inner, trace
        self._role = {reader_a: "reader_a", reader_b: "reader_b"}

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def vision_json(self, model, image_jpeg, system, user, schema, timeout_s):
        agent = self._role.get(model, "reader_a")
        self._t.emit(agent, "start", f"Reading the photo ({len(image_jpeg) // 1024} KB) on its own",
                     f"写真を単独で読み取り中 ({len(image_jpeg) // 1024} KB)", model=model)
        t0 = time.monotonic()
        try:
            out = self._inner.vision_json(model, image_jpeg, system, user, schema, timeout_s)
        except Exception as e:
            self._t.emit(agent, "fail", f"Failed: {type(e).__name__}. The other reader carries on, but no line can be green",
                         f"失敗: {type(e).__name__}。もう一方で続行しますが、緑にはなりません", model=model,
                         ms=int((time.monotonic() - t0) * 1000))
            raise
        n = len(out.get("lines") or []) if isinstance(out, dict) else 0
        self._t.emit(agent, "done", f"Returned {n} lines as JSON", f"{n}行をJSONで返しました", model=model,
                     ms=int((time.monotonic() - t0) * 1000))
        return out

    def chat_json(self, model, system, user, schema, timeout_s):
        t0 = time.monotonic()
        try:
            out = self._inner.chat_json(model, system, user, schema, timeout_s)
        except Exception as e:
            self._t.emit("pick", "fail", f"No proposal ({type(e).__name__}): the broker picks from the search hits",
                         f"提案なし ({type(e).__name__}): 検索候補から通関士が選びます", model=model,
                         ms=int((time.monotonic() - t0) * 1000))
            raise
        hs = out.get("hs") if isinstance(out, dict) else None
        q = out.get("question_en") if isinstance(out, dict) else None
        self._t.emit("pick", "done",
                     f"Proposes {hs[:4]}.{hs[4:]}" + (f" and asks: {_short(q, 70)}" if q else "") if hs else "No confident pick",
                     (f"{hs[:4]}.{hs[4:]} を提案" + (f"、質問: {_short(out.get('question_ja') or '', 50)}" if out.get("question_ja") else "")) if hs else "確信のある候補なし",
                     model=model, ms=int((time.monotonic() - t0) * 1000))
        return out


class TracedEmbedder:
    def __init__(self, inner, trace: Trace):
        self._inner, self._t = inner, trace

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def embed_query(self, text):
        t0 = time.monotonic()
        try:
            v = self._inner.embed_query(text)
        except Exception as e:
            self._t.emit("search", "fail", f"Embedding failed ({type(e).__name__}): falling back to word search over the HS text",
                         f"ベクトル化に失敗 ({type(e).__name__}): HSの文言による単語検索に切り替え",
                         model=getattr(self._inner, "model", None), ms=int((time.monotonic() - t0) * 1000))
            raise
        self._t.emit("search", "done", f"Embedded '{_short(text)}' (1,024 dims)", f"「{_short(text)}」をベクトル化 (1,024次元)",
                     model=getattr(self._inner, "model", None), ms=int((time.monotonic() - t0) * 1000))
        return v


class TracedGraph:
    """Wraps the graph store: approved-history lookups, vector search and add-on lookups become events."""

    def __init__(self, inner, trace: Trace, kind: str):
        self._inner, self._t, self._kind = inner, trace, kind

    def __getattr__(self, name):
        return getattr(self._inner, name)

    def precedent(self, importer_id, key):
        t0 = time.monotonic()
        p = self._inner.precedent(importer_id, key)
        ms = int((time.monotonic() - t0) * 1000)
        if p:
            hs = p["hs"]
            self._t.emit("memory", "done", f"'{_short(p.get('desc') or key)}' was approved before: {hs[:4]}.{hs[4:]} by {p.get('approved_by')} ({p.get('approved_at')})",
                         f"「{_short(p.get('desc') or key)}」は承認済み: {hs[:4]}.{hs[4:]} ({p.get('approved_by')} {p.get('approved_at')})",
                         model=self._kind, ms=ms)
        else:
            self._t.emit("memory", "info", f"No approved history for these exact words ({_short(key, 30)})",
                         f"この言葉の承認履歴なし ({_short(key, 30)})", model=self._kind, ms=ms)
        return p

    def vector(self, q, k):
        t0 = time.monotonic()
        try:
            hits = self._inner.vector(q, k)
        except Exception as e:
            self._t.emit("search", "fail", f"Vector search failed ({type(e).__name__})", f"ベクトル検索に失敗 ({type(e).__name__})",
                         model=f"{self._kind} vector index", ms=int((time.monotonic() - t0) * 1000))
            raise
        top = ", ".join(f"{c[:4]}.{c[4:]} ({s:.2f})" for c, s in hits[:3])
        self._t.emit("search", "done", f"Vector index: {len(hits)} nearest HS subheadings, top {top}",
                     f"ベクトル索引: 近いHS {len(hits)}件、上位 {top}", model=f"{self._kind} vector index",
                     ms=int((time.monotonic() - t0) * 1000))
        return hits

    def addons(self, importer_id, supplier_id):
        out = self._inner.addons(importer_id, supplier_id)
        if out:
            total = sum(int(a.get("amount_jpy") or 0) for a in out)
            self._t.emit("valuation", "done", f"{len(out)} payment(s) to this supplier outside the invoice: ¥{total:,}",
                         f"この仕入先へのインボイス外の支払い {len(out)}件: ¥{total:,}", model=self._kind)
        else:
            self._t.emit("valuation", "info", "No payments outside the invoice on file for this supplier",
                         "この仕入先へのインボイス外の支払いは記録なし", model=self._kind)
        return out
