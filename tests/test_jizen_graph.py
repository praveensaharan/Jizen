"""jizen.graph.MemoryGraph against the graph contract in jizen/graph.py (offline, no Neo4j).

Expected values come from the seed loaders (load_precedents, load_addons, load_importers, load_suppliers),
not from hard-coded copies of jizen/data. Every test builds its own MemoryGraph, so nothing leaks between tests.
Known MemoryGraph/Neo4jGraph differences are pinned as strict xfails at the end of the file.
"""
from __future__ import annotations

import hashlib
import threading
from datetime import datetime
from functools import lru_cache

import numpy as np
import pytest

from jizen.data import (EMBED_DIM, JST, hs6_codes, hs_path, hs_text, load_addons, load_hs_embeddings, load_importers,
                        load_precedents, load_suppliers, norm_desc)
from jizen.graph import MemoryGraph

PREC_FIELDS = {"desc", "key", "hs", "approved_by", "approved_at", "n", "importer_id"}
NODE_FIELDS = {"id", "label", "group", "title"}
GROUPS = {"importer", "supplier", "desc", "hs6", "hs4", "hs2", "addon"}
AT = datetime(2026, 12, 12, 14, 0, tzinfo=JST)
DAY = AT.date().isoformat()

IMPORTERS = sorted(load_importers())
SUPPLIERS = sorted(load_suppliers())
SEED = load_precedents()


@lru_cache(maxsize=None)
def fake_embed(text: str) -> np.ndarray:
    """Deterministic unit vector seeded by a stable hash of the text (cheap enough for ~5.6k HS6 codes)."""
    seed = int.from_bytes(hashlib.blake2b(text.encode("utf-8"), digest_size=8).digest(), "little")
    v = np.random.default_rng(seed).standard_normal(EMBED_DIM).astype(np.float32)
    v /= np.linalg.norm(v)
    v.flags.writeable = False
    return v


def _expected(p: dict) -> dict:
    """A load_precedents() row in the shape the graph returns."""
    return {"desc": p["description"], "key": norm_desc(p["description"]), "hs": p["hs6"],
            "approved_by": p["approved_by"], "approved_at": p["approved_at"], "n": p["n"],
            "importer_id": p["importer_id"]}


def _seed_for(importer_id: str) -> list[dict]:
    return [_expected(p) for p in SEED if p["importer_id"] == importer_id]


def _fullwidth(s: str) -> str:
    return "".join(chr(ord(c) + 0xFEE0) if "!" <= c <= "~" else c for c in s)


def _by_key(rows: list[dict]) -> dict[str, dict]:
    return {r["key"]: r for r in rows}


@pytest.fixture
def mg() -> MemoryGraph:
    return MemoryGraph()


def test_seed_data_is_not_vacuous():
    assert SEED and load_addons() and IMPORTERS and SUPPLIERS
    assert {p["importer_id"] for p in SEED} <= set(IMPORTERS)
    assert {a["importer_id"] for a in load_addons()} <= set(IMPORTERS)


# ---------- precedent / precedents ----------

@pytest.mark.parametrize("importer_id", IMPORTERS)
def test_precedents_match_seed(mg, importer_id):
    got = mg.precedents(importer_id)
    exp = _seed_for(importer_id)
    assert len(got) == len(exp)
    for r in got:
        assert set(r) == PREC_FIELDS
        assert isinstance(r["n"], int)
    assert _by_key(got) == _by_key(exp)


@pytest.mark.parametrize("p", SEED, ids=lambda p: f"{p['importer_id']}:{p['hs6']}")
def test_precedent_by_norm_desc_key(mg, p):
    got = mg.precedent(p["importer_id"], norm_desc(p["description"]))
    assert got == _expected(p)


def test_precedent_key_variants_normalise_to_same_record(mg):
    p = SEED[0]
    want = mg.precedent(p["importer_id"], norm_desc(p["description"]))
    for variant in (p["description"].upper(), f"  {p['description']}  ", p["description"].replace(" ", "-"),
                    _fullwidth(p["description"])):
        assert mg.precedent(p["importer_id"], norm_desc(variant)) == want


def test_unknown_importer_or_key(mg):
    p = SEED[0]
    assert mg.precedents("no_such_importer") == []
    assert mg.precedent("no_such_importer", norm_desc(p["description"])) is None
    assert mg.precedent(p["importer_id"], norm_desc("never written by anyone 42")) is None
    assert mg.precedent(p["importer_id"], "") is None


