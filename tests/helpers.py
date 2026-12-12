"""Shared test helpers (images, readings, raw reader JSON)."""
from __future__ import annotations

import io

from PIL import Image

from itsumono.models import ReadLine, Reading


def make_jpeg(w: int, h: int, exif_orientation: int | None = None) -> bytes:
    img = Image.new("RGB", (w, h), (200, 200, 200))
    buf = io.BytesIO()
    if exif_orientation is not None:
        exif = Image.Exif()
        exif[0x0112] = exif_orientation
        img.save(buf, "JPEG", exif=exif)
    else:
        img.save(buf, "JPEG")
    return buf.getvalue()


def make_heic(w: int, h: int) -> bytes:
    import pillow_heif

    pillow_heif.register_heif_opener()
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (120, 160, 200)).save(buf, "HEIF")
    return buf.getvalue()


def reading(lines, model: str = "m", customer_code: str | None = None, ms: int = 1) -> Reading:
    """lines: (raw, qty, unit, code) tuples."""
    return Reading(model=model, customer_code=customer_code, ms=ms,
                   lines=[ReadLine(raw=r, qty=q, unit=u, code=c) for r, q, u, c in lines])


def reader_json(lines, customer_code: str | None = "C001") -> dict:
    """lines: tuples (raw, qty[, unit[, code]]) -> the dict a vision model returns."""
    out = []
    for i, t in enumerate(lines):
        t = tuple(t) + (None,) * (4 - len(t))
        out.append({"raw": t[0], "qty": t[1], "unit": t[2], "code": t[3], "row_hint": i + 1})
    return {"customer_code": customer_code, "lines": out}


# ---- AlignedLine helpers (resolver/status tests) ----
import re as _re  # noqa: E402

from itsumono.models import AlignedLine  # noqa: E402


def agreed(raw: str, qty, unit: str | None = None, code: str | None = None) -> AlignedLine:
    return AlignedLine(raw=raw, raw_b=raw, qty=qty, qty_b=qty, unit=unit, unit_b=unit, code=code,
                       row_hint=None, qty_agree=True, word_agree=True)


def disagreed_qty(raw: str, qty, qty_b, unit: str | None = None) -> AlignedLine:
    return AlignedLine(raw=raw, raw_b=raw, qty=qty, qty_b=qty_b, unit=unit, unit_b=unit, code=None,
                       row_hint=None, qty_agree=False, word_agree=True)


def first_word(name_ja: str) -> str:
    """Leading product word: everything before the first full/half-width bracket or whitespace.

    "白菜（1玉）" -> "白菜"; "生ビール樽10L" has no bracket -> unchanged.
    """
    return _re.split(r"[（(\s]", name_ja, maxsplit=1)[0]


# ---- scripted LLM (pipeline tests) ----
from itsumono.llm import FakeLLM, LLMError  # noqa: E402


class ScriptedLLM(FakeLLM):
    """FakeLLM with helpers that enqueue reader / text-model replies by configured model id."""

    def __init__(self, settings, **kw):
        super().__init__(**kw)
        self.settings = settings

    def _q(self, model, item, times=1):
        self.script.setdefault(model, []).extend([item] * times)

    def queue_reading(self, customer_code, lines, times=1):
        """lines: (raw, qty, unit, code). Same JSON to both readers, so they agree."""
        for m in (self.settings.reader_a, self.settings.reader_b):
            self._q(m, reader_json(lines, customer_code), times)

    def queue_text(self, lines):
        """lines: (raw, qty, unit)."""
        self._q(self.settings.text_model, reader_json([(r, q, u, None) for r, q, u in lines], None))

    def fail_both_readers(self):
        for m in (self.settings.reader_a, self.settings.reader_b):
            self._q(m, LLMError("scripted failure"))
