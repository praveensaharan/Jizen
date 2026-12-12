"""Loaders for the synthetic Itsumono data set (data/ at the repo root)."""
from __future__ import annotations

import csv
import json
from pathlib import Path
from zoneinfo import ZoneInfo

from itsumono.models import SKU, Customer

JST = ZoneInfo("Asia/Tokyo")
DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def _b(v: str) -> bool:
    return v.strip().lower() == "true"


def load_catalog() -> dict[str, SKU]:
    with open(DATA_DIR / "catalog.csv", encoding="utf-8", newline="") as f:
        return {
            r["code"]: SKU(
                code=r["code"], name_ja=r["name_ja"], name_en=r["name_en"], category=r["category"],
                order_unit=r["order_unit"], pack_size=int(r["pack_size"]), allow_fraction=_b(r["allow_fraction"]),
                price_yen=int(r["price_yen"]), stock=float(r["stock"]), active=_b(r["active"]),
            )
            for r in csv.DictReader(f)
        }


def load_customers() -> dict[str, Customer]:
    raw = json.loads((DATA_DIR / "customers.json").read_text(encoding="utf-8"))
    return {c["id"]: Customer(**c) for c in raw}


def load_aliases() -> list[dict]:
    with open(DATA_DIR / "aliases.csv", encoding="utf-8", newline="") as f:
        return [
            {"customer_id": r["customer_id"], "alias": r["alias"], "sku_code": r["sku_code"],
             "confirmed": _b(r["confirmed"]), "taught_by": r["taught_by"]}
            for r in csv.DictReader(f)
        ]


def load_history() -> list[dict]:
    with open(DATA_DIR / "history.jsonl", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load_text_orders() -> list[dict]:
    return json.loads((DATA_DIR / "text_orders.json").read_text(encoding="utf-8"))
