"""Photo → readings → aligned lines → HS candidates + checks → document flags → Declaration. Confirm → learn + CSV + report."""
from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Callable

from itsumono.images import normalize_image
from jizen.align import align
from jizen.data import JST, fmt_hs, hs_tree, importer_by_code, load_importers, supplier_by_name
from jizen.models import ConfirmRequest, ConfirmResult, Declaration, Flag
from jizen.reader import read_invoice
from jizen.resolver import resolve_line

CIF_NEEDED = ("FOB", "EXW", "FCA", "FAS")


# Demo rates, yen per unit (Japan Customs publishes the official weekly rates; these are placeholders, shown as "demo rate").
FX = {"USD": 150.0, "EUR": 162.0, "GBP": 190.0, "CNY": 21.0, "TWD": 4.7, "KRW": 0.105, "INR": 1.75, "HKD": 19.2,
      "SGD": 112.0, "THB": 4.3, "VND": 0.006, "AUD": 98.0, "CAD": 108.0, "CHF": 170.0, "MYR": 34.0, "PHP": 2.6,
      "IDR": 0.0094, "NZD": 88.0, "JPY": 1.0}
_CUR_ALIASES = {
    "US$": "USD", "USD": "USD", "U.S.$": "USD", "US DOLLAR": "USD", "US DOLLARS": "USD", "DOLLAR": "USD",
    "EUR": "EUR", "EURO": "EUR", "EUROS": "EUR", "€": "EUR",
    "GBP": "GBP", "£": "GBP", "POUND": "GBP", "STERLING": "GBP",
    "JPY": "JPY", "円": "JPY", "日本円": "JPY", "YEN": "JPY",
    "CNY": "CNY", "RMB": "CNY", "人民币": "CNY", "人民幣": "CNY", "CN¥": "CNY", "元": "CNY",
    "TWD": "TWD", "NT$": "TWD", "NTD": "TWD", "新臺幣": "TWD", "新台币": "TWD", "新台幣": "TWD",
    "KRW": "KRW", "₩": "KRW", "WON": "KRW", "원": "KRW",
    "INR": "INR", "₹": "INR", "RS": "INR", "RS.": "INR", "RUPEES": "INR",
    "HKD": "HKD", "HK$": "HKD", "SGD": "SGD", "S$": "SGD", "THB": "THB", "฿": "THB", "VND": "VND", "₫": "VND",
    "AUD": "AUD", "A$": "AUD", "CAD": "CAD", "C$": "CAD", "CHF": "CHF", "MYR": "MYR", "RM": "MYR",
    "PHP": "PHP", "₱": "PHP", "IDR": "IDR", "RP": "IDR", "NZD": "NZD", "NZ$": "NZD",
}


def normalize_currency(raw: str | None) -> tuple[str | None, str]:
    """(ISO code or None, how sure): 'ok' | 'ambiguous' ($ or ¥ alone) | 'unknown' | 'missing'."""
    if not raw or not str(raw).strip():
        return None, "missing"
    t = str(raw).strip().upper().replace(" ", " ")
    if t in ("$",):
        return "USD", "ambiguous"
    if t in ("¥", "￥"):
        return "JPY", "ambiguous"  # could be CNY
    if t in _CUR_ALIASES:
        return _CUR_ALIASES[t], "ok"
    for k, v in _CUR_ALIASES.items():  # "USD 1,234.00", "Amount (EUR)" ...
        if len(k) >= 3 and k in t:
            return v, "ok"
    return None, "unknown"


def fx_rate(currency: str | None) -> float:
    c = (currency or "USD").upper()
    return float(os.getenv("JIZEN_FX_USD", "150")) if c == "USD" else FX.get(c, FX["USD"])


class ImporterNeeded(Exception):
    pass


class NotReady(Exception):
    def __init__(self, missing: list[str]):
        super().__init__(", ".join(missing))
        self.missing = missing


@dataclass
class Deps:
    settings: object
    llm: object
    graph: object
    embedder: object
    store: "DeclStore"
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(JST))