def test_precedent_is_scoped_to_importer(mg):
    for p in SEED:
        key = norm_desc(p["description"])
        for other in IMPORTERS:
            if not any(q["importer_id"] == other and norm_desc(q["description"]) == key for q in SEED):
                assert mg.precedent(other, key) is None


def test_returned_precedents_are_copies(mg):
    p = SEED[0]
    key = norm_desc(p["description"])
    one = mg.precedent(p["importer_id"], key)
    one["n"] = 999
    one["hs"] = "000000"
    for r in mg.precedents(p["importer_id"]):
        r["n"] = -1
        r["approved_by"] = "mutated"
    assert mg.precedent(p["importer_id"], key) == _expected(p)
    assert _by_key(mg.precedents(p["importer_id"])) == _by_key(_seed_for(p["importer_id"]))


def test_fresh_graphs_do_not_share_state():
    a, b = MemoryGraph(), MemoryGraph()
    imp = IMPORTERS[0]
    a.learn(imp, "Isolation probe widget", "691200", "田中", "D-1", AT)
    assert a.precedent(imp, norm_desc("Isolation probe widget")) is not None
    assert b.precedent(imp, norm_desc("Isolation probe widget")) is None
    assert len(MemoryGraph().precedents(imp)) == len(_seed_for(imp))


# ---------- others ----------

@pytest.mark.parametrize("p", SEED, ids=lambda p: f"{p['importer_id']}:{p['hs6']}")
def test_others_on_seed_matches_loader(mg, p):
    key = norm_desc(p["description"])
    exp = [_expected(q) for q in SEED if norm_desc(q["description"]) == key and q["importer_id"] != p["importer_id"]]
    got = mg.others(key, p["importer_id"])
    assert sorted(got, key=lambda r: r["importer_id"]) == sorted(exp, key=lambda r: r["importer_id"])
    assert all(r["importer_id"] != p["importer_id"] for r in got)


def test_others_returns_other_importers_for_same_key(mg):
    p = next(q for q in SEED)
    owner, key = p["importer_id"], norm_desc(p["description"])
    a, b = [i for i in IMPORTERS if i != owner][:2]
    mg.learn(a, p["description"].upper(), "691110", "佐藤", "D-a", AT)
    mg.learn(b, p["description"], p["hs6"], "田中", "D-b", AT)

    got = mg.others(key, owner)
    assert {r["importer_id"] for r in got} == {a, b}
    assert all(set(r) == PREC_FIELDS and r["key"] == key for r in got)
    assert {r["importer_id"]: r["hs"] for r in got} == {a: "691110", b: p["hs6"]}

    assert {r["importer_id"] for r in mg.others(key, a)} == {owner, b}
    assert {r["importer_id"] for r in mg.others(key, "nobody")} == {owner, a, b}
    assert mg.others(norm_desc("a key nobody has"), owner) == []


def test_others_returns_copies(mg):
    p = SEED[0]
    other = next(i for i in IMPORTERS if i != p["importer_id"])
    key = norm_desc(p["description"])
    for r in mg.others(key, other):
        r["n"] = 0
        r["hs"] = "000000"
    assert mg.precedent(p["importer_id"], key) == _expected(p)


# ---------- addons / addons_for ----------

@pytest.mark.parametrize("importer_id", IMPORTERS)
def test_addons_for_matches_loader(mg, importer_id):
    exp = [a for a in load_addons() if a["importer_id"] == importer_id]
    got = mg.addons_for(importer_id)
    assert got == exp
    for a in got:
        assert isinstance(a["label_ja"], str) and a["label_ja"]
        assert isinstance(a["amount_jpy"], int)
        assert a["supplier_id"] in load_suppliers()
        assert "ref" in a


@pytest.mark.parametrize("importer_id", IMPORTERS)
@pytest.mark.parametrize("supplier_id", SUPPLIERS)
def test_addons_filters_by_importer_and_supplier(mg, importer_id, supplier_id):
    exp = [a for a in load_addons() if a["importer_id"] == importer_id and a["supplier_id"] == supplier_id]
    assert mg.addons(importer_id, supplier_id) == exp


