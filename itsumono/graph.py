"""Graph store: each customer's own words for products, and what they usually order.

(:Customer)-[:WRITES]->(:Alias {norm})-[:MEANS {customer_id, n, taught_by, first_at, last_at, source_order}]->(:SKU)
(:Customer)-[:PLACED]->(:Order)-[:HAS_LINE]->(:Line {qty, raw})-[:OF]->(:SKU)
MemoryGraph (tests, offline demo) and Neo4jGraph implement the same GraphStore contract.
"""
from __future__ import annotations

import json
import statistics
from datetime import datetime, timedelta
from pathlib import Path
from typing import Protocol

from itsumono.data import DATA_DIR, JST, load_aliases, load_catalog, load_customers, load_history
from itsumono.llm import LLM, cosine
from itsumono.models import SKU, Candidate, Customer
from itsumono.normalize import alias_key

DEFAULT_FIRST_AT = datetime(2026, 10, 1, tzinfo=JST)
SEED_TAUGHT_BY = "履歴"
LABELS = ["Customer", "Alias", "SKU", "Order", "Line"]


class GraphStore(Protocol):
    def sku(self, code: str) -> SKU | None: ...
    def customer(self, customer_id: str) -> Customer | None: ...
    def customer_by_code(self, code: str) -> Customer | None: ...
    def customer_alias(self, customer_id: str, key: str) -> list[Candidate]: ...
    def global_alias(self, key: str, exclude_customer: str) -> list[Candidate]: ...
    def vector_candidates(self, embedding: list[float], k: int = 5) -> list[Candidate]: ...
    def usual_basket(self, customer_id: str, weekday: int, now: datetime, since_days: int = 60) -> tuple[list[Candidate], int, float]: ...
    def recent_hashes(self, customer_id: str, now: datetime, hours: int = 2) -> list[str]: ...
    def record_order(self, customer_id: str, order_id: str, at: datetime, channel: str, source_hash: str | None,
                     lines: list[tuple[str, float, str]]) -> None: ...
    def learn(self, customer_id: str, key: str, sku: str, taught_by: str, order_id: str, at: datetime) -> int: ...
    def subgraph(self, customer_id: str) -> dict: ...


# ---------- shared pure helpers ----------

def sku_text(s: SKU) -> str:
    return f"{s.name_ja} {s.name_en}"


def _jst(dt: datetime) -> datetime:
    return dt.astimezone(JST)


def _cand(s: SKU, step: str, score: float, **kw) -> Candidate:
    return Candidate(sku=s.code, name_ja=s.name_ja, name_en=s.name_en, step=step, score=score, **kw)


def embedding_texts(catalog: dict[str, SKU], aliases: list[dict]) -> list[str]:
    seen: dict[str, None] = {}
    for s in catalog.values():
        seen[sku_text(s)] = None
    for a in aliases:
        if a["confirmed"]:
            seen[a["alias"]] = None
    return list(seen)


def embeddings_cache_path(settings) -> Path | None:
    """One cache file per embedding model. None under the fake LLM, so fake vectors never touch a real cache."""
    if settings.llm == "fake":
        return None
    slug = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in settings.embed_model)
    return DATA_DIR / "embeddings" / f"{slug}.json"