class DeclStore:
    def __init__(self, log_path=None):
        from jizen.data import DATA
        self.log_path = log_path or (DATA.parents[1] / "logs" / "jizen.jsonl")
        self._d: dict[str, Declaration] = {}
        self._img: dict[str, bytes] = {}
        self._confirmed: dict[str, ConfirmResult] = {}
        self._lock = threading.Lock()

    def _log(self, event, payload):
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(f'{{"event": "{event}", "data": {payload.model_dump_json()}}}\n')
        except OSError:
            pass

    def put(self, d: Declaration, img: bytes):
        with self._lock:
            self._d[d.decl_id] = d
            self._img[d.decl_id] = img
        self._log("put", d)

    def get(self, i):
        return self._d.get(i)

    def image(self, i):
        return self._img.get(i)

    def all(self):
        return sorted(self._d.values(), key=lambda d: d.received_at, reverse=True)

    def recent_hash(self, h: str, now: datetime, hours: int = 2) -> bool:
        return any(d.source_hash == h and now - d.received_at < timedelta(hours=hours) for d in self._d.values())

    def confirm(self, i, r: ConfirmResult):
        with self._lock:
            self._confirmed[i] = r
        self._log("confirmed", r)

    def confirmed(self, i):
        return self._confirmed.get(i)


def _flags(importer, supplier, incoterms: str | None, total: float | None, lines, graph, country: str | None = None,
           charges: list[dict] | None = None) -> list[Flag]:
    from jizen.countries import CIF_TERMS_MISSING_FREIGHT, FOB_TERMS_INCLUDING_FREIGHT, profile
    cp = profile(country)
    flags: list[Flag] = []
    if supplier is None:
        flags.append(Flag(id="supplier_new", status="amber", title_ja="未登録の仕入先", title_en="Supplier not on file",
                          question_ja="インボイス外の支払い(金型代・ロイヤルティ・無償提供部品など)はありますか？",
                          question_en="Any payments outside this invoice (moulds, royalties, parts supplied free)?",
                          answers=[{"id": "none", "ja": "なし", "en": "None"}, {"id": "yes", "ja": "あり(要加算)", "en": "Yes (must add)"}]))
    else:
        for a in graph.addons(importer.id, supplier.id):
            amt = int(a.get("amount_jpy") or 0)
            flags.append(Flag(
                id=f"addon:{a['kind']}", status="amber",
                title_ja=f"インボイス外の支払い: {a['label_ja']}", title_en=f"Paid outside the invoice: {a['label_en']}",
                question_ja=f"この仕入先に{a['label_ja']} ¥{amt:,} を別途支払っています ({a.get('paid_at')}, {a.get('ref')})。課税価格に加算しますか？",
                question_en=f"You paid this supplier ¥{amt:,} ({a['label_en']}) outside the invoice ({a.get('paid_at')}, {a.get('ref')}). Add it to the taxable value?",
                answers=[{"id": "add", "ja": "加算する", "en": "Add"}, {"id": "already", "ja": "加算済み", "en": "Already added"},
                         {"id": "unrelated", "ja": "本件と無関係", "en": "Not for these goods"}],
                amount_jpy=amt, evidence={**{k: a.get(k) for k in ("ref", "paid_at", "mof_case", "note_ja", "note_en")},
                                          "country": cp["code"], "law_ja": cp["law_ja"], "law_en": cp["law_en"],
                                          **({} if cp["code"] == "JP" else {"mof_case": cp["case_en"]})}))
    terms = (incoterms or "").strip().upper()
    term = terms.split()[0] if terms else ""
    charges = charges or []
    freight_rows = [c for c in charges if re.search(r"freight|insurance|shipping|運賃|保険|送料", c["label"], re.I)]
    ev = {"country": cp["code"], "basis": cp["basis"], "law_ja": cp["law_ja"], "law_en": cp["law_en"],
          **({"charges_on_invoice": freight_rows} if freight_rows else {})}
    if cp["basis"] == "CIF" and terms.startswith(CIF_TERMS_MISSING_FREIGHT):
        extra_ja = f" ({cp['note_ja']})" if cp["code"] == "IN" else ""
        extra_en = f" ({cp['note_en']})" if cp["code"] == "IN" else ""
        flags.append(Flag(id="cif", status="amber", title_ja=f"{term}条件: 運賃・保険料の加算",
                          title_en=f"{term} invoice: add freight and insurance",
                          question_ja=f"{cp['name_ja']}の課税価格はCIF。輸入港までの運賃と保険料を加算しましたか？{extra_ja}",
                          question_en=f"{cp['name_en']} values imports on a CIF basis. Freight and insurance to the port of import added?{extra_en}",
                          answers=[{"id": "added", "ja": "加算済み", "en": "Added"}, {"id": "na", "ja": "該当なし", "en": "Not applicable"}],
                          evidence=ev))
    elif cp["basis"] == "FOB" and terms.startswith(FOB_TERMS_INCLUDING_FREIGHT):
        flags.append(Flag(id="fob", status="amber", title_ja=f"{term}条件: 国際運賃・保険料の控除",
                          title_en=f"{term} invoice: deduct international freight and insurance",
                          question_ja=f"{cp['name_ja']}の課税価格はFOB基準。この価格に含まれる国際運賃・保険料を差し引きましたか？",
                          question_en=f"{cp['name_en']} values imports on an FOB basis. Did you deduct the international freight and insurance included in this price?",
                          answers=[{"id": "deducted", "ja": "控除済み", "en": "Deducted"}, {"id": "na", "ja": "含まれていない", "en": "Not included"}],
                          evidence=ev))
    amounts = [l.aligned.amount for l in lines]
    extra = sum(c["amount"] for c in charges if c.get("amount") is not None)
    if total is not None and amounts and all(a is not None for a in amounts) and abs(sum(amounts) + extra - total) > 0.01:
        diff = total - sum(amounts) - extra
        flags.append(Flag(id="total", status="amber", title_ja="合計が明細と一致しません", title_en="Total differs from the lines",
                          question_ja=f"明細の合計 {sum(amounts):,.2f}、インボイス合計 {total:,.2f} (差 {diff:+,.2f})。税・値引き・運賃の行ですか、それとも誤りですか？",
                          question_en=f"Lines add up to {sum(amounts):,.2f}; the invoice total is {total:,.2f} (difference {diff:+,.2f}). Tax, discount or freight rows, or an error?",
                          answers=[{"id": "explained", "ja": "税・値引き・運賃", "en": "Tax, discount or freight"},
                                   {"id": "checked", "ja": "誤りを確認済み", "en": "An error, checked"}]))
    return flags


