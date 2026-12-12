"""Read an order: two vision models in parallel for photos, one text model for messages."""
from __future__ import annotations

import hashlib
import re
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from pathlib import Path

from itsumono.llm import LLMError
from itsumono.models import ReadLine, Reading
from itsumono.prompts import READER_SCHEMA, READER_SYSTEM, READER_USER, TEXT_SYSTEM


class ReaderError(Exception):
    """No reader produced a usable reading."""


def _parse(model: str, data: dict, ms: int) -> Reading:
    if not isinstance(data, dict) or "lines" not in data or not isinstance(data["lines"], list):
        raise LLMError(f"{model}: missing keys")
    lines = []
    for item in data["lines"]:
        if not isinstance(item, dict) or not isinstance(item.get("raw"), str):
            raise LLMError(f"{model}: bad line")
        try:
            lines.append(ReadLine(raw=item["raw"], qty=item.get("qty"), unit=item.get("unit"),
                                  code=item.get("code"), row_hint=item.get("row_hint")))
        except ValueError:
            raise LLMError(f"{model}: bad line") from None
    cc = data.get("customer_code")
    return Reading(model=model, customer_code=cc if isinstance(cc, str) and cc.strip() else None, lines=lines, ms=ms)


def _cache_path(settings, img: bytes, model: str) -> Path | None:
    if not settings.read_cache_dir:
        return None
    slug = re.sub(r"[^A-Za-z0-9._-]+", "_", model)
    return Path(settings.read_cache_dir) / f"{hashlib.sha256(img).hexdigest()}_{slug}.json"


def _one(img: bytes, model: str, llm, settings) -> Reading | None:
    path = _cache_path(settings, img, model)
    if path is not None and path.is_file():
        try:
            return Reading.model_validate_json(path.read_text(encoding="utf-8"))
        except ValueError:
            pass
    t0 = time.monotonic()
    try:
        data = llm.vision_json(model, img, READER_SYSTEM, READER_USER, READER_SCHEMA, settings.read_timeout_s)
        reading = _parse(model, data, int((time.monotonic() - t0) * 1000))
    except LLMError:
        return None
    if path is not None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(reading.model_dump_json(), encoding="utf-8")
        except OSError:
            pass
    return reading


def read_image(img: bytes, llm, settings) -> tuple[Reading | None, Reading | None]:
    # One wall-clock deadline for both readers; a hung call is abandoned, never waited on.
    deadline = time.monotonic() + settings.read_timeout_s + 0.5
    pool = ThreadPoolExecutor(2)
    try:
        futs = [pool.submit(_one, img, m, llm, settings) for m in (settings.reader_a, settings.reader_b)]
        res: list[Reading | None] = []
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


def read_text(text: str, llm, settings) -> Reading:
    t0 = time.monotonic()
    try:
        data = llm.chat_json(settings.text_model, TEXT_SYSTEM, text, READER_SCHEMA, settings.read_timeout_s)
        return _parse(settings.text_model, data, int((time.monotonic() - t0) * 1000))
    except LLMError as exc:
        raise ReaderError(str(exc)) from None