def build_embeddings(llm: LLM, catalog: dict[str, SKU], aliases: list[dict], cache_path: Path | None = None,
                     model: str = "", dim: int | None = None) -> dict[str, list[float]]:
    """text -> vector. Known text is read from cache_path (if given); only new text is embedded.

    The cache file is {"model", "dim", "vectors"}; a model or dimension mismatch raises ValueError.
    """
    cache: dict[str, list[float]] = {}
    cached_dim = dim
    if cache_path and Path(cache_path).is_file():
        raw = json.loads(Path(cache_path).read_text(encoding="utf-8"))
        if raw.get("model") != model:
            raise ValueError(f"embedding cache is for model {raw.get('model')!r}, not {model!r}; delete {cache_path}")
        if dim is not None and raw.get("dim") != dim:
            raise ValueError(f"embedding cache dim {raw.get('dim')} != {dim}; delete {cache_path}")
        cache, cached_dim = raw["vectors"], raw.get("dim")
    texts = embedding_texts(catalog, aliases)
    missing = [t for t in texts if t not in cache]
    for i in range(0, len(missing), 64):
        batch = missing[i:i + 64]
        for t, v in zip(batch, llm.embed(batch)):
            if cached_dim is None:
                cached_dim = len(v)
            elif len(v) != cached_dim:
                raise ValueError(f"embedding dim {len(v)} != cached/expected dim {cached_dim}")
            cache[t] = list(v)
    if cache_path and missing:
        Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
        Path(cache_path).write_text(json.dumps({"model": model, "dim": cached_dim, "vectors": cache}, ensure_ascii=False),
                                    encoding="utf-8")
    return {t: cache[t] for t in texts}


def check_index_dims(existing: dict[str, int], new_dim: int) -> None:
    """existing: vector index name -> dimension already in the database."""
    for name, d in existing.items():
        if d != new_dim:
            raise ValueError(f"embedding dim changed {d}→{new_dim} (index {name}); rerun scripts/seed_graph.py --reset")


def normalize_history(history: list[dict]) -> list[dict]:
    return [{"id": h["order_id"], "customer_id": h["customer_id"], "at": _jst(datetime.fromisoformat(h["at"])),
             "channel": h.get("channel", ""), "source_hash": None,
             "lines": [{"sku": ln["sku"], "qty": float(ln["qty"]), "raw": ""} for ln in h["lines"]]} for h in history]


def seed_edges(catalog: dict[str, SKU], customers: dict[str, Customer], aliases: list[dict], orders: list[dict]) -> list[dict]:
    """One MEANS edge per CONFIRMED alias, with n/first_at/last_at taken from the customer's history."""
    out = []
    for a in aliases:
        if not a["confirmed"] or a["customer_id"] not in customers or a["sku_code"] not in catalog:
            continue
        times = sorted(o["at"] for o in orders
                       if o["customer_id"] == a["customer_id"] and any(ln["sku"] == a["sku_code"] for ln in o["lines"]))
        out.append({"customer_id": a["customer_id"], "norm": alias_key(a["alias"]), "text": a["alias"],
                    "sku": a["sku_code"], "n": max(1, len(times)), "taught_by": SEED_TAUGHT_BY,
                    "first_at": times[0] if times else DEFAULT_FIRST_AT,
                    "last_at": times[-1] if times else DEFAULT_FIRST_AT, "source_order": "seed"})
    return out


def _reason(who: list[tuple[str, int]]) -> str:
    return "、".join(f"{name}: {n}" for name, n in sorted(who, key=lambda x: (-x[1], x[0])))


def _edge_label(n: int, taught_by: str, last_at: datetime) -> str:
    return f"n={n} · {taught_by} · {last_at:%m/%d}"


