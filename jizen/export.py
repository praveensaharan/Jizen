"""Exports for other software: Excel CSV, a declaration-entry CSV, and full JSON (the same shape as the API).

Before confirmation the export carries each line's top candidate and marks it "unconfirmed". After confirmation it
uses the broker's decisions and allocates the costs paid outside the invoice over the lines by value (as confirm does).
"""
from __future__ import annotations

import csv
import io
import re

from jizen.countries import profile as country_profile
from jizen.names import broker_en
from jizen.data import fmt_hs
from jizen.models import ConfirmRequest, Declaration

SCHEMA = "jizen.declaration.v1"


def _chosen(d: Declaration, req: ConfirmRequest | None) -> dict[int, tuple[str, str]]:
    """idx -> (hs6, basis)."""
    dec = {x.idx: x.hs for x in req.decisions} if req else {}
    out = {}
    for l in d.lines:
        top = l.candidates[0] if l.candidates else None
        if l.idx in dec:
            out[l.idx] = (re.sub(r"\D", "", dec[l.idx]), "broker")
        elif top is not None:
            out[l.idx] = (top.hs, top.step if req is None else ("approved history" if top.step == "precedent" else top.step))
        else:
            out[l.idx] = ("", "none")
    return out


def _addons(d: Declaration, req: ConfirmRequest | None) -> int:
    if not req:
        return 0
    ans = {x.id: x.answer for x in req.flags}
    return sum(f.amount_jpy or 0 for f in d.flags if f.id.startswith("addon:") and ans.get(f.id) == "add")


def rows(d: Declaration, req: ConfirmRequest | None, broker: str | None) -> list[dict]:
    chosen = _chosen(d, req)
    add_total = _addons(d, req)
    base = sum(l.value_jpy or 0 for l in d.lines)
    out = []
    for l in d.lines:
        v = l.value_jpy or 0
        alloc = round(add_total * v / base) if base else 0
        hs, basis = chosen[l.idx]
        out.append({
            "decl_id": d.decl_id, "invoice_no": d.invoice_no or "", "importer_code": d.importer.code,
            "importer": d.importer.name_en, "supplier": d.supplier.name if d.supplier else "",
            "line": l.idx + 1, "description": l.aligned.desc, "hs6": fmt_hs(hs) if hs else "",
            "country": d.country, "national_code": f"{country_profile(d.country)['code_name_en']}: to confirm", "status": l.status if req is None else "confirmed", "basis": basis,
            "qty": l.aligned.qty, "unit": l.aligned.unit or "", "unit_price": l.aligned.unit_price,
            "amount": l.aligned.amount, "currency": d.currency or "", "fx_rate": d.fx_rate,
            "value_jpy": v, "addon_alloc_jpy": alloc, "taxable_value_jpy_before_freight": v + alloc,
            "incoterms": d.incoterms or "", "origin": l.aligned.origin or "",
            "open_checks": "; ".join(c.msg_en for c in l.checks if not c.ok),
            "approved_by": broker or "",
        })
    return out


def to_csv(d: Declaration, req: ConfirmRequest | None, broker: str | None) -> str:
    """UTF-8 with BOM so Excel opens Japanese text correctly."""
    rs = rows(d, req, broker)
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rs[0].keys()) if rs else ["decl_id"])
    w.writeheader()
    w.writerows(rs)
    return "﻿" + buf.getvalue()


def to_entry_csv(d: Declaration, req: ConfirmRequest | None, broker: str | None, lang: str = "ja") -> str:
    """One row per declaration line with Japanese headings, for keying into or importing to broker software.
    Not an official NACCS file: the 9-digit statistical code and the freight/insurance amounts are left to the broker."""
    head = ["申告番号(内部)", "輸入者コード", "仕入書番号", "欄", "品名", "HS(6桁)", "国別コード / national code", "数量", "単位",
            "仕入書価格", "通貨", "換算レート", "課税価格(円・運賃保険料前)", "うち加算額(円)", "取引条件", "原産国", "状態", "根拠", "承認者"]
    if lang == "en":
        head = ["Declaration (internal)", "Importer code", "Invoice no.", "Line", "Description", "HS (6 digits)", "National code",
                "Quantity", "Unit", "Invoice amount", "Currency", "Exchange rate", "Taxable value (JPY, before freight)",
                "Of which added (JPY)", "Terms", "Origin", "Status", "Basis", "Approved by"]
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(head)
    for r in rows(d, req, broker):
        w.writerow([r["decl_id"], r["importer_code"], r["invoice_no"], r["line"], r["description"], r["hs6"], r["national_code"],
                    r["qty"], r["unit"], r["amount"], r["currency"], r["fx_rate"], r["taxable_value_jpy_before_freight"],
                    r["addon_alloc_jpy"], r["incoterms"], r["origin"],
                    ("confirmed" if req else "draft") if lang == "en" else ("確定" if req else "未確定"), r["basis"],
                    broker_en(r["approved_by"]) if lang == "en" else r["approved_by"]])
    return "﻿" + buf.getvalue()


def to_json(d: Declaration, req: ConfirmRequest | None, broker: str | None, trace: dict | None) -> dict:
    return {
        "schema": SCHEMA,
        "confirmed": req is not None,
        "declaration": d.model_dump(mode="json"),
        "decisions": req.model_dump(mode="json") if req else None,
        "lines": rows(d, req, broker),
        "trace": trace,
    }