def test_addons_unknown_or_missing_supplier(mg):
    imp = load_addons()[0]["importer_id"]
    assert mg.addons(imp, None) == []
    assert mg.addons(imp, "no_such_supplier") == []
    assert mg.addons("no_such_importer", load_addons()[0]["supplier_id"]) == []
    assert mg.addons_for("no_such_importer") == []


def test_addons_are_copies(mg):
    a0 = load_addons()[0]
    for a in mg.addons(a0["importer_id"], a0["supplier_id"]) + mg.addons_for(a0["importer_id"]):
        a["amount_jpy"] = 0
        a["label_ja"] = "mutated"
    assert mg.addons_for(a0["importer_id"]) == [a for a in load_addons() if a["importer_id"] == a0["importer_id"]]


# ---------- learn ----------

def test_learn_new_desc_creates_precedent(mg):
    imp, desc = IMPORTERS[0], "Enamel camping mug 400ml"
    before = len(mg.precedents(imp))
    assert mg.precedent(imp, norm_desc(desc)) is None

    assert mg.learn(imp, desc, "732393", "佐藤", "D-new", AT) == 1

    got = mg.precedent(imp, norm_desc(desc))
    assert got == {"desc": desc, "key": norm_desc(desc), "hs": "732393", "approved_by": "佐藤", "approved_at": DAY,
                   "n": 1, "importer_id": imp}
    assert len(mg.precedents(imp)) == before + 1
    assert norm_desc(desc) in _by_key(mg.precedents(imp))
    assert mg.learn(imp, desc, "732393", "田中", "D-new2", AT) == 2
    assert mg.precedent(imp, norm_desc(desc))["n"] == 2


def test_learn_same_desc_increments_and_updates_approver(mg):
    p = SEED[0]
    key = norm_desc(p["description"])
    n = mg.learn(p["importer_id"], _fullwidth(p["description"].upper()), p["hs6"], "鈴木", "D-again", AT)
    assert n == p["n"] + 1

    got = mg.precedent(p["importer_id"], key)
    assert got["n"] == n
    assert (got["approved_by"], got["approved_at"]) == ("鈴木", DAY)
    assert (got["hs"], got["desc"], got["key"], got["importer_id"]) == (p["hs6"], p["description"], key, p["importer_id"])
    assert len(mg.precedents(p["importer_id"])) == len(_seed_for(p["importer_id"]))


def test_learn_different_code_for_same_desc_replaces_it(mg):
    p = next(q for q in SEED if q["n"] > 1)
    key = norm_desc(p["description"])
    new_hs = next(c for c in ("691200", "691110") if c != p["hs6"])
    assert mg.learn(p["importer_id"], p["description"], new_hs, "佐藤", "D-swap", AT) == 1
    got = mg.precedent(p["importer_id"], key)
    assert (got["hs"], got["n"], got["approved_by"], got["approved_at"]) == (new_hs, 1, "佐藤", DAY)
    assert len(mg.precedents(p["importer_id"])) == len(_seed_for(p["importer_id"]))


def test_learn_does_not_touch_other_importers(mg):
    p = SEED[0]
    snapshot = {i: _by_key(mg.precedents(i)) for i in IMPORTERS if i != p["importer_id"]}
    mg.learn(p["importer_id"], p["description"], p["hs6"], "田中", "D-x", AT)
    mg.learn(p["importer_id"], "Brand-new item", "691200", "田中", "D-y", AT)
    assert {i: _by_key(mg.precedents(i)) for i in snapshot} == snapshot


