"""Static data: the HS tree (public WCO nomenclature, HS2022), fictional importers, suppliers, precedents, add-ons."""
from __future__ import annotations

import csv
import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np

from jizen.models import HSNode, Importer, Supplier

DATA = Path(__file__).resolve().parent / "data"
JST = ZoneInfo("Asia/Tokyo")
EMBED_DIM = 1024
QUERY_INSTRUCT = ("Instruct: Given a product description from a commercial invoice, "
                  "retrieve the matching Harmonized System tariff subheading\nQuery: ")


def norm_desc(text: str) -> str:
    """Key for 'the same words': NFKC, lower-case, no spaces or punctuation."""
    t = unicodedata.normalize("NFKC", text or "").lower()
    return re.sub(r"[\s\-_.,/·・'\"()\[\]]+", "", t)


def fmt_hs(code: str) -> str:
    c = re.sub(r"\D", "", code or "")
    if len(c) == 6:
        return f"{c[:4]}.{c[4:]}"
    return c


def hs_digits(code: str | None) -> str | None:
    if not code:
        return None
    c = re.sub(r"\D", "", str(code))
    return c[:6] if len(c) >= 6 else None


@lru_cache(maxsize=1)
def hs_tree() -> dict[str, HSNode]:
    out: dict[str, HSNode] = {}
    with (DATA / "hs.csv").open(encoding="utf-8") as f:
        for r in csv.DictReader(f):
            lvl = int(r["level"])
            if r["section"] == "TOTAL" or r["hscode"].startswith("9999"):  # WCO "not specified" pseudo-rows, not real codes
                continue
            if lvl in (2, 4, 6):
                out[r["hscode"]] = HSNode(code=r["hscode"], desc=r["description"], level=lvl, section=r["section"])
    return out


def hs_path(code6: str) -> list[HSNode]:
    t = hs_tree()
    return [t[c] for c in (code6[:2], code6[:4], code6) if c in t]


def hs_text(code6: str) -> str:
    """Embedding text for a subheading: chapter > heading > subheading."""
    return " > ".join(n.desc for n in hs_path(code6))


def hs6_codes() -> list[str]:
    return [c for c, n in hs_tree().items() if n.level == 6]


@lru_cache(maxsize=1)
def load_importers() -> dict[str, Importer]:
    return {d["id"]: Importer(**d) for d in json.loads((DATA / "importers.json").read_text(encoding="utf-8"))}


@lru_cache(maxsize=1)
def load_suppliers() -> dict[str, Supplier]:
    return {d["id"]: Supplier(**d) for d in json.loads((DATA / "suppliers.json").read_text(encoding="utf-8"))}


def load_precedents() -> list[dict]:
    with (DATA / "precedents.csv").open(encoding="utf-8") as f:
        return [dict(r, n=int(r["n"])) for r in csv.DictReader(f)]


def load_addons() -> list[dict]:
    return json.loads((DATA / "addons.json").read_text(encoding="utf-8"))


def importer_by_code(code: str | None) -> Importer | None:
    if not code:
        return None
    k = re.sub(r"[^A-Z0-9]", "", unicodedata.normalize("NFKC", code).upper())
    for imp in load_importers().values():
        if re.sub(r"[^A-Z0-9]", "", imp.code) == k:
            return imp
    return None


_LEGAL = re.compile(r"(co\.?,?\s*ltd\.?|company|limited|ltd\.?|inc\.?|corp(oration)?\.?|jsc|llc|gmbh|株式会社|有限公司)", re.I)
SUPPLIER_MATCH = 0.93  # high on purpose: a wrong match hides "any payments outside this invoice?" for a new supplier


def _supplier_key(name: str) -> str:
    return norm_desc(_LEGAL.sub(" ", name or ""))


def supplier_by_name(name: str | None) -> Supplier | None:
    """Same company, allowing small misreads (one or two characters). A similar but different name
    (Brightstar vs Brightway) is treated as a new supplier, so the outside-invoice question is asked."""
    if not name:
        return None
    k = _supplier_key(name)
    best, best_r = None, 0.0
    from difflib import SequenceMatcher
    for s in load_suppliers().values():
        r = SequenceMatcher(None, k, _supplier_key(s.name)).ratio()
        if r > best_r:
            best, best_r = s, r
    return best if best_r >= SUPPLIER_MATCH else None


# ---------- embedding cache for HS6 (float32 matrix + code list) ----------

def _slug(model: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", model)


def embed_cache_paths(model: str) -> tuple[Path, Path]:
    base = DATA / "embeddings"
    return base / f"{_slug(model)}-{EMBED_DIM}.codes.json", base / f"{_slug(model)}-{EMBED_DIM}.f32"


def load_hs_embeddings(model: str) -> tuple[list[str], np.ndarray] | None:
    codes_p, vec_p = embed_cache_paths(model)
    if not codes_p.is_file() or not vec_p.is_file():
        return None
    codes = json.loads(codes_p.read_text())
    mat = np.fromfile(vec_p, dtype=np.float32).reshape(len(codes), EMBED_DIM)
    return codes, mat


def save_hs_embeddings(model: str, codes: list[str], mat: np.ndarray) -> None:
    codes_p, vec_p = embed_cache_paths(model)
    codes_p.parent.mkdir(parents=True, exist_ok=True)
    codes_p.write_text(json.dumps(codes))
    mat.astype(np.float32).tofile(vec_p)


def unit(v) -> np.ndarray:
    a = np.asarray(v, dtype=np.float32)
    n = float(np.linalg.norm(a))
    return a / n if n else a
