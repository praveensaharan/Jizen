import json
from types import SimpleNamespace

import pytest

from itsumono.data import load_aliases, load_catalog
from itsumono.graph import build_embeddings, check_index_dims, embeddings_cache_path
from itsumono.llm import FakeLLM


def test_cache_is_used_and_filled(tmp_path):
    cat, al = load_catalog(), load_aliases()
    path = tmp_path / "m.json"
    a = build_embeddings(FakeLLM(), cat, al, path, "A")
    raw = json.loads(path.read_text())
    assert raw["model"] == "A" and raw["dim"] == 64 and raw["vectors"]

    def boom(texts):
        raise AssertionError("re-embedded known text")

    assert build_embeddings(FakeLLM(embed_fn=boom), cat, al, path, "A") == a


def test_no_path_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    build_embeddings(FakeLLM(), load_catalog(), load_aliases())
    assert list(tmp_path.iterdir()) == []


def test_cache_rejects_other_dim_and_model(tmp_path):
    cat, al = load_catalog(), load_aliases()
    path = tmp_path / "m.json"
    path.write_text(json.dumps({"model": "A", "dim": 4, "vectors": {}}))
    with pytest.raises(ValueError):
        build_embeddings(FakeLLM(), cat, al, path, "A", dim=8)
    with pytest.raises(ValueError):  # new vectors (64-d) disagree with the cache's dim 4
        build_embeddings(FakeLLM(), cat, al, path, "A")
    with pytest.raises(ValueError):
        build_embeddings(FakeLLM(), cat, al, path, "B")


def test_cache_path_none_for_fake_llm():
    assert embeddings_cache_path(SimpleNamespace(llm="fake", embed_model="Q/x")) is None
    assert embeddings_cache_path(SimpleNamespace(llm="nebius", embed_model="Q/x")).name == "Q_x.json"


def test_check_index_dims():
    check_index_dims({}, 8)
    check_index_dims({"sku_embedding": 8, "alias_embedding": 8}, 8)
    with pytest.raises(ValueError, match="64→4096.*--reset"):
        check_index_dims({"sku_embedding": 64}, 4096)