def test_learn_is_thread_safe(mg):
    p = SEED[0]
    key = norm_desc(p["description"])
    threads, per = 8, 50

    def work():
        for _ in range(per):
            mg.learn(p["importer_id"], p["description"], p["hs6"], "田中", "D-t", AT)

    ts = [threading.Thread(target=work) for _ in range(threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert mg.precedent(p["importer_id"], key)["n"] == p["n"] + threads * per


# ---------- record_decl ----------

def test_record_decl_stores_declaration_and_leaves_reads_alone(mg):
    imp = load_addons()[0]["importer_id"]
    sup = load_addons()[0]["supplier_id"]
    before = (mg.precedents(imp), mg.addons_for(imp), mg.subgraph(imp))
    answers = {"flags": {"addon:mould": "add"}, "lines": {"0": "854442"}, "broker": "田中"}

    assert mg.record_decl("D-100", imp, sup, "INV-9", AT, "abc123", answers) is None
    assert mg.record_decl("D-101", imp, None, None, AT, "def456", {}) is None

    assert mg._decls == [
        {"id": "D-100", "importer_id": imp, "supplier_id": sup, "invoice_no": "INV-9", "at": AT.isoformat(),
         "source_hash": "abc123", "answers": answers},
        {"id": "D-101", "importer_id": imp, "supplier_id": None, "invoice_no": None, "at": AT.isoformat(),
         "source_hash": "def456", "answers": {}},
    ]
    assert (mg.precedents(imp), mg.addons_for(imp), mg.subgraph(imp)) == before
    assert MemoryGraph()._decls == []


# ---------- subgraph ----------

def _check_shape(sg: dict) -> tuple[dict[str, dict], list[dict]]:
    assert set(sg) == {"nodes", "edges"}
    ids = [n["id"] for n in sg["nodes"]]
    assert len(ids) == len(set(ids)), "node ids must be unique"
    nodes = {n["id"]: n for n in sg["nodes"]}
    for n in sg["nodes"]:
        assert set(n) == NODE_FIELDS
        assert n["group"] in GROUPS
        assert isinstance(n["label"], str) and isinstance(n["title"], str)
    for e in sg["edges"]:
        assert e["from"] in nodes and e["to"] in nodes, e
    pairs = [(e["from"], e["to"]) for e in sg["edges"]]
    assert len(pairs) == len(set(pairs)), "no duplicate edges"
    return nodes, sg["edges"]


@pytest.mark.parametrize("importer_id", IMPORTERS)
def test_subgraph_shape_and_content(mg, importer_id):
    nodes, edges = _check_shape(mg.subgraph(importer_id))
    edge = {(e["from"], e["to"]): e for e in edges}
    imp = f"imp:{importer_id}"
    groups = lambda g: {i for i, n in nodes.items() if n["group"] == g}  # noqa: E731

    assert groups("importer") == {imp}

    sups = {f"sup:{s.id}" for s in load_suppliers().values() if importer_id in s.buyers}
    assert groups("supplier") == sups
    assert all((imp, s) in edge for s in sups)

    adds = mg.addons_for(importer_id)
    assert len(groups("addon")) == len(adds)
    for i, a in enumerate(adds):
        aid = f"addon:{importer_id}:{i}"
        assert aid in nodes
        assert a["label_ja"] in nodes[aid]["label"] and f"{a['amount_jpy']:,}" in nodes[aid]["label"]
        assert a.get("ref", "") in nodes[aid]["label"]
        assert (imp, aid) in edge and (aid, f"sup:{a['supplier_id']}") in edge
    for e in edges:
        touches_addon = nodes[e["from"]]["group"] == "addon" or nodes[e["to"]]["group"] == "addon"
        assert bool(e.get("dashes")) == touches_addon, e

    precs = mg.precedents(importer_id)
    assert groups("desc") == {f"desc:{p['key']}" for p in precs}
    assert groups("hs6") == {f"hs:{p['hs']}" for p in precs}
    for p in precs:
        did, h6, h4, h2 = f"desc:{p['key']}", f"hs:{p['hs']}", f"hs:{p['hs'][:4]}", f"hs:{p['hs'][:2]}"
        assert nodes[did]["label"] == p["desc"]
        assert (imp, did) in edge
        assert f"n={p['n']}" in edge[(did, h6)]["label"] and p["approved_by"] in edge[(did, h6)]["label"]
        assert [nodes[h]["group"] for h in (h6, h4, h2)] == ["hs6", "hs4", "hs2"]
        assert (h6, h4) in edge and (h4, h2) in edge
        assert [n.code for n in hs_path(p["hs"])] == [p["hs"][:2], p["hs"][:4], p["hs"]]


def test_subgraph_has_dashed_addon_edges_somewhere(mg):
    imp = load_addons()[0]["importer_id"]
    nodes, edges = _check_shape(mg.subgraph(imp))
    dashed = [e for e in edges if e.get("dashes")]
    assert len(dashed) == 2 * len(mg.addons_for(imp)) > 0


def test_subgraph_unknown_importer(mg):
    assert mg.subgraph("no_such_importer") == {"nodes": [], "edges": []}


def test_subgraph_reflects_learning(mg):
    p = SEED[0]
    imp = p["importer_id"]
    mg.learn(imp, p["description"], p["hs6"], "鈴木", "D-1", AT)
    mg.learn(imp, "Walnut serving tray", "441990", "佐藤", "D-2", AT)
    nodes, edges = _check_shape(mg.subgraph(imp))
    edge = {(e["from"], e["to"]): e for e in edges}
    k_old, k_new = norm_desc(p["description"]), norm_desc("Walnut serving tray")
    assert f"n={p['n'] + 1}" in edge[(f"desc:{k_old}", f"hs:{p['hs6']}")]["label"]
    assert "鈴木" in edge[(f"desc:{k_old}", f"hs:{p['hs6']}")]["label"]
    assert nodes[f"desc:{k_new}"]["label"] == "Walnut serving tray"
    assert ("hs:441990", "hs:4419") in edge and ("hs:4419", "hs:44") in edge


# ---------- vector ----------

def test_vector_without_embeddings_is_empty():
    q = fake_embed("glass tumbler")
    assert MemoryGraph().vector(q, 5) == []
    assert load_hs_embeddings("no-such-embed-model") is None
    assert MemoryGraph(embed_model="no-such-embed-model").vector(q, 5) == []


@pytest.mark.parametrize("k", [1, 3, 8])
def test_vector_returns_at_most_k_sorted(k):
    mg = MemoryGraph(fake_embed=fake_embed)
    codes = set(hs6_codes())
    hits = mg.vector(fake_embed("Stoneware mug 350ml"), k)
    assert len(hits) == k
    assert all(isinstance(c, str) and isinstance(s, float) for c, s in hits)
    assert all(c in codes for c, _ in hits)
    assert len({c for c, _ in hits}) == len(hits)
    scores = [s for _, s in hits]
    assert scores == sorted(scores, reverse=True)


def test_vector_default_k_and_k_larger_than_index():
    mg = MemoryGraph(fake_embed=fake_embed)
    q = fake_embed("USB-C cable 1m")
    assert len(mg.vector(q)) == 8
    n = len(hs6_codes())
    assert len(mg.vector(q, n + 10)) == n
    assert mg.vector(q, 0) == []


@pytest.mark.parametrize("code", sorted({p["hs6"] for p in SEED}))
def test_vector_query_equal_to_code_embedding_ranks_it_first(code):
    mg = MemoryGraph(fake_embed=fake_embed)
    hits = mg.vector(fake_embed(hs_text(code)), 3)
    assert hits[0][0] == code
    assert hits[0][1] == pytest.approx(1.0, abs=1e-5)
    assert hits[1][1] < hits[0][1]


def test_vector_is_deterministic_across_instances():
    q = fake_embed("Bamboo cutting board 30cm")
    a = MemoryGraph(fake_embed=fake_embed).vector(q, 5)
    b = MemoryGraph(fake_embed=fake_embed)
    assert b.vector(q, 5) == a
    assert b.vector(q.astype(np.float64), 5) == a


# ---------- known MemoryGraph / Neo4jGraph differences (strict xfail: flips to a failure once fixed) ----------

def test_precedents_ordered_by_n_desc_like_neo4j(mg):
    for imp in IMPORTERS:
        ns = [p["n"] for p in mg.precedents(imp)]
        assert ns == sorted(ns, reverse=True)


def test_others_ordered_by_n_desc_like_neo4j(mg):
    p = SEED[0]
    key = norm_desc(p["description"])
    low, high = [i for i in IMPORTERS if i != p["importer_id"]][:2]
    mg.learn(low, p["description"], p["hs6"], "田中", "D-1", AT)
    for _ in range(3):
        mg.learn(high, p["description"], p["hs6"], "田中", "D-2", AT)
    ns = [r["n"] for r in mg.others(key, p["importer_id"])]
    assert ns == sorted(ns, reverse=True)


def test_record_decl_is_idempotent_per_decl_id_like_neo4j(mg):
    imp = IMPORTERS[0]
    mg.record_decl("D-dup", imp, None, None, AT, "h", {})
    mg.record_decl("D-dup", imp, None, None, AT, "h", {})
    assert [d["id"] for d in mg._decls] == ["D-dup"]