def _say(trace, *args, **kw):
    if trace is not None:
        trace.emit(*args, **kw)


def process_image(data: bytes, content_type: str, deps: Deps, importer_id: str | None = None, trace=None,
                  country: str | None = None) -> Declaration:
    """trace (jizen.trace.Trace, optional): every step, model call and graph query is recorded for the live view."""
    t0 = time.monotonic()
    llm, graph, embedder = deps.llm, deps.graph, deps.embedder
    if trace is not None:
        from jizen.trace import TracedEmbedder, TracedGraph, TracedLLM
        kind = "Neo4j" if deps.settings.graph == "neo4j" else "in-memory graph"
        llm = TracedLLM(deps.llm, trace, deps.settings.reader_a, deps.settings.reader_b)
        graph = TracedGraph(deps.graph, trace, kind)
        embedder = TracedEmbedder(deps.embedder, trace)
    img = normalize_image(data, content_type)
    h = hashlib.sha256(img).hexdigest()
    now = deps.clock()
    _say(trace, "intake", "done", f"Photo normalised: upright JPEG, {len(img) // 1024} KB (fingerprint {h[:8]})",
         f"写真を正規化: JPEG {len(img) // 1024} KB (指紋 {h[:8]})")
    _say(trace, "intake", "info", "Two vision models now read the same photo in parallel, without seeing each other",
         "2つの視覚モデルが同じ写真を、互いを見ずに並行して読みます")
    a, b = read_invoice(img, llm, deps.settings)
    t_read = time.monotonic()
    for agent, r, m in (("reader_a", a, deps.settings.reader_a), ("reader_b", b, deps.settings.reader_b)):
        if r is None:
            _say(trace, agent, "fail", "No reading (timeout or error)", "読み取れず (時間切れ・エラー)", model=m)
        else:
            _say(trace, agent, "done", f"{len(r.lines)} lines · importer {r.importer_code or '?'} · invoice {r.invoice_no or '?'} · {r.incoterms or '?'} · total {r.total if r.total is not None else '?'}",
                 f"{len(r.lines)}行 · 輸入者 {r.importer_code or '?'} · 送り状 {r.invoice_no or '?'} · {r.incoterms or '?'} · 合計 {r.total if r.total is not None else '?'}",
                 model=m, ms=r.ms, detail={"lines": [l.desc for l in r.lines]})
    importer = load_importers().get(importer_id) if importer_id else None
    if importer is None:
        codes = [r.importer_code for r in (a, b) if r and r.importer_code]
        found = {i.id: i for c in codes if (i := importer_by_code(c))}
        if len(found) != 1:
            _say(trace, "importer", "fail", "Importer code unreadable, or the readers disagree: asking the broker",
                 "輸入者コードが読めない、または不一致: 通関士に確認します")
            raise ImporterNeeded("importer code unreadable or readers disagree")
        importer = next(iter(found.values()))
        _say(trace, "importer", "done", f"Consignee code {importer.code} → {importer.name_en}",
             f"輸入者コード {importer.code} → {importer.name_ja}")
    else:
        _say(trace, "importer", "done", f"Importer chosen by the user: {importer.name_en}", f"利用者が輸入者を選択: {importer.name_ja}")
    ref = a or b
    supplier = supplier_by_name(ref.supplier_name) or supplier_by_name((b or a).supplier_name)
    raw_cur = (a.currency if a and a.currency else (b.currency if b else None))
    iso, cur_sure = normalize_currency(raw_cur)
    if iso is None or iso not in FX:
        currency = "USD"  # values use the USD demo rate until the broker confirms (a red flag says so)
        cur_sure = "unknown" if raw_cur else "missing"
    else:
        currency = iso
    incoterms = (a.incoterms if a and a.incoterms else (b.incoterms if b else None))
    totals = [r.total for r in (a, b) if r and r.total is not None]
    total = totals[0] if totals else None
    fx = fx_rate(currency)
    aligned = align(a, b)
    if trace is not None:
        n_dis = sum(1 for l in aligned if not (l.num_agree and l.word_agree))
        _say(trace, "align", "done", f"Matched the two readings line by line: {len(aligned)} lines, {n_dis} where the readers disagree",
             f"2つの読み取りを行ごとに照合: {len(aligned)}行、不一致 {n_dis}行")
        _say(trace, "importer", "info", f"Supplier: {supplier.name if supplier else 'not on file'} · {currency} @ ¥{fx} · {incoterms or 'terms unread'}",
             f"仕入先: {supplier.name if supplier else '未登録'} · {currency} @ ¥{fx} · {incoterms or '条件不明'}")

    def one(t):
        r = resolve_line(t[0], t[1], importer.id, graph, embedder, llm, deps.settings, fx)
        if trace is not None:
            top = r.candidates[0] if r.candidates else None
            how = {"precedent": "approved history", "vector": "model proposal", "printed": "supplier's code",
                   "other_importer": "another client's approval"}.get(top.step if top else "", "no candidate")
            bad = [c.msg_en for c in r.checks if not c.ok]
            _say(trace, "checks", "done" if r.status == "green" else ("fail" if r.status == "red" else "info"),
                 f"Line {r.idx + 1} '{r.aligned.desc}': {r.status.upper()} · {fmt_hs(top.hs) if top else '—'} from {how}"
                 + (f" · {bad[0]}" if bad else "") + (f" · asks: {r.question_en}" if r.status != "green" and r.question_en else ""),
                 f"{r.idx + 1}行目「{r.aligned.desc}」: {({'green': '緑', 'amber': '要確認', 'red': '要対応'})[r.status]} · {fmt_hs(top.hs) if top else '—'}"
                 + (f" · {[c.msg_ja for c in r.checks if not c.ok][0]}" if bad else ""),
                 detail={"idx": r.idx, "status": r.status, "step": top.step if top else None})
        return r

    with ThreadPoolExecutor(4) as pool:
        lines = list(pool.map(one, enumerate(aligned)))
    from jizen.countries import profile as _profile
    cp = _profile(country)
    charges = (a.charges if a and a.charges else (b.charges if b else [])) or []
    flags = _flags(importer, supplier, incoterms, total, lines, graph, cp["code"], charges)
    if cur_sure != "ok":
        why_ja = {"missing": "通貨の記載が読めません", "unknown": f"通貨「{raw_cur}」を特定できません",
                  "ambiguous": f"通貨が「{raw_cur}」だけです ({currency}として計算)"}[cur_sure]
        why_en = {"missing": "No currency could be read", "unknown": f"Currency '{raw_cur}' is not recognised",
                  "ambiguous": f"The currency is written only as '{raw_cur}' (calculated as {currency})"}[cur_sure]
        flags.append(Flag(id="currency", status="amber" if cur_sure == "ambiguous" else "red",
                          title_ja="通貨の確認", title_en="Check the currency",
                          question_ja=f"{why_ja}。円換算は {currency} のレートで仮計算しています。原本の通貨を確認しましたか？",
                          question_en=f"{why_en}. Yen values use the {currency} rate for now. Checked the currency on the paper?",
                          answers=[{"id": "checked", "ja": "確認済み", "en": "Checked"}], evidence={"read_as": raw_cur}))
    for f in flags:
        _say(trace, "valuation" if f.id.startswith(("addon", "cif", "supplier")) else "checks",
             "fail" if f.status == "red" else "info", f"Document check: {f.title_en}", f"書類チェック: {f.title_ja}")
    decl_id = f"{importer.id}-{now:%Y%m%d%H%M%S}-{h[:6]}"
    dup = deps.store.recent_hash(h, now)
    if deps.store.get(decl_id):
        return deps.store.get(decl_id)
    t_end = time.monotonic()
    d = Declaration(decl_id=decl_id, importer=importer, supplier=supplier,
                    invoice_no=(a.invoice_no if a and a.invoice_no else (b.invoice_no if b else None)),
                    currency=currency, incoterms=incoterms, fx_rate=fx, total=total, received_at=now, lines=lines,
                    flags=flags, source_hash=h, duplicate=dup, readers_ok=sum(r is not None for r in (a, b)),
                    country=cp["code"], valuation_basis=cp["basis"], charges=charges,
                    timings_ms={"read": int((t_read - t0) * 1000), "resolve": int((t_end - t_read) * 1000),
                                "total": int((t_end - t0) * 1000)})
    deps.store.put(d, img)
    if trace is not None:
        c = {s: sum(l.status == s for l in lines) for s in ("green", "amber", "red")}
        _say(trace, "result", "done", f"Ready in {d.timings_ms['total'] / 1000:.1f} s: {c['green']} green, {c['amber']} amber, {c['red']} red, {len(flags)} document checks. The broker decides the rest",
             f"{d.timings_ms['total'] / 1000:.1f}秒で完了: 緑 {c['green']}・要確認 {c['amber']}・要対応 {c['red']}・書類 {len(flags)}件。残りは通関士が判断")
    return d


