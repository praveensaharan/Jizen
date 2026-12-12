import json
from types import SimpleNamespace

import openai
import pytest

from itsumono.config import load_settings
from itsumono.llm import FakeLLM, FoundryLLM, LLMError, NebiusLLM, cosine, make_llm


def cos(a, b):
    return cosine(a, b)


def _settings(tmp_path, monkeypatch, **env):
    for k in ["NEBIUS_API_KEY", "ITSUMONO_LLM", "AZURE_AI_ENDPOINT", "AZURE_AI_API_KEY", "MODEL_DEPLOYMENT"]:
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    return load_settings(env_file=tmp_path / "missing.env")


def test_fake_llm_pops_script_and_raises():
    f = FakeLLM({"m": [{"a": 1}, LLMError("boom")]})
    assert f.chat_json("m", "", "", {}, 5) == {"a": 1}
    with pytest.raises(LLMError):
        f.chat_json("m", "", "", {}, 5)
    assert f.chat_json("m", "", "", {}, 5) == {}  # empty queue
    assert f.chat_json("other", "", "", {}, 5) == {}


def test_fake_vision_unscripted_raises_and_scripted_works():
    f = FakeLLM({"v": [{"lines": []}]})
    assert f.vision_json("v", b"x", "", "", {}, 5) == {"lines": []}
    with pytest.raises(LLMError, match="unscripted"):
        f.vision_json("v", b"x", "", "", {}, 5)
    with pytest.raises(LLMError, match="unscripted"):
        f.vision_json("zz", b"x", "", "", {}, 5)


def test_fake_embed_similarity():
    e = FakeLLM().embed(["白いの", "白いの3", "ビール"])
    assert len(e[0]) == 64
    assert cos(e[0], e[1]) > cos(e[0], e[2])
    assert FakeLLM().embed(["白いの"]) == [e[0]]


def test_make_llm_dispatch(tmp_path, monkeypatch):
    assert isinstance(make_llm(_settings(tmp_path, monkeypatch)), FakeLLM)
    s = _settings(tmp_path, monkeypatch, NEBIUS_API_KEY="k")
    assert isinstance(make_llm(s), NebiusLLM)
    s = _settings(tmp_path, monkeypatch, ITSUMONO_LLM="foundry", AZURE_AI_ENDPOINT="https://x.example",
                  AZURE_AI_API_KEY="k", MODEL_DEPLOYMENT="dep")
    assert s.foundry_deployment == "dep"
    assert isinstance(make_llm(s), FoundryLLM)
    with pytest.raises(NotImplementedError):
        make_llm(s).embed(["a"])


class _Completions:
    def __init__(self, outcomes):
        self.outcomes, self.calls = list(outcomes), []

    def create(self, **kw):
        self.calls.append(kw)
        o = self.outcomes.pop(0)
        if isinstance(o, Exception):
            raise o
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=o))])


def _llm(tmp_path, monkeypatch, outcomes):
    llm = NebiusLLM(_settings(tmp_path, monkeypatch, NEBIUS_API_KEY="SECRETKEY"))
    comp = _Completions(outcomes)
    llm._client = SimpleNamespace(chat=SimpleNamespace(completions=comp))
    return llm, comp


def _http_err(cls, code):
    import httpx
    req = httpx.Request("POST", "https://x/v1/chat/completions")
    return cls("bad SECRETKEY", response=httpx.Response(code, request=req), body=None)


SCHEMA = {"type": "object", "required": ["ok"]}


