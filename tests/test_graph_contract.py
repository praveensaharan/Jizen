"""GraphStore contract: always against MemoryGraph, against Neo4jGraph under -m neo4j."""
from __future__ import annotations

import warnings
from datetime import timedelta

import pytest

from itsumono.config import load_settings
from itsumono.data import load_aliases, load_catalog, load_customers, load_history
from itsumono.graph import (MemoryGraph, Neo4jGraph, build_embeddings, embeddings_cache_path, memory_graph, seed)
from itsumono.llm import FakeLLM, make_llm
from itsumono.normalize import alias_key
from tests.conftest import CODE_DAIKON, CODE_HAKUSAI, CODE_KEG, NOW


def _seed_neo4j(settings, llm, cache_path=None, model=""):
    gr = Neo4jGraph(settings)
    cat, cust, al, hist = load_catalog(), load_customers(), load_aliases(), load_history()
    seed(gr, cat, cust, al, hist, build_embeddings(llm, cat, al, cache_path, model), reset=True)
    return gr


@pytest.fixture(scope="session")
def _neo4j_graph():
    s = load_settings()
    if not s.neo4j_uri:
        pytest.skip("NEO4J_URI not set")
    gr = _seed_neo4j(s, FakeLLM())  # 64-d fake vectors, test-only
    yield gr
    # restore the demo graph with the real embedding model (cached per model)
    if s.llm == "nebius":
        _seed_neo4j(s, make_llm(s), embeddings_cache_path(s), s.embed_model)
    else:
        warnings.warn("NEBIUS_API_KEY not set: demo graph left with 64-d fake vectors; run scripts/seed_graph.py --reset")
    gr.close()


@pytest.fixture(params=["memory", pytest.param("neo4j", marks=pytest.mark.neo4j)])
def g(request, llm):
    if request.param == "memory":
        return memory_graph(llm)
    return request.getfixturevalue("_neo4j_graph")


def test_lookups(g):
    assert g.sku(CODE_HAKUSAI).name_ja.startswith("白菜")
    assert g.sku("nope") is None
    assert g.customer("sakura").code == "C001"
    assert g.customer_by_code("C002").id == "torimasa"
    assert g.customer("nope") is None and g.customer_by_code("nope") is None


def test_customer_alias_is_per_customer(g):
    assert [c.name_ja for c in g.customer_alias("torimasa", alias_key("白いの"))][0].startswith("白菜")
    assert g.customer_alias("sakura", alias_key("白いの")) == []


def test_unconfirmed_alias_not_loaded(g):
    assert g.customer_alias("sakura", alias_key("ウーロン")) == []


def test_global_alias_offers_both_meanings(g):
    res = g.global_alias(alias_key("白いの"), exclude_customer="sakura")
    names = {c.name_ja for c in res}
    assert any("白菜" in n for n in names) and any("大根" in n for n in names)
    assert all(c.step == "global_alias" for c in res)
    assert any(c.reason.startswith("焼鳥 とり政: ") for c in res)
    assert [c.n for c in res] == sorted((c.n for c in res), reverse=True)
    assert g.global_alias(alias_key("白いの"), exclude_customer="torimasa")[0].sku == CODE_DAIKON


def test_learn_increments_and_is_visible(g):
    sku = g.global_alias(alias_key("白いの"), "sakura")[0].sku
    assert g.learn("sakura", alias_key("白いの"), sku, "審査員", "o1", NOW) == 1
    assert g.learn("sakura", alias_key("白いの"), sku, "審査員", "o2", NOW) == 2
    top = g.customer_alias("sakura", alias_key("白いの"))[0]
    assert top.sku == sku and top.taught_by == "審査員" and top.n == 2 and top.step == "customer_alias"


def test_usual_basket_saturday(g):
    items, n, stab = g.usual_basket("sakura", 5, NOW)
    assert n >= 4 and stab >= 0.7 and len(items) >= 9
    assert all(c.step == "usual" and c.qty for c in items)


def test_usual_basket_unknown_customer_is_empty(g):
    assert g.usual_basket("nope", 5, NOW) == ([], 0, 0.0)


def test_vector_candidates_finds_hakusai(g, llm):
    # FakeLLM embeddings are char-based and SKU text is "name_ja name_en", so the brief's bare "白菜 3玉"
    # query ranks wine/miso first; the query mirrors the SKU text shape instead.
    res = g.vector_candidates(llm.embed(["白菜 Napa cabbage 3"])[0], 5)
    assert any("白菜" in c.name_ja for c in res)
    assert len({c.sku for c in res}) == len(res) and all(c.step == "vector" for c in res)
    assert [c.score for c in res] == sorted((c.score for c in res), reverse=True)


def test_record_order_and_recent_hashes(g):
    g.record_order("sakura", "t_o1", NOW - timedelta(minutes=30), "fax", "hash-1", [(CODE_KEG, 2.0, "樽")])
    g.record_order("sakura", "t_o2", NOW - timedelta(hours=5), "fax", "hash-old", [(CODE_KEG, 2.0, "樽")])
    assert g.recent_hashes("sakura", NOW) == ["hash-1"]
    assert g.recent_hashes("torimasa", NOW) == []


def test_subgraph_shape(g):
    sg = g.subgraph("torimasa")
    ids = {n["id"] for n in sg["nodes"]}
    assert len(ids) == len(sg["nodes"]) and "c:torimasa" in ids and f"s:{CODE_HAKUSAI}" in ids
    assert {n["group"] for n in sg["nodes"]} == {"customer", "alias", "sku"}
    assert all(e["from"] in ids and e["to"] in ids for e in sg["edges"])
    means = [e for e in sg["edges"] if e["label"]]
    assert means and all(e["label"].startswith("n=") and " · " in e["label"] for e in means)
    assert any(e["label"] == "" for e in sg["edges"])


def test_memory_seed_edges_from_history():
    cat, cust, al, hist = load_catalog(), load_customers(), load_aliases(), load_history()
    mg = MemoryGraph(cat, cust, al, hist, build_embeddings(FakeLLM(), cat, al))
    c = mg.customer_alias("sakura", alias_key("生中樽"))[0]
    assert c.taught_by == "履歴" and c.n >= 1
