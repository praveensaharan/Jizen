"""What breaks if you remove each part? Measured on the 3 demo invoices, replayed as the table demo:
① Kirari 1207 (broker answers the questions truthfully) → ② Kirari 1214 (same words) → ③ Minami 0388.

Readings are cached (same photos, same readings for every variant). Classification calls are live.
Each variant uses a fresh in-memory graph seeded from the same data, so Neo4j is never touched.
Writes jizen/static/ablation.json and prints a table.
"""
from __future__ import annotations

import dataclasses
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from itsumono.config import load_settings  # noqa: E402
from itsumono.llm import LLMError, make_llm  # noqa: E402
from jizen.data import JST, fmt_hs, norm_desc  # noqa: E402
from jizen.embed import Embedder  # noqa: E402
from jizen.graph import MemoryGraph  # noqa: E402
from jizen.models import ConfirmRequest, FlagDecision, LineDecision  # noqa: E402
from jizen.pipeline import DeclStore, Deps, confirm, process_image  # noqa: E402
from jizen.samples import load_sample  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
TRUTH = {  # description key -> correct HS6 (the importer's approved code; scenario: the added mug is stoneware)
    "kirari": {"Stoneware mug 350ml": "691200", "Porcelain dinner plate 25cm": "691110", "Bamboo cutting board 30cm": "441911",
               "Glass tumbler 300ml": "701337", "Ceramic mug": "691200"},
    "minami": {"USB-C cable 1m": "854442", "AC adapter 65W": "850440", "Li-ion battery pack 3.7V 2000mAh": "850760",
               "LED module 12V": "853951"},
}
ADDON_JPY = {"minami-0388": 2_120_000, "set-c": 2_120_000}
SEQ = ["kirari-1207", "kirari-1214", "minami-0388", "set-a", "set-b", "set-c"]
MATH_WRONG: dict[str, set[str]] = {}  # sample -> desc keys whose printed amount is wrong
SET_TRUTH: dict[str, dict[str, str]] = {}
for sid in ("set-a", "set-b", "set-c"):
    f = ROOT / "out" / "jizen_sets" / "truth" / f"SET-{sid[-1].upper()}.json"
    if f.is_file():
        t = json.loads(f.read_text(encoding="utf-8"))
        SET_TRUTH[sid] = {norm_desc(l["desc"]): l["hs6"] for l in t["lines"]}
        MATH_WRONG[sid] = {norm_desc(l["desc"]) for l in t["lines"] if l.get("math_ok") is False}
    else:
        SEQ.remove(sid)


def truth_for(importer, desc, sid=None):
    if sid in SET_TRUTH:
        return SET_TRUTH[sid].get(norm_desc(desc))
    t = {norm_desc(k): v for k, v in TRUTH[importer].items()}
    return t.get(norm_desc(desc))


class NoMemory:
    def __init__(self, g):
        self.g = g

    def precedent(self, *a):
        return None

    def precedents(self, *a):
        return []

    def others(self, *a):
        return []

    def learn(self, *a):
        return 0

    def __getattr__(self, k):
        return getattr(self.g, k)


class NoAddons:
    def __init__(self, g):
        self.g = g

    def addons(self, *a):
        return []

    def __getattr__(self, k):
        return getattr(self.g, k)


class BlindB:
    """Reader B is unavailable."""

    def __init__(self, llm, model):
        self.llm, self.model = llm, model

    def vision_json(self, model, *a, **k):
        if model == self.model:
            raise LLMError("reader B removed")
        return self.llm.vision_json(model, *a, **k)

    def __getattr__(self, k):
        return getattr(self.llm, k)


def run_variant(vid, base, cache_dir):
    s = dataclasses.replace(base, read_cache_dir=cache_dir, graph="memory")
    llm = make_llm(s)
    graph = MemoryGraph(s.embed_model)
    if vid in ("no_memory", "trust_model", "trust_supplier_code"):
        graph = NoMemory(graph)
    if vid in ("no_addons", "trust_model", "trust_supplier_code"):
        graph = NoAddons(graph)
    if vid == "one_reader":  # a model id with no cache entry, which always fails
        s = dataclasses.replace(s, reader_b="removed/reader-b")
        llm = BlindB(llm, s.reader_b)
    deps = Deps(settings=s, llm=llm, graph=graph, embedder=Embedder(s, make_llm(s)),
                store=DeclStore(Path(tempfile.mkdtemp()) / "a.jsonl"), clock=lambda: datetime(2026, 12, 12, 15, 0, tzinfo=JST))
    lines = auto = questions = silent = 0
    missed = 0
    details = []
    for sid in SEQ:
        d = process_image(load_sample(sid), "image/png", deps)
        flagged_addon = sum(f.amount_jpy or 0 for f in d.flags if f.id.startswith("addon:"))
        missed += max(0, ADDON_JPY.get(sid, 0) - flagged_addon)
        decisions = []
        for l in d.lines:
            lines += 1
            truth = truth_for(d.importer.id, l.aligned.desc, sid)
            math_wrong = norm_desc(l.aligned.desc) in MATH_WRONG.get(sid, set())
            if vid == "trust_supplier_code":
                code = l.aligned.hs or next((c.hs for c in l.candidates if c.step in ("vector", "printed")), None)
                accepted = code is not None
            elif vid == "trust_model":  # the model's own choice: its pick, else its first option, else the top hit
                from jizen.resolver import _vector_step
                vc, _, _, opts = _vector_step(l.aligned, graph, deps.embedder, llm, s)
                code = opts[0] if opts else (vc[0].hs if vc else None)
                accepted = code is not None
            else:
                code = l.candidates[0].hs if l.candidates else None
                accepted = l.status == "green"
            if accepted:
                auto += 1
                if code != truth or math_wrong:
                    silent += 1
                    why = "wrong amount" if code == truth else f"accepted {fmt_hs(code or '')}, truth {fmt_hs(truth or '')}"
                    details.append(f"{sid}: '{l.aligned.desc}' {why}")
            else:
                questions += 1
                decisions.append(LineDecision(idx=l.idx, hs=truth or code or "000000"))
        if vid not in ("trust_model", "trust_supplier_code"):
            questions += len(d.flags)
            confirm(d.decl_id, ConfirmRequest(broker="田中", decisions=decisions,
                                              flags=[FlagDecision(id=f.id, answer=f.answers[0]["id"]) for f in d.flags]), deps)
    return {"lines": lines, "green": auto, "questions": questions, "silent_errors": silent, "missed_jpy": missed,
            "details": details}


