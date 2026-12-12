"""Jizen graph: the HS tree, each importer's approved classifications (with who approved), and money paid outside invoices.

(:HS {code, desc, level, section})-[:IN]->(:HS)             chapter > heading > subheading; subheadings also :HS6 with an embedding
(:Importer)-[:BUYS_FROM]->(:Supplier)
(:Importer)-[:PAID_OUTSIDE_INVOICE {kind, amount_jpy, paid_at, ref, ...}]->(:Supplier)
(:Importer)-[:WRITES]->(:Desc {key, text})-[:CLASSIFIED_AS {importer_id, n, approved_by, first_at, last_at, decl_id}]->(:HS6)
(:Importer)<-[:FOR]-(:Declaration {id, at, invoice_no, source_hash, answers})
MemoryGraph (tests, offline) and Neo4jGraph share this contract.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime

import numpy as np

from jizen.data import (EMBED_DIM, fmt_hs, hs6_codes, hs_path, hs_text, hs_tree, load_addons, load_hs_embeddings,
                        load_importers, load_precedents, load_suppliers, norm_desc)

VECTOR_INDEX = "jizen_hs6"
LABELS = ["HS", "Importer", "Supplier", "Desc", "Declaration"]


def _mmdd(d: str | None) -> str:
    return (d or "")[5:10].replace("-", "/")


class _Base:
    """Shared: vis-network subgraph from precedents, suppliers and add-ons."""

    def subgraph(self, importer_id: str) -> dict:
        imp = load_importers().get(importer_id)
        if imp is None:
            return {"nodes": [], "edges": []}
        nodes: dict[str, dict] = {}
        edges: list[dict] = []

        def node(i, label, group, title=""):
            nodes.setdefault(i, {"id": i, "label": label, "group": group, "title": title})

        node(f"imp:{imp.id}", f"{imp.name_ja}\n{imp.code}", "importer", imp.name_en)
        sups = load_suppliers()
        for s in sups.values():
            if importer_id in s.buyers:
                node(f"sup:{s.id}", s.name, "supplier", f"{s.city}, {s.country}")
                edges.append({"from": f"imp:{imp.id}", "to": f"sup:{s.id}", "label": "仕入先 / buys from"})
        for i, a in enumerate(self.addons_for(importer_id)):
            aid = f"addon:{importer_id}:{i}"
            node(aid, f"{a['label_ja']} ¥{a['amount_jpy']:,}\n{a.get('ref', '')}", "addon", a.get("note_en", ""))
            edges.append({"from": f"imp:{imp.id}", "to": aid, "label": "インボイス外 / outside invoice", "dashes": True, "color": "#d33"})
            edges.append({"from": aid, "to": f"sup:{a['supplier_id']}", "dashes": True, "color": "#d33"})
        for p in self.precedents(importer_id):
            did = f"desc:{p['key']}"
            node(did, p["desc"], "desc")
            edges.append({"from": f"imp:{imp.id}", "to": did})
            path = hs_path(p["hs"])
            for n in path:
                grp = {2: "hs2", 4: "hs4", 6: "hs6"}[n.level]
                label = {2: f"Ch.{n.code}", 4: n.code, 6: fmt_hs(n.code)}[n.level]
                node(f"hs:{n.code}", label, grp, n.desc)
            edges.append({"from": did, "to": f"hs:{p['hs']}",
                          "label": f"n={p['n']} · {p['approved_by']} · {_mmdd(p.get('approved_at'))}"})
            for child, parent in zip(path[::-1], path[::-1][1:]):
                e = {"from": f"hs:{child.code}", "to": f"hs:{parent.code}"}
                if e not in edges:
                    edges.append(e)
        return {"nodes": list(nodes.values()), "edges": edges}


class MemoryGraph(_Base):
    def __init__(self, embed_model: str = "", fake_embed=None):
        self._lock = threading.Lock()
        self._prec: dict[tuple[str, str], dict] = {}
        for p in load_precedents():
            self._prec[(p["importer_id"], norm_desc(p["description"]))] = {
                "desc": p["description"], "key": norm_desc(p["description"]), "hs": p["hs6"],
                "approved_by": p["approved_by"], "approved_at": p["approved_at"], "n": p["n"], "importer_id": p["importer_id"]}
        self._addons = load_addons()
        self._decls: list[dict] = []
        self._codes: list[str] | None = None
        self._mat: np.ndarray | None = None
        self._embed_model = embed_model
        self._fake_embed = fake_embed

    def _ensure_vectors(self):
        if self._mat is not None:
            return
        cached = load_hs_embeddings(self._embed_model) if self._embed_model and self._fake_embed is None else None
        if cached:
            self._codes, self._mat = cached
        else:
            self._codes = hs6_codes()
            self._mat = np.stack([self._fake_embed(hs_text(c)) for c in self._codes]) if self._fake_embed else np.zeros((0, EMBED_DIM), np.float32)

    def precedents(self, importer_id: str) -> list[dict]:  # same order as Neo4j: most used first
        return sorted((dict(v) for (i, _), v in self._prec.items() if i == importer_id), key=lambda p: -p["n"])

    def precedent(self, importer_id: str, key: str) -> dict | None:
        v = self._prec.get((importer_id, key))
        return dict(v) if v else None

    def others(self, key: str, exclude: str) -> list[dict]:
        return sorted((dict(v) for (i, k), v in self._prec.items() if k == key and i != exclude), key=lambda p: -p["n"])

    def vector(self, qvec: np.ndarray, k: int = 8) -> list[tuple[str, float]]:
        self._ensure_vectors()
        if self._mat is None or not len(self._mat):
            return []
        sims = self._mat @ qvec.astype(np.float32)
        top = np.argsort(-sims)[:k]
        return [(self._codes[i], float(sims[i])) for i in top]

    def addons(self, importer_id: str, supplier_id: str | None) -> list[dict]:
        return [dict(a) for a in self._addons if a["importer_id"] == importer_id and a["supplier_id"] == supplier_id]

    def addons_for(self, importer_id: str) -> list[dict]:
        return [dict(a) for a in self._addons if a["importer_id"] == importer_id]

    def learn(self, importer_id: str, desc: str, hs6: str, approved_by: str, decl_id: str, at: datetime) -> int:
        key = norm_desc(desc)
        with self._lock:
            cur = self._prec.get((importer_id, key))
            if cur and cur["hs"] == hs6:
                cur["n"] += 1
                cur["approved_by"], cur["approved_at"] = approved_by, at.date().isoformat()
                return cur["n"]
            self._prec[(importer_id, key)] = {"desc": desc, "key": key, "hs": hs6, "approved_by": approved_by,
                                              "approved_at": at.date().isoformat(), "n": 1, "importer_id": importer_id}
            return 1

    def record_decl(self, decl_id: str, importer_id: str, supplier_id: str | None, invoice_no: str | None,
                    at: datetime, source_hash: str, answers: dict) -> None:
        with self._lock:
            self._decls = [d for d in self._decls if d["id"] != decl_id]  # MERGE semantics, like Neo4j
            self._decls.append({"id": decl_id, "importer_id": importer_id, "supplier_id": supplier_id,
                                "invoice_no": invoice_no, "at": at.isoformat(), "source_hash": source_hash, "answers": answers})


class Neo4jGraph(_Base):
    def __init__(self, settings):
        from neo4j import GraphDatabase
        # Aura drops idle connections: check liveness after 20 s idle and recycle connections every 4 min.
        self._driver = GraphDatabase.driver(settings.neo4j_uri, auth=(settings.neo4j_user, settings.neo4j_password),
                                            notifications_min_severity="OFF", liveness_check_timeout=20,
                                            max_connection_lifetime=240, keep_alive=True)
        self._db = settings.neo4j_database
        self._embed_model = settings.embed_model
        self._mem_vec: MemoryGraph | None = None

    def close(self):
        self._driver.close()

    def _run(self, q: str, **params) -> list[dict]:
        from neo4j.exceptions import ServiceUnavailable, SessionExpired
        for attempt in range(3):  # a dropped idle connection must never reach the judge as an error
            try:
                with self._driver.session(database=self._db) as s:
                    return s.run(q, **params).data()
            except (ServiceUnavailable, SessionExpired, TimeoutError, ConnectionError, OSError):
                if attempt == 2:
                    raise
                time.sleep(0.3 * (attempt + 1))
        return []

    # ---------- seed ----------
    def seed(self, reset: bool = False, log=print) -> None:
        if reset:
            for lab in LABELS:
                while self._run(f"MATCH (n:{lab}) WITH n LIMIT 5000 DETACH DELETE n RETURN count(*) AS c")[0]["c"]:
                    pass
            try:
                self._run(f"DROP INDEX {VECTOR_INDEX} IF EXISTS")
            except Exception:
                pass
            log("reset done")
        for q in ["CREATE CONSTRAINT jizen_hs IF NOT EXISTS FOR (n:HS) REQUIRE n.code IS UNIQUE",
                  "CREATE CONSTRAINT jizen_imp IF NOT EXISTS FOR (n:Importer) REQUIRE n.id IS UNIQUE",
                  "CREATE CONSTRAINT jizen_sup IF NOT EXISTS FOR (n:Supplier) REQUIRE n.id IS UNIQUE",
                  "CREATE CONSTRAINT jizen_desc IF NOT EXISTS FOR (n:Desc) REQUIRE n.key IS UNIQUE",
                  "CREATE CONSTRAINT jizen_decl IF NOT EXISTS FOR (n:Declaration) REQUIRE n.id IS UNIQUE"]:
            self._run(q)
        rows = [{"code": n.code, "desc": n.desc, "level": n.level, "section": n.section,
                 "parent": (n.code[:2] if n.level == 4 else n.code[:4] if n.level == 6 else None)} for n in hs_tree().values()]
        for i in range(0, len(rows), 2000):
            self._run("UNWIND $rows AS r MERGE (h:HS {code: r.code}) SET h.desc = r.desc, h.level = r.level, h.section = r.section",
                      rows=rows[i:i + 2000])
        self._run("MATCH (h:HS {level: 6}) SET h:HS6")
        for i in range(0, len(rows), 2000):
            self._run("UNWIND $rows AS r WITH r WHERE r.parent IS NOT NULL MATCH (c:HS {code: r.code}), (p:HS {code: r.parent}) "
                      "MERGE (c)-[:IN]->(p)", rows=rows[i:i + 2000])
        log(f"HS tree: {len(rows)} nodes")
        emb = load_hs_embeddings(self._embed_model)
        if emb:
            codes, mat = emb
            have = self._run("MATCH (h:HS6) WHERE h.embedding IS NOT NULL RETURN count(h) AS c")[0]["c"]
            if have < len(codes):
                for i in range(0, len(codes), 250):
                    batch = [{"code": c, "v": mat[j].tolist()} for j, c in enumerate(codes[i:i + 250], start=i)]
                    self._run("UNWIND $rows AS r MATCH (h:HS6 {code: r.code}) "
                              "CALL db.create.setNodeVectorProperty(h, 'embedding', r.v)", rows=batch)
            self._run(f"CREATE VECTOR INDEX {VECTOR_INDEX} IF NOT EXISTS FOR (h:HS6) ON (h.embedding) "
                      f"OPTIONS {{indexConfig: {{`vector.dimensions`: {EMBED_DIM}, `vector.similarity_function`: 'cosine'}}}}")
            self._run("CALL db.awaitIndexes(300)")
            log(f"embeddings: {len(codes)} HS6 + vector index")
        else:
            log("no embedding cache: run scripts/embed_hs.py first (vector step will be empty)")
        self._seed_business(log)

    def _seed_business(self, log=print) -> None:
        self._run("UNWIND $rows AS r MERGE (i:Importer {id: r.id}) SET i += r",
                  rows=[i.model_dump() for i in load_importers().values()])
        sups = [s.model_dump() for s in load_suppliers().values()]
        self._run("UNWIND $rows AS r MERGE (s:Supplier {id: r.id}) SET s.name = r.name, s.country = r.country, s.city = r.city "
                  "WITH s, r UNWIND r.buyers AS b MATCH (i:Importer {id: b}) MERGE (i)-[:BUYS_FROM]->(s)", rows=sups)
        self._run("UNWIND $rows AS r MATCH (i:Importer {id: r.importer_id}), (s:Supplier {id: r.supplier_id}) "
                  "MERGE (i)-[e:PAID_OUTSIDE_INVOICE {kind: r.kind, ref: r.ref}]->(s) SET e += r", rows=load_addons())
        prec = [dict(p, key=norm_desc(p["description"])) for p in load_precedents()]
        self._run("UNWIND $rows AS r MATCH (i:Importer {id: r.importer_id}), (h:HS6 {code: r.hs6}) "
                  "MERGE (d:Desc {key: r.key}) ON CREATE SET d.text = r.description "
                  "MERGE (i)-[:WRITES]->(d) "
                  "MERGE (d)-[e:CLASSIFIED_AS {importer_id: r.importer_id}]->(h) "
                  "SET e.n = r.n, e.approved_by = r.approved_by, e.first_at = r.approved_at, e.last_at = r.approved_at, "
                  "e.decl_id = 'seed', e.seed = true, d.text = r.description", rows=prec)
        log(f"importers, suppliers, {len(load_addons())} add-ons, {len(prec)} precedents")

    def demo_reset(self, log=print) -> None:
        """Forget everything learned since the seed (rehearsals), keep the HS tree and embeddings."""
        self._run("MATCH ()-[e:CLASSIFIED_AS]->() WHERE e.seed IS NULL DELETE e")
        self._run("MATCH (d:Declaration) WHERE d.seeded IS NULL OR d.seeded = false DETACH DELETE d")
        self._run("MATCH (d:Desc) WHERE NOT (d)-[:CLASSIFIED_AS]->() DETACH DELETE d")
        self._seed_business(log)
        log("demo reset: learned edges and declarations removed, seed precedents restored")

    # ---------- reads ----------
    _PREC = ("MATCH (i:Importer {id: $imp})-[:WRITES]->(d:Desc)-[e:CLASSIFIED_AS {importer_id: $imp}]->(h:HS6) {where} "
             "RETURN d.text AS desc, d.key AS key, h.code AS hs, e.approved_by AS approved_by, e.last_at AS approved_at, "
             "e.n AS n, $imp AS importer_id ORDER BY e.n DESC")

    def precedents(self, importer_id: str) -> list[dict]:
        return self._run(self._PREC.replace("{where}", ""), imp=importer_id)

    def precedent(self, importer_id: str, key: str) -> dict | None:
        r = self._run(self._PREC.replace("{where}", "WHERE d.key = $key"), imp=importer_id, key=key)
        return r[0] if r else None

    def others(self, key: str, exclude: str) -> list[dict]:
        return self._run("MATCH (d:Desc {key: $key})-[e:CLASSIFIED_AS]->(h:HS6) WHERE e.importer_id <> $ex "
                         "RETURN d.text AS desc, d.key AS key, h.code AS hs, e.approved_by AS approved_by, "
                         "e.last_at AS approved_at, e.n AS n, e.importer_id AS importer_id ORDER BY e.n DESC",
                         key=key, ex=exclude)

    def vector(self, qvec: np.ndarray, k: int = 8) -> list[tuple[str, float]]:
        try:
            r = self._run(f"CALL db.index.vector.queryNodes('{VECTOR_INDEX}', $k, $v) YIELD node, score "
                          "RETURN node.code AS code, score", k=k, v=qvec.astype(float).tolist())
            if r:
                return [(x["code"], float(x["score"])) for x in r]
        except Exception:
            pass
        if self._mem_vec is None:  # fall back to the local matrix
            self._mem_vec = MemoryGraph(self._embed_model)
        return self._mem_vec.vector(qvec, k)

    def addons(self, importer_id: str, supplier_id: str | None) -> list[dict]:
        if not supplier_id:
            return []
        return [r["e"] for r in self._run("MATCH (:Importer {id: $i})-[e:PAID_OUTSIDE_INVOICE]->(:Supplier {id: $s}) "
                                          "RETURN properties(e) AS e ORDER BY e.paid_at", i=importer_id, s=supplier_id)]

    def addons_for(self, importer_id: str) -> list[dict]:
        return [r["e"] for r in self._run("MATCH (:Importer {id: $i})-[e:PAID_OUTSIDE_INVOICE]->(:Supplier) "
                                          "RETURN properties(e) AS e ORDER BY e.paid_at", i=importer_id)]

    # ---------- writes ----------
    def learn(self, importer_id: str, desc: str, hs6: str, approved_by: str, decl_id: str, at: datetime) -> int:
        node = hs_tree().get(hs6)
        if node is None or node.level != 6:  # never drop an existing approval for a code that doesn't exist
            return 0
        key = norm_desc(desc)
        day = at.date().isoformat()
        with self._driver.session(database=self._db) as s:
            def tx(t):
                t.run("MATCH (i:Importer {id: $imp}) MERGE (d:Desc {key: $key}) ON CREATE SET d.text = $desc "
                      "MERGE (i)-[:WRITES]->(d) WITH d "
                      "OPTIONAL MATCH (d)-[old:CLASSIFIED_AS {importer_id: $imp}]->(h0:HS6) WHERE h0.code <> $hs DELETE old",
                      imp=importer_id, key=key, desc=desc, hs=hs6)
                rec = t.run("MATCH (d:Desc {key: $key}), (h:HS6 {code: $hs}) "
                            "MERGE (d)-[e:CLASSIFIED_AS {importer_id: $imp}]->(h) "
                            "ON CREATE SET e.n = 0, e.first_at = $day "
                            "SET e.n = e.n + 1, e.approved_by = $by, e.last_at = $day, e.decl_id = $decl RETURN e.n AS n",
                            key=key, hs=hs6, imp=importer_id, by=approved_by, day=day, decl=decl_id).single()
                return rec["n"] if rec else 0
            return s.execute_write(tx)

    def record_decl(self, decl_id: str, importer_id: str, supplier_id: str | None, invoice_no: str | None,
                    at: datetime, source_hash: str, answers: dict) -> None:
        self._run("MATCH (i:Importer {id: $imp}) MERGE (d:Declaration {id: $id}) "
                  "SET d.at = $at, d.invoice_no = $inv, d.source_hash = $h, d.answers = $ans MERGE (d)-[:FOR]->(i) "
                  "WITH d OPTIONAL MATCH (s:Supplier {id: $sup}) FOREACH (_ IN CASE WHEN s IS NULL THEN [] ELSE [1] END | "
                  "MERGE (d)-[:FROM]->(s))",
                  imp=importer_id, id=decl_id, at=at.isoformat(), inv=invoice_no, h=source_hash,
                  ans=json.dumps(answers, ensure_ascii=False), sup=supplier_id)


def make_graph(settings, fake_embed=None):
    if settings.graph == "neo4j":
        return Neo4jGraph(settings)
    return MemoryGraph(settings.embed_model if settings.llm == "nebius" else "", fake_embed=fake_embed)