def compute_usual(orders: list[dict], weekday: int, now: datetime, since_days: int,
                  sku_of) -> tuple[list[Candidate], int, float]:
    """orders: one customer's orders ({at, lines}). Items = SKUs in >= 50% of weekday orders in the window."""
    since = now - timedelta(days=since_days)
    sel = sorted((o for o in orders if since <= o["at"] <= now and _jst(o["at"]).weekday() == weekday), key=lambda o: o["at"])
    if not sel:
        return [], 0, 0.0
    qtys: dict[str, list[float]] = {}
    sets = []
    for o in sel:
        per: dict[str, float] = {}
        for ln in o["lines"]:
            per[ln["sku"]] = per.get(ln["sku"], 0.0) + ln["qty"]
        sets.append(set(per))
        for k, q in per.items():
            qtys.setdefault(k, []).append(q)
    items = []
    for code, qs in sorted(qtys.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        s = sku_of(code)
        if s and len(qs) * 2 >= len(sel):
            items.append(_cand(s, "usual", len(qs) / len(sel), reason=f"{len(qs)}/{len(sel)}", n=len(qs),
                               qty=float(statistics.median(qs))))
    jac = [len(a & b) / len(a | b) if (a | b) else 1.0 for a, b in zip(sets, sets[1:])]
    return items, len(sel), (sum(jac) / len(jac) if jac else 0.0)


# ---------- MemoryGraph ----------

class MemoryGraph:
    def __init__(self, catalog, customers, aliases, history, embeddings: dict[str, list[float]]):
        self.catalog, self.customers, self.embeddings = catalog, customers, embeddings
        self.orders = normalize_history(history)
        self.edges: dict[tuple[str, str, str], dict] = {}  # (customer_id, norm, sku) -> edge
        self.alias_text: dict[str, str] = {}
        for e in seed_edges(catalog, customers, aliases, self.orders):
            self.edges[(e["customer_id"], e["norm"], e["sku"])] = e
            self.alias_text.setdefault(e["norm"], e["text"])

    def sku(self, code):
        return self.catalog.get(code)

    def customer(self, customer_id):
        return self.customers.get(customer_id)

    def customer_by_code(self, code):
        return next((c for c in self.customers.values() if c.code == code), None)

    def customer_alias(self, customer_id, key):
        es = sorted((e for (c, k, _), e in self.edges.items() if c == customer_id and k == key), key=lambda e: (-e["n"], e["sku"]))
        return [_cand(self.catalog[e["sku"]], "customer_alias", 1.0, taught_by=e["taught_by"], n=e["n"],
                      reason=f"{e['taught_by']} · n={e['n']}") for e in es]

    def global_alias(self, key, exclude_customer):
        per: dict[str, list[tuple[str, int]]] = {}
        for (c, k, sku), e in self.edges.items():
            if k == key and c != exclude_customer:
                per.setdefault(sku, []).append((self.customers[c].name, e["n"]))
        ranked = sorted(per.items(), key=lambda kv: (-sum(n for _, n in kv[1]), kv[0]))
        return [_cand(self.catalog[sku], "global_alias", 0.5, reason=_reason(who), n=sum(n for _, n in who)) for sku, who in ranked]

    def vector_candidates(self, embedding, k=5):
        best: dict[str, float] = {}
        for code, s in self.catalog.items():
            v = self.embeddings.get(sku_text(s))
            if v:
                best[code] = max(best.get(code, -1.0), cosine(embedding, v))
        for (_, norm, sku), _e in self.edges.items():
            v = self.embeddings.get(self.alias_text.get(norm, ""))
            if v:
                best[sku] = max(best.get(sku, -1.0), cosine(embedding, v))
        top = sorted(best.items(), key=lambda kv: (-kv[1], kv[0]))[:k]
        return [_cand(self.catalog[c], "vector", sc) for c, sc in top]

    def usual_basket(self, customer_id, weekday, now, since_days=60):
        return compute_usual([o for o in self.orders if o["customer_id"] == customer_id], weekday, now, since_days, self.sku)

    def recent_hashes(self, customer_id, now, hours=2):
        since = now - timedelta(hours=hours)
        return [o["source_hash"] for o in self.orders
                if o["customer_id"] == customer_id and o["source_hash"] and since <= o["at"] <= now]

    def record_order(self, customer_id, order_id, at, channel, source_hash, lines):
        self.orders = [o for o in self.orders if o["id"] != order_id]
        self.orders.append({"id": order_id, "customer_id": customer_id, "at": _jst(at), "channel": channel,
                            "source_hash": source_hash,
                            "lines": [{"sku": s, "qty": float(q), "raw": r} for s, q, r in lines]})

    def learn(self, customer_id, key, sku, taught_by, order_id, at):
        e = self.edges.get((customer_id, key, sku))
        if e is None:
            e = self.edges[(customer_id, key, sku)] = {"customer_id": customer_id, "norm": key, "text": key, "sku": sku,
                                                       "n": 0, "first_at": _jst(at)}
            self.alias_text.setdefault(key, key)
        e.update(n=e["n"] + 1, taught_by=taught_by, last_at=_jst(at), source_order=order_id)
        return e["n"]

    def subgraph(self, customer_id):
        c = self.customers[customer_id]
        nodes = [{"id": f"c:{c.id}", "label": c.name, "group": "customer"}]
        seen = {nodes[0]["id"]}
        edges = []
        for (cid, norm, sku), e in sorted(self.edges.items(), key=lambda kv: kv[0]):
            if cid != customer_id:
                continue
            for nid, label, group in ((f"a:{norm}", self.alias_text.get(norm, norm), "alias"),
                                      (f"s:{sku}", self.catalog[sku].name_ja, "sku")):
                if nid not in seen:
                    seen.add(nid)
                    nodes.append({"id": nid, "label": label, "group": group})
            wr = {"from": f"c:{c.id}", "to": f"a:{norm}", "label": ""}
            if wr not in edges:
                edges.append(wr)
            edges.append({"from": f"a:{norm}", "to": f"s:{sku}", "label": _edge_label(e["n"], e["taught_by"], e["last_at"])})
        return {"nodes": nodes, "edges": edges}


def memory_graph(llm: LLM, cache_path: Path | None = None, model: str = "") -> MemoryGraph:
    cat, cust, al, hist = load_catalog(), load_customers(), load_aliases(), load_history()
    return MemoryGraph(cat, cust, al, hist, build_embeddings(llm, cat, al, cache_path, model))


# ---------- Neo4jGraph ----------

SCHEMA = [
    "CREATE CONSTRAINT customer_id IF NOT EXISTS FOR (n:Customer) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT sku_code IF NOT EXISTS FOR (n:SKU) REQUIRE n.code IS UNIQUE",
    "CREATE CONSTRAINT alias_norm IF NOT EXISTS FOR (n:Alias) REQUIRE n.norm IS UNIQUE",
    "CREATE CONSTRAINT order_id IF NOT EXISTS FOR (n:Order) REQUIRE n.id IS UNIQUE",
    "CREATE CONSTRAINT line_id IF NOT EXISTS FOR (n:Line) REQUIRE n.id IS UNIQUE",
]
VECTOR_INDEXES = {"sku_embedding": "SKU", "alias_embedding": "Alias"}


def vector_index_ddl(name: str, label: str, dim: int) -> str:
    return (f"CREATE VECTOR INDEX {name} IF NOT EXISTS FOR (n:{label}) ON n.embedding "
            f"OPTIONS {{indexConfig: {{`vector.dimensions`: {int(dim)}, `vector.similarity_function`: 'cosine'}}}}")


Q_CUSTOMERS = """
UNWIND $rows AS r
MERGE (c:Customer {id: r.id})
SET c.code = r.code, c.name = r.name, c.lang = r.lang, c.channel = r.channel, c.weekdays = r.weekdays"""

Q_SKUS = """
UNWIND $rows AS r
MERGE (s:SKU {code: r.code})
SET s.name_ja = r.name_ja, s.name_en = r.name_en, s.category = r.category, s.order_unit = r.order_unit,
    s.pack_size = r.pack_size, s.allow_fraction = r.allow_fraction, s.price_yen = r.price_yen,
    s.stock = r.stock, s.active = r.active, s.embedding = r.embedding"""

Q_ALIASES = """
UNWIND $rows AS r
MATCH (c:Customer {id: r.customer_id}) MATCH (s:SKU {code: r.sku})
MERGE (a:Alias {norm: r.norm})
  ON CREATE SET a.text = r.text
SET a.embedding = coalesce(r.embedding, a.embedding)
MERGE (c)-[:WRITES]->(a)
MERGE (a)-[m:MEANS {customer_id: r.customer_id}]->(s)
SET m.n = r.n, m.taught_by = r.taught_by, m.first_at = r.first_at, m.last_at = r.last_at, m.source_order = r.source_order"""

Q_ORDER = """
UNWIND $rows AS o
MATCH (c:Customer {id: o.customer_id})
MERGE (r:Order {id: o.id})
SET r.at = o.at, r.channel = o.channel, r.source_hash = o.source_hash
MERGE (c)-[:PLACED]->(r)
WITH r, o
UNWIND range(0, size(o.lines) - 1) AS i
WITH r, o.lines[i] AS l, o.id + '#' + toString(i) AS lid
MATCH (s:SKU {code: l.sku})
MERGE (ln:Line {id: lid})
SET ln.qty = l.qty, ln.raw = l.raw
MERGE (r)-[:HAS_LINE]->(ln)
MERGE (ln)-[:OF]->(s)"""

Q_LEARN = """
MATCH (c:Customer {id: $cid}) MATCH (s:SKU {code: $sku})
MERGE (a:Alias {norm: $key}) ON CREATE SET a.text = $key
MERGE (c)-[:WRITES]->(a)
MERGE (a)-[m:MEANS {customer_id: $cid}]->(s)
ON CREATE SET m.n = 0, m.first_at = $at
SET m.n = m.n + 1, m.taught_by = $taught_by, m.last_at = $at, m.source_order = $order_id
RETURN m.n AS n"""

Q_CUSTOMER_ALIAS = """
MATCH (:Customer {id: $cid})-[:WRITES]->(:Alias {norm: $key})-[m:MEANS {customer_id: $cid}]->(s:SKU)
RETURN s.code AS code, m.n AS n, m.taught_by AS taught_by ORDER BY n DESC, code"""

Q_GLOBAL_ALIAS = """
MATCH (c:Customer)-[:WRITES]->(:Alias {norm: $key})-[m:MEANS]->(s:SKU)
WHERE m.customer_id = c.id AND c.id <> $ex
RETURN s.code AS code, collect({name: c.name, n: m.n}) AS who, sum(m.n) AS total
ORDER BY total DESC, code"""

Q_VEC_SKU = """
CALL db.index.vector.queryNodes('sku_embedding', $k, $emb) YIELD node, score
RETURN node.code AS code, score"""

Q_VEC_ALIAS = """
CALL db.index.vector.queryNodes('alias_embedding', $k, $emb) YIELD node, score
MATCH (node)-[:MEANS]->(s:SKU)
RETURN s.code AS code, max(score) AS score"""

Q_ORDERS = """
MATCH (:Customer {id: $cid})-[:PLACED]->(o:Order)
OPTIONAL MATCH (o)-[:HAS_LINE]->(ln:Line)-[:OF]->(s:SKU)
RETURN o.id AS id, o.at AS at, o.source_hash AS source_hash, collect({sku: s.code, qty: ln.qty}) AS lines"""

Q_SUBGRAPH = """
MATCH (:Customer {id: $cid})-[:WRITES]->(a:Alias)-[m:MEANS {customer_id: $cid}]->(s:SKU)
RETURN a.norm AS norm, a.text AS text, s.code AS code, m.n AS n, m.taught_by AS taught_by, m.last_at AS last_at
ORDER BY norm, code"""


def _plain(rec) -> dict:
    return dict(rec)


class Neo4jGraph:
    def __init__(self, settings):
        from neo4j import GraphDatabase
        self.db = settings.neo4j_database
        self.driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password))
        self._catalog: dict[str, SKU] | None = None

    def close(self):
        self.driver.close()

    def _q(self, query: str, **params) -> list[dict]:
        res = self.driver.execute_query(query, parameters_=params, database_=self.db)
        return [_plain(r) for r in res.records]

    # -- seeding --
    def seed(self, catalog, customers, aliases, history, embeddings, reset=False):
        if reset:
            self._q("MATCH (n) WHERE n:Customer OR n:Alias OR n:SKU OR n:Order OR n:Line DETACH DELETE n")
            for name in VECTOR_INDEXES:
                self._q(f"DROP INDEX {name} IF EXISTS")
        self._catalog = None
        for q in SCHEMA:
            self._q(q)
        orders = normalize_history(history)
        edges = seed_edges(catalog, customers, aliases, orders)
        dims = {len(v) for v in embeddings.values()}
        if len(dims) > 1:
            raise ValueError(f"mixed embedding dimensions {sorted(dims)}")
        if dims:
            if not reset:
                check_index_dims(self._index_dims(), next(iter(dims)))
            for name, label in VECTOR_INDEXES.items():
                self._q(vector_index_ddl(name, label, next(iter(dims))))
        self._q(Q_CUSTOMERS, rows=[c.model_dump() for c in customers.values()])
        self._q(Q_SKUS, rows=[{**s.model_dump(), "embedding": embeddings.get(sku_text(s))} for s in catalog.values()])
        self._q(Q_ALIASES, rows=[{**e, "embedding": embeddings.get(e["text"]), "first_at": e["first_at"].isoformat(),
                                  "last_at": e["last_at"].isoformat()} for e in edges])
        rows = [{**o, "at": o["at"].isoformat()} for o in orders]
        for i in range(0, len(rows), 200):
            self._q(Q_ORDER, rows=rows[i:i + 200])

    def _index_dims(self) -> dict[str, int]:
        rows = self._q("SHOW VECTOR INDEXES YIELD name, options WHERE name IN ['sku_embedding','alias_embedding'] "
                       "RETURN name, options.indexConfig['vector.dimensions'] AS dim")
        return {r["name"]: int(r["dim"]) for r in rows if r["dim"] is not None}

    def counts(self) -> dict[str, int]:
        nodes = self._q("MATCH (n) WHERE n:Customer OR n:Alias OR n:SKU OR n:Order OR n:Line "
                        "RETURN labels(n)[0] AS label, count(*) AS c ORDER BY label")
        rels = self._q("MATCH (a)-[r]->(b) WHERE (a:Customer OR a:Alias OR a:SKU OR a:Order OR a:Line) "
                       "RETURN type(r) AS label, count(*) AS c ORDER BY label")
        return {**{f"({r['label']})": r["c"] for r in nodes}, **{f"[:{r['label']}]": r["c"] for r in rels}}

    # -- reads --
    def _cat(self) -> dict[str, SKU]:
        if self._catalog is None:
            rows = self._q("MATCH (s:SKU) RETURN s {.code, .name_ja, .name_en, .category, .order_unit, .pack_size, "
                           ".allow_fraction, .price_yen, .stock, .active} AS s")
            self._catalog = {r["s"]["code"]: SKU(**r["s"]) for r in rows}
        return self._catalog

    def sku(self, code):
        return self._cat().get(code)

    def customer(self, customer_id):
        rows = self._q("MATCH (c:Customer {id: $id}) RETURN c {.id, .code, .name, .lang, .channel, .weekdays} AS c", id=customer_id)
        return Customer(**rows[0]["c"]) if rows else None

    def customer_by_code(self, code):
        rows = self._q("MATCH (c:Customer {code: $code}) RETURN c {.id, .code, .name, .lang, .channel, .weekdays} AS c", code=code)
        return Customer(**rows[0]["c"]) if rows else None

    def customer_alias(self, customer_id, key):
        return [_cand(self._cat()[r["code"]], "customer_alias", 1.0, taught_by=r["taught_by"], n=r["n"],
                      reason=f"{r['taught_by']} · n={r['n']}")
                for r in self._q(Q_CUSTOMER_ALIAS, cid=customer_id, key=key)]

    def global_alias(self, key, exclude_customer):
        out = []
        for r in self._q(Q_GLOBAL_ALIAS, key=key, ex=exclude_customer):
            who = [(w["name"], w["n"]) for w in r["who"]]
            out.append(_cand(self._cat()[r["code"]], "global_alias", 0.5, reason=_reason(who), n=r["total"]))
        return out

    def vector_candidates(self, embedding, k=5):
        best: dict[str, float] = {}
        for q, kk in ((Q_VEC_SKU, k), (Q_VEC_ALIAS, k * 3)):
            for r in self._q(q, k=kk, emb=embedding):
                cos = 2.0 * r["score"] - 1.0  # Neo4j cosine scores are (1 + cos) / 2
                best[r["code"]] = max(best.get(r["code"], -1.0), cos)
        top = sorted(best.items(), key=lambda kv: (-kv[1], kv[0]))[:k]
        return [_cand(self._cat()[c], "vector", sc) for c, sc in top]

    def _orders(self, customer_id) -> list[dict]:
        return [{"id": r["id"], "at": _jst(datetime.fromisoformat(r["at"])), "source_hash": r["source_hash"],
                 "lines": [{"sku": ln["sku"], "qty": float(ln["qty"])} for ln in r["lines"] if ln["sku"]]}
                for r in self._q(Q_ORDERS, cid=customer_id)]

    def usual_basket(self, customer_id, weekday, now, since_days=60):
        return compute_usual(self._orders(customer_id), weekday, now, since_days, self.sku)

    def recent_hashes(self, customer_id, now, hours=2):
        since = now - timedelta(hours=hours)
        return [o["source_hash"] for o in self._orders(customer_id) if o["source_hash"] and since <= o["at"] <= now]

    # -- writes --
    def record_order(self, customer_id, order_id, at, channel, source_hash, lines):
        self._q(Q_ORDER, rows=[{"id": order_id, "customer_id": customer_id, "at": _jst(at).isoformat(), "channel": channel,
                                "source_hash": source_hash,
                                "lines": [{"sku": s, "qty": float(q), "raw": r} for s, q, r in lines]}])

    def learn(self, customer_id, key, sku, taught_by, order_id, at):
        rows = self._q(Q_LEARN, cid=customer_id, key=key, sku=sku, taught_by=taught_by, order_id=order_id,
                       at=_jst(at).isoformat())
        return int(rows[0]["n"])

    def subgraph(self, customer_id):
        c = self.customer(customer_id)
        nodes = [{"id": f"c:{c.id}", "label": c.name, "group": "customer"}]
        seen = {nodes[0]["id"]}
        edges = []
        for r in self._q(Q_SUBGRAPH, cid=customer_id):
            for nid, label, group in ((f"a:{r['norm']}", r["text"] or r["norm"], "alias"),
                                      (f"s:{r['code']}", self._cat()[r["code"]].name_ja, "sku")):
                if nid not in seen:
                    seen.add(nid)
                    nodes.append({"id": nid, "label": label, "group": group})
            wr = {"from": f"c:{c.id}", "to": f"a:{r['norm']}", "label": ""}
            if wr not in edges:
                edges.append(wr)
            edges.append({"from": f"a:{r['norm']}", "to": f"s:{r['code']}",
                          "label": _edge_label(r["n"], r["taught_by"], datetime.fromisoformat(r["last_at"]))})
        return {"nodes": nodes, "edges": edges}


# ---------- seeding entry point and factory ----------

def seed(graph, catalog, customers, aliases, history, embeddings, reset=False) -> None:
    """Load the data set into a store. MemoryGraph is built already seeded, so only Neo4j needs work."""
    if isinstance(graph, Neo4jGraph):
        graph.seed(catalog, customers, aliases, history, embeddings, reset=reset)


def load_graph(settings, llm: LLM) -> GraphStore:
    if settings.graph == "neo4j":
        return Neo4jGraph(settings)  # seeded beforehand by scripts/seed_graph.py
    cache = embeddings_cache_path(settings) if settings.llm != "fake" else None
    return memory_graph(llm, cache, settings.embed_model)
