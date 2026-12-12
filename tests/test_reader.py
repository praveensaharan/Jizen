import time

import pytest

from itsumono.config import load_settings
from itsumono.llm import FakeLLM, LLMError
from itsumono.align import align
from itsumono.reader import ReaderError, read_image, read_text
from tests.helpers import make_jpeg, reader_json

S = load_settings(env_file=None)
A, B = S.reader_a, S.reader_b
JPEG = make_jpeg(100, 100)


def test_both_ok():
    llm = FakeLLM({A: [reader_json([("白いの", 3)])], B: [reader_json([("白いの", 3)])]})
    a, b = read_image(JPEG, llm, S)
    assert a.model == A and b.model == B and a.customer_code == "C001" and a.lines[0].qty == 3


def test_one_reader_fails_no_green_possible():
    llm = FakeLLM({A: [LLMError("timeout")], B: [reader_json([("白いの", 3)])]})
    a, b = read_image(JPEG, llm, S)
    assert a is None and all(not l.qty_agree for l in align(a, b))


def test_both_readers_fail_raises():
    with pytest.raises(ReaderError):
        read_image(JPEG, FakeLLM({A: [LLMError("x")], B: [LLMError("y")]}), S)


def test_missing_keys_is_failure():
    llm = FakeLLM({A: [{"oops": 1}], B: [reader_json([("x", 1)])]})
    a, b = read_image(JPEG, llm, S)
    assert a is None and b is not None


def test_parallel():
    class Slow(FakeLLM):
        def vision_json(self, model, *a, **k):
            time.sleep(0.4)
            return reader_json([("x", 1)])
    t = time.time()
    read_image(JPEG, Slow(), S)
    assert time.time() - t < 0.7


def test_prompts_exclude_catalog_and_pass_timeout():
    seen = {}
    class Spy(FakeLLM):
        def vision_json(self, model, img, system, user, schema, timeout_s):
            seen[model] = (system, user, timeout_s)
            return reader_json([("x", 1)])
    read_image(JPEG, Spy(), S)
    assert seen[A][2] == S.read_timeout_s
    assert "ビール" not in seen[A][0] + seen[A][1]


def test_cache(tmp_path):
    from dataclasses import replace
    s = replace(S, read_cache_dir=str(tmp_path))
    llm = FakeLLM({A: [reader_json([("x", 1)])], B: [reader_json([("x", 1)])]})
    read_image(JPEG, llm, s)
    assert len(list(tmp_path.glob("*.json"))) == 2
    a, b = read_image(JPEG, FakeLLM(), s)  # unscripted would fail without cache
    assert a is not None and b is not None


def test_read_text():
    llm = FakeLLM({S.text_model: [{"customer_code": None, "lines": [{"raw": "pyaaz", "qty": 10, "unit": "kg", "code": None, "row_hint": None}]}]})
    r = read_text("pyaaz 10 kilo", llm, S)
    assert r.model == S.text_model and r.lines[0].raw == "pyaaz"


def _hang_settings():
    from dataclasses import replace
    return replace(S, read_timeout_s=0.3)


def test_hung_reader_bounded():
    class Hang(FakeLLM):
        def vision_json(self, model, *a, **k):
            if model == A:
                time.sleep(2)
            return reader_json([("x", 1)])
    t = time.time()
    a, b = read_image(JPEG, Hang(), _hang_settings())
    assert time.time() - t < 1.0 and a is None and b is not None


def test_both_hung_raises_fast():
    class Hang(FakeLLM):
        def vision_json(self, model, *a, **k):
            time.sleep(2)
    t = time.time()
    with pytest.raises(ReaderError):
        read_image(JPEG, Hang(), _hang_settings())
    assert time.time() - t < 1.0
