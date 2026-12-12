"""Two independent vision readers in parallel, with one wall-clock deadline. Optional read cache for rehearsal."""
from __future__ import annotations

import hashlib
import re
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from pathlib import Path

from itsumono.llm import LLMError
from jizen.data import hs_digits
from jizen.models import InvLine, InvReading
from jizen.prompts import READER_SCHEMA, READER_SYSTEM, READER_USER


class ReaderError(Exception):
    pass


def _num(v):
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        t = re.sub(r"[^\d.\-]", "", v.replace(",", ""))
        try:
            return float(t) if t else None
        except ValueError:
            return None
    return None


def _str(v):
    return v.strip() if isinstance(v, str) and v.strip() else None


def parse_reading(model: str, data: dict, ms: int) -> InvReading:
    if not isinstance(data, dict) or not isinstance(data.get("lines"), list):
        raise LLMError(f"{model}: missing lines")
    lines = []
    for i, it in enumerate(data["lines"]):
        if not isinstance(it, dict) or not _str(it.get("desc")):
            continue
        row = it.get("row")
        lines.append(InvLine(desc=_str(it["desc"]), qty=_num(it.get("qty")), unit=_str(it.get("unit")),
                             unit_price=_num(it.get("unit_price")), amount=_num(it.get("amount")),
                             hs=hs_digits(it.get("hs")), origin=_str(it.get("origin")),
                             row=row if isinstance(row, int) else None, handwritten=bool(it.get("handwritten"))))
    charges = []
    for c in data.get("charges") or []:
        if isinstance(c, dict) and _str(c.get("label")) and _num(c.get("amount")) is not None:
            charges.append({"label": _str(c["label"]), "amount": _num(c["amount"])})
    return InvReading(model=model, importer_code=_str(data.get("importer_code")), supplier_name=_str(data.get("supplier_name")),
                      invoice_no=_str(data.get("invoice_no")), currency=_str(data.get("currency")),
                      incoterms=_str(data.get("incoterms")), total=_num(data.get("total")), lines=lines, ms=ms, charges=charges)


def _cache_path(settings, img: bytes, model: str) -> Path | None:
    d = getattr(settings, "read_cache_dir", "")
    if not d:
        return None
    return Path(d) / f"jizen_{hashlib.sha256(img).hexdigest()[:24]}_{re.sub(r'[^A-Za-z0-9._-]+', '_', model)}.json"


LONG_CALL_S = 45.0      # per-call HTTP timeout; the wall-clock deadline below decides how long we wait
DENSE_LINES = 15        # a page this dense may take the slower reader longer


def _one(img: bytes, model: str, llm, settings) -> InvReading | None:
    p = _cache_path(settings, img, model)
    if p is not None and p.is_file():
        try:
            return InvReading.model_validate_json(p.read_text(encoding="utf-8"))
        except ValueError:
            pass
    t0 = time.monotonic()
    try:
        data = llm.vision_json(model, img, READER_SYSTEM, READER_USER, READER_SCHEMA, max(LONG_CALL_S, settings.read_timeout_s))
        r = parse_reading(model, data, int((time.monotonic() - t0) * 1000))
    except LLMError:
        return None
    if p is not None:
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(r.model_dump_json(), encoding="utf-8")
        except OSError:
            pass
    return r


def read_invoice(img: bytes, llm, settings) -> tuple[InvReading | None, InvReading | None]:
    """Normal pages: both readers within read_timeout_s. Dense pages (the first reading has >= DENSE_LINES lines):
    the slower reader gets until max(read_timeout_s, 2 x the first reader's time), capped at LONG_CALL_S."""
    from concurrent.futures import FIRST_COMPLETED, wait
    t0 = time.monotonic()
    deadline = t0 + settings.read_timeout_s + 0.5
    pool = ThreadPoolExecutor(2)
    try:
        futs = [pool.submit(_one, img, m, llm, settings) for m in (settings.reader_a, settings.reader_b)]
        done, pending = wait(futs, timeout=max(0.0, deadline - time.monotonic()), return_when=FIRST_COMPLETED)
        if not done:  # neither reader by the base deadline: wait for the first one up to LONG_CALL_S, never 503 early
            done, pending = wait(futs, timeout=max(0.0, t0 + LONG_CALL_S - time.monotonic()), return_when=FIRST_COMPLETED)
            deadline = time.monotonic()
        if done and pending:
            first = next(iter(done))
            try:
                r0 = first.result()
            except Exception:
                r0 = None
            if r0 is not None and len(r0.lines) >= DENSE_LINES:
                deadline = t0 + min(LONG_CALL_S, max(settings.read_timeout_s, 2 * (time.monotonic() - t0))) + 0.5
        res = []
        for f in futs:
            try:
                res.append(f.result(timeout=max(0.0, deadline - time.monotonic())))
            except (FutureTimeout, Exception):
                res.append(None)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    a, b = res
    if a is None and b is None:
        raise ReaderError("both readers failed / 両方の読み取りに失敗しました")
    return a, b