def test_vision_sends_data_url_and_schema(tmp_path, monkeypatch):
    llm, comp = _llm(tmp_path, monkeypatch, [json.dumps({"ok": True})])
    assert llm.vision_json("m", b"\xff\xd8abc", "sys", "usr", SCHEMA, 7) == {"ok": True}
    kw = comp.calls[0]
    parts = kw["messages"][1]["content"]
    assert any(p["type"] == "text" for p in parts)
    img = next(p for p in parts if p["type"] == "image_url")
    assert img["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert kw["response_format"]["type"] == "json_schema"
    assert kw["timeout"] == 7 and kw["model"] == "m"


def test_400_retries_with_json_object(tmp_path, monkeypatch):
    llm, comp = _llm(tmp_path, monkeypatch, [_http_err(openai.BadRequestError, 400), '{"ok": 1}'])
    assert llm.chat_json("m", "sys", "u", SCHEMA, 5) == {"ok": 1}
    assert comp.calls[1]["response_format"] == {"type": "json_object"}
    assert "required" in comp.calls[1]["messages"][0]["content"]


def test_errors_wrapped_without_key(tmp_path, monkeypatch):
    import httpx
    for out in [openai.APITimeoutError(httpx.Request("POST", "https://x")),
                _http_err(openai.InternalServerError, 500),
                "not json", '{"nope": 1}', "[1]", None]:
        llm, _ = _llm(tmp_path, monkeypatch, [out])
        with pytest.raises(LLMError) as ei:
            llm.chat_json("modelX", "s", "u", SCHEMA, 5)
        assert "modelX" in str(ei.value) and "SECRETKEY" not in str(ei.value)


def test_missing_key_raises(tmp_path, monkeypatch):
    llm = NebiusLLM(_settings(tmp_path, monkeypatch))
    with pytest.raises(LLMError):
        llm.chat_json("m", "", "", {}, 1)


def test_embed_wraps_errors(tmp_path, monkeypatch):
    llm = NebiusLLM(_settings(tmp_path, monkeypatch, NEBIUS_API_KEY="SECRETKEY"))

    class Emb:
        def create(self, **kw):
            raise RuntimeError("x SECRETKEY")
    llm._client = SimpleNamespace(embeddings=Emb())
    with pytest.raises(LLMError) as ei:
        llm.embed(["a"])
    assert "SECRETKEY" not in str(ei.value)


def test_foundry_uses_deployment(tmp_path, monkeypatch):
    s = _settings(tmp_path, monkeypatch, ITSUMONO_LLM="foundry", AZURE_AI_ENDPOINT="https://x.example/",
                  AZURE_AI_API_KEY="k", MODEL_DEPLOYMENT="dep")
    llm = FoundryLLM(s)
    assert str(llm._client.base_url) == "https://x.example/openai/v1/"
    comp = _Completions(['{"ok": 1}'])
    llm._client = SimpleNamespace(chat=SimpleNamespace(completions=comp))
    llm.chat_json("ignored", "s", "u", SCHEMA, 5)
    assert comp.calls[0]["model"] == "dep"


@pytest.mark.nebius
def test_nebius_live_roundtrip():
    s = load_settings()
    llm = NebiusLLM(s)
    assert "ok" in llm.chat_json(s.text_model, "Reply JSON.", 'Return {"ok": true}',
                                 {"type": "object", "required": ["ok"]}, 30)
    assert len(llm.embed(["白菜"])[0]) >= 256


def test_temperature_only_for_nebius(tmp_path, monkeypatch):
    s = _settings(tmp_path, monkeypatch, ITSUMONO_LLM="foundry", AZURE_AI_ENDPOINT="https://x.example",
                  AZURE_AI_API_KEY="k", MODEL_DEPLOYMENT="dep", NEBIUS_API_KEY="k2")
    f, n = FoundryLLM(s), NebiusLLM(s)
    for llm, expect in [(f, False), (n, True)]:
        comp = _Completions(['{"ok": 1}', '{"ok": 1}'])
        llm._client = SimpleNamespace(chat=SimpleNamespace(completions=comp))
        llm.chat_json("m", "s", "u", SCHEMA, 5)
        llm.vision_json("m", b"\xff\xd8", "s", "u", SCHEMA, 5)
        for kw in comp.calls:
            assert ("temperature" in kw) is expect
            if expect:
                assert kw["temperature"] == 0


def test_foundry_400_fallback_has_no_temperature(tmp_path, monkeypatch):
    s = _settings(tmp_path, monkeypatch, ITSUMONO_LLM="foundry", AZURE_AI_ENDPOINT="https://x.example",
                  AZURE_AI_API_KEY="k", MODEL_DEPLOYMENT="dep")
    llm = FoundryLLM(s)
    comp = _Completions([_http_err(openai.BadRequestError, 400), '{"ok": 1}'])
    llm._client = SimpleNamespace(chat=SimpleNamespace(completions=comp))
    llm.chat_json("m", "s", "u", SCHEMA, 5)
    assert len(comp.calls) == 2 and all("temperature" not in c for c in comp.calls)
