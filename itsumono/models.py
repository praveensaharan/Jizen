from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class SKU(BaseModel):
    code: str
    name_ja: str
    name_en: str
    category: str
    order_unit: str
    pack_size: int
    allow_fraction: bool
    price_yen: int
    stock: float
    active: bool


class Customer(BaseModel):
    id: str
    code: str
    name: str
    lang: str
    channel: str
    weekdays: list[int]


class ReadLine(BaseModel):
    raw: str
    qty: float | None
    unit: str | None
    code: str | None
    note: str = ""
    row_hint: float | None = None


class Reading(BaseModel):
    model: str
    customer_code: str | None
    lines: list[ReadLine]
    ms: int


class AlignedLine(BaseModel):
    raw: str
    raw_b: str | None
    qty: float | None
    qty_b: float | None
    unit: str | None
    unit_b: str | None
    code: str | None
    row_hint: float | None
    qty_agree: bool
    word_agree: bool


class Candidate(BaseModel):
    sku: str
    name_ja: str
    name_en: str
    step: Literal["code", "customer_alias", "global_alias", "vector", "usual"]
    score: float
    reason: str = ""
    taught_by: str | None = None
    n: int = 0
    qty: float | None = None


class CheckResult(BaseModel):
    ok: bool
    issues: list[str]
    qty_in_order_unit: float | None
    next_day: bool = False


class LineResult(BaseModel):
    idx: int
    aligned: AlignedLine
    candidates: list[Candidate]
    status: Literal["green", "amber", "red"]
    question: str | None
    checks: CheckResult | None
    basket: list[Candidate] | None = None


class OrderResult(BaseModel):
    order_id: str
    customer_id: str
    channel: Literal["fax", "whatsapp", "email"]
    received_at: datetime
    lines: list[LineResult]
    source_hash: str
    duplicate: bool
    next_day: bool
    timings_ms: dict[str, int]
    readers_ok: int


class Decision(BaseModel):
    idx: int
    sku: str
    qty: float


class ConfirmResult(BaseModel):
    order_id: str
    learned: list[dict]
    csv: str
    confirmation_ja: str
    confirmation_en: str
    already_confirmed: bool