ROWS = [
    ("full", "なし (Jizen全体)", "Nothing (full Jizen)",
     "承認済みの品目は自動、新しい品目と食い違いだけ質問。インボイス外の支払いも指摘。",
     "Approved items pass, only new items and conflicts are asked; payments outside the invoice are flagged."),
    ("no_memory", "グラフの承認履歴 (Neo4j)", "The approval history (Neo4j)",
     "毎回すべての行を通関士が答え直す。次の便でも緑にならない。",
     "The broker re-answers every line on every invoice; nothing turns green next time."),
    ("one_reader", "2つ目の読み取りAI", "The second reader",
     "読み間違いを検出できないので、どの行も緑にできない。",
     "Misreadings can't be caught, so no line may be green."),
    ("no_addons", "インボイス外支払いのチェック (グラフ)", "The outside-invoice payment check (graph)",
     "金型代・無償提供部品が申告から漏れる。財務省の事例3・4そのもの。",
     "Mould costs and free parts go undeclared: exactly MOF cases 3 and 4."),
    ("trust_supplier_code", "全部 (仕入先のHSコードをそのまま使う)", "Everything (copy the supplier's HS code)",
     "入力は速いが、仕入先の誤ったコードもそのまま申告される。",
     "Fast typing, but the supplier's wrong code is declared as is."),
    ("trust_model", "人の確認 (AIの分類をそのまま使う)", "The human check (accept the AI's code)",
     "質問ゼロ。ただし曖昧な品目はAIが推測で決めてしまう。",
     "Zero questions, but the AI guesses on ambiguous items."),
]


def _patient_embeddings():
    """For measurement only: wait for real embeddings (no word-overlap fallback), so 'trust_model' measures the model."""
    import jizen.embed as E
    import jizen.resolver as R
    orig = E.Embedder.embed_query

    def embed_query(self, text):
        last = None
        for _ in range(4):
            try:
                if self.fake:
                    return orig(self, text)
                key = text.strip().lower()
                if key in self._cache:
                    return self._cache[key]
                r = self._client.embeddings.create(model=self.model, input=[E.QUERY_INSTRUCT + text],
                                                   dimensions=E.EMBED_DIM, timeout=40)
                v = E.unit(r.data[0].embedding)
                self._cache[key] = v
                return v
            except Exception as exc:
                last = exc
        raise E.LLMError(str(last))
    E.Embedder.embed_query = embed_query
    R.lexical_hits = lambda desc, k: []


def main() -> int:
    _patient_embeddings()
    base = load_settings()
    if base.llm != "nebius":
        print("need NEBIUS_API_KEY")
        return 2
    cache = str(ROOT / "testset" / "jizen_cache")
    only = set(sys.argv[1:])
    path = ROOT / "jizen" / "static" / "ablation.json"
    old = {r["id"]: r for r in json.loads(path.read_text())["rows"]} if only and path.is_file() else {}
    out_rows = []
    for vid, rja, ren, nja, nen in ROWS:
        if only and vid not in only and vid in old:
            out_rows.append(old[vid])
            continue
        r = run_variant(vid, base, cache)
        out_rows.append({"id": vid, "removed_ja": rja, "removed_en": ren, **{k: r[k] for k in ("lines", "green", "questions", "silent_errors", "missed_jpy")},
                         "note_ja": nja, "note_en": nen, "details": r["details"]})
        print(f"{vid:20} lines={r['lines']} auto={r['green']} questions={r['questions']} silent={r['silent_errors']} missed=¥{r['missed_jpy']:,}  {r['details']}")
    doc = {"measured_on_ja": "デモ用インボイス6枚 (架空データ) を順に再生: ①→承認→②→③→④→⑤→⑥ (各回で通関士が正しく回答)。読み取りはキャッシュ、分類AIは実際に実行。2026-12-12 計測。",
           "measured_on_en": "6 demo invoices (synthetic), replayed in order ① → ⑥, the broker answering each question correctly. Readings cached, classification live. Measured 2026-12-12.",
           "columns": {"green": "自動で通過 / passed without a question", "questions": "質問の数 (行+書類) / questions (lines + document)",
                       "silent_errors": "誤りのまま通過 / wrong but passed", "missed_jpy": "申告漏れ額 / amount left undeclared"},
           "rows": out_rows}
    (ROOT / "jizen" / "static" / "ablation.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    print("wrote jizen/static/ablation.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
