"""Jizen data shapes. The API returns these as JSON (model_dump(mode="json"))."""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

Status = Literal["green", "amber", "red"]
Step = Literal["precedent", "printed", "other_importer", "vector", "manual"]


class Importer(BaseModel):
    id: str
    code: str
    name_ja: str
    name_en: str
    business: str = ""


class Supplier(BaseModel):
    id: str
    name: str
    country: str
    city: str = ""
    buyers: list[str] = []


class HSNode(BaseModel):
    code: str          # "69", "6912", "691200"
    desc: str
    level: int         # 2, 4 or 6
    section: str = ""  # "XIII"


class InvLine(BaseModel):
    desc: str
    qty: float | None = None
    unit: str | None = None
    unit_price: float | None = None
    amount: float | None = None
    hs: str | None = None        # supplier's printed code, digits only ("691200"), if any
    origin: str | None = None
    row: int | None = None
    handwritten: bool = False


class InvReading(BaseModel):
    model: str
    importer_code: str | None
    supplier_name: str | None
    invoice_no: str | None
    currency: str | None
    incoterms: str | None
    total: float | None
    lines: list[InvLine]
    ms: int
    charges: list[dict] = []     # non-goods rows: freight, insurance, tax, discount ({"label", "amount"})


class AlignedLine(BaseModel):
    desc: str
    desc_b: str | None           # reader B's words when they differ, else None
    qty: float | None
    qty_b: float | None
    unit: str | None
    unit_price: float | None
    unit_price_b: float | None
    amount: float | None
    amount_b: float | None
    hs: str | None
    origin: str | None
    row: int | None
    handwritten: bool
    num_agree: bool              # qty, unit price and amount agree between the two readers
    word_agree: bool             # description agrees between the two readers


class Candidate(BaseModel):
    hs: str                      # 6 digits
    desc: str
    path: list[HSNode]           # chapter -> heading -> subheading
    step: Step
    score: float = 1.0
    reason: str = ""
    approved_by: str | None = None
    approved_at: str | None = None
    n: int = 0
    importer_id: str | None = None


class Check(BaseModel):
    id: str                      # "math", "hs_conflict", "numbers_disagree", "words_disagree", "one_reader", ...
    ok: bool
    msg_ja: str
    msg_en: str


class LineResult(BaseModel):
    idx: int
    aligned: AlignedLine
    candidates: list[Candidate]  # best first, at most 4
    status: Status
    question_ja: str | None
    question_en: str | None
    options: list[str] = []      # HS codes offered as one-tap answers (subset of candidates)
    checks: list[Check]
    value_jpy: int | None = None


class Flag(BaseModel):
    id: str                      # "addon:mould", "addon:free_parts", "cif", "total"
    status: Status
    title_ja: str
    title_en: str
    question_ja: str
    question_en: str
    answers: list[dict]          # [{"id": "add", "ja": "加算する", "en": "Add"}, ...]
    amount_jpy: int | None = None
    evidence: dict = {}          # e.g. {"ref": "PO-7781", "paid_at": "2026-10-20", "mof_case": "..."}


class Declaration(BaseModel):
    decl_id: str
    importer: Importer
    supplier: Supplier | None
    invoice_no: str | None
    currency: str | None
    incoterms: str | None
    fx_rate: float               # JPY per 1 unit of currency (demo rate)
    total: float | None
    received_at: datetime
    lines: list[LineResult]
    flags: list[Flag]
    source_hash: str
    duplicate: bool
    readers_ok: int
    timings_ms: dict[str, int]
    charges: list[dict] = []     # non-goods rows read from the invoice (freight, insurance, tax, discount)
    country: str = "JP"          # country of import (jizen/countries.py)
    valuation_basis: str = "CIF"  # CIF or FOB for that country


class LineDecision(BaseModel):
    idx: int
    hs: str


class FlagDecision(BaseModel):
    id: str
    answer: str


class ConfirmRequest(BaseModel):
    broker: str = "田中"
    decisions: list[LineDecision] = []
    flags: list[FlagDecision] = []


class ConfirmResult(BaseModel):
    decl_id: str
    learned: list[dict]          # [{"desc", "hs", "importer", "approved_by", "n"}]
    csv: str
    report_ja: str
    report_en: str
    already_confirmed: bool