def confirm(decl_id: str, req: ConfirmRequest, deps: Deps) -> ConfirmResult:
    d = deps.store.get(decl_id)
    if d is None:
        raise KeyError(decl_id)
    prev = deps.store.confirmed(decl_id)
    if prev is not None:
        return prev.model_copy(update={"already_confirmed": True, "learned": []})
    dec = {x.idx: x.hs for x in req.decisions}
    ans = {x.id: x.answer for x in req.flags}
    missing = [f"line {l.idx + 1}" for l in d.lines if l.status != "green" and l.idx not in dec]
    missing += [f"flag {f.id}" for f in d.flags if f.id not in ans]
    bad = [f"line {i + 1}: {c}" for i, c in dec.items() if (hs_tree().get(re.sub(r'\D', '', c)) or None) is None
           or hs_tree()[re.sub(r'\D', '', c)].level != 6]
    if missing or bad:
        raise NotReady(missing + bad)
    now = deps.clock()
    broker = (req.broker or "田中").strip()[:20] or "田中"
    learned = []
    chosen: dict[int, str] = {}
    for l in d.lines:
        code = re.sub(r"\D", "", dec.get(l.idx) or (l.candidates[0].hs if l.candidates else ""))
        chosen[l.idx] = code
        if not code:
            continue
        n = deps.graph.learn(d.importer.id, l.aligned.desc, code, broker, decl_id, now)
        if l.aligned.desc_b and l.status != "green":  # readers disagreed on the wording: remember both spellings
            deps.graph.learn(d.importer.id, l.aligned.desc_b, code, broker, decl_id, now)
        if l.status != "green":
            learned.append({"desc": l.aligned.desc, "hs": fmt_hs(code), "importer": d.importer.id,
                            "importer_name": d.importer.name_ja, "approved_by": broker, "n": n})
    add_total = sum(f.amount_jpy or 0 for f in d.flags if f.id.startswith("addon:") and ans.get(f.id) == "add")
    base = sum(l.value_jpy or 0 for l in d.lines)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["line", "description", "hs6", "national_code", "qty", "unit", "unit_price", "amount", "currency",
                "value_jpy", "addon_alloc_jpy", "taxable_value_jpy_before_freight", "origin", "basis", "approved_by"])
    for l in d.lines:
        v = l.value_jpy or 0
        alloc = round(add_total * v / base) if base else 0
        top = next((c for c in l.candidates if c.hs == chosen[l.idx]), None)
        w.writerow([l.idx + 1, l.aligned.desc, fmt_hs(chosen[l.idx]), f"{d.country}: to confirm", l.aligned.qty, l.aligned.unit,
                    l.aligned.unit_price, l.aligned.amount, d.currency, v, alloc, v + alloc, l.aligned.origin or "",
                    (top.step if top else "manual"), broker])
    flag_lines_ja = [f"- {f.title_ja}: {next((a['ja'] for a in f.answers if a['id'] == ans[f.id]), ans[f.id])}" for f in d.flags]
    flag_lines_en = [f"- {f.title_en}: {next((a['en'] for a in f.answers if a['id'] == ans[f.id]), ans[f.id])}" for f in d.flags]
    report_ja = "\n".join([f"事前チェック報告 {decl_id}", f"輸入者: {d.importer.name_ja} / 仕入先: {d.supplier.name if d.supplier else '未登録'}",
                           f"インボイス: {d.invoice_no} ({d.incoterms}, {d.currency}, 換算 {d.fx_rate}円)",
                           f"明細 {len(d.lines)} 行: 承認済み一致 {sum(l.status == 'green' for l in d.lines)} / 確認 {sum(l.status != 'green' for l in d.lines)}",
                           *flag_lines_ja, f"インボイス外支払いの加算: ¥{add_total:,}", f"承認: {broker} {now:%Y-%m-%d %H:%M}"])
    report_en = "\n".join([f"Pre-audit report {decl_id}", f"Importer: {d.importer.name_en} / Supplier: {d.supplier.name if d.supplier else 'not on file'}",
                           f"Invoice: {d.invoice_no} ({d.incoterms}, {d.currency}, rate ¥{d.fx_rate})",
                           f"{len(d.lines)} lines: matched approved {sum(l.status == 'green' for l in d.lines)} / asked {sum(l.status != 'green' for l in d.lines)}",
                           *flag_lines_en, f"Added for payments outside the invoice: ¥{add_total:,}", f"Approved by {broker} {now:%Y-%m-%d %H:%M}"])
    deps.graph.record_decl(decl_id, d.importer.id, d.supplier.id if d.supplier else None, d.invoice_no, now, d.source_hash,
                           {"flags": ans, "lines": {str(k): v for k, v in chosen.items()}, "broker": broker})
    res = ConfirmResult(decl_id=decl_id, learned=learned, csv=buf.getvalue(), report_ja=report_ja, report_en=report_en,
                        already_confirmed=False)
    deps.store.confirm(decl_id, res)
    return res
