"""Past declarations: persisted per declaration (Neo4j :Declaration node, or memory for tests), with the totals a
broker needs for monthly / quarterly / yearly reports. See HISTORY_API.md."""
from __future__ import annotations

import base64
import csv
import io
import json
import threading
from datetime import date, datetime

from PIL import Image

from jizen.data import JST, fmt_hs, hs_tree, load_importers
from jizen.models import ConfirmRequest, ConfirmResult, Declaration
from jizen.names import broker_en

SUMMARY_KEYS = ["decl_id", "received_at", "importer_id", "supplier_name", "invoice_no", "currency", "lines", "green", "asked",
                "questions", "flags", "goods_value_jpy", "addon_jpy", "outside_invoice_flagged_jpy", "taxable_jpy",
                "chapters", "broker", "status", "seeded"]


def _thumb(img: bytes | None) -> str | None:
    if not img:
        return None
    try:
        im = Image.open(io.BytesIO(img)).convert("RGB")
        im.thumbnail((1400, 1400))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=72)
        return base64.b64encode(out.getvalue()).decode("ascii")
    except Exception:
        return None


def summarize(d: Declaration, req: ConfirmRequest | None = None, broker: str | None = None, status: str = "draft") -> dict:
    dec = {x.idx: x.hs for x in (req.decisions if req else [])}
    ans = {x.id: x.answer for x in (req.flags if req else [])}
    chapters: dict[str, int] = {}
    rows = []
    for l in d.lines:
        code = (dec.get(l.idx) or (l.candidates[0].hs if l.candidates else "")).replace(".", "")
        v = int(l.value_jpy or 0)
        if code:
            chapters[code[:2]] = chapters.get(code[:2], 0) + v
        top = next((c for c in l.candidates if c.hs == code), None)
        rows.append({"line": l.idx + 1, "desc": l.aligned.desc, "hs": fmt_hs(code) if code else "", "qty": l.aligned.qty,
                     "unit": l.aligned.unit, "amount": l.aligned.amount, "value_jpy": v, "status": l.status,
                     "basis": top.step if top else ("manual" if code else ""),
                     "approved_by": broker if status == "confirmed" else ""})
    flagged = sum(int(f.amount_jpy or 0) for f in d.flags if f.id.startswith("addon:"))
    added = sum(int(f.amount_jpy or 0) for f in d.flags if f.id.startswith("addon:") and ans.get(f.id) == "add")
    goods = sum(int(l.value_jpy or 0) for l in d.lines)
    at = d.received_at.astimezone(JST)
    asked = sum(1 for l in d.lines if l.status != "green")
    return {"decl_id": d.decl_id, "received_at": at.isoformat(), "year": at.year, "month": at.month,
            "quarter": (at.month - 1) // 3 + 1, "importer_id": d.importer.id,
            "supplier_name": d.supplier.name if d.supplier else None, "invoice_no": d.invoice_no, "currency": d.currency,
            "country": d.country,
            "lines": len(d.lines), "green": len(d.lines) - asked, "asked": asked, "questions": asked + len(d.flags),
            "flags": [f.id for f in d.flags], "goods_value_jpy": goods, "addon_jpy": added,
            "outside_invoice_flagged_jpy": flagged, "taxable_jpy": goods + added, "chapters": chapters,
            "broker": broker or "", "status": status, "descs": " | ".join(l.aligned.desc for l in d.lines), "rows": rows}


class History:
    """Neo4j-backed when graph has _run, else in memory."""

    def __init__(self, graph=None):
        self._neo = graph if graph is not None and hasattr(graph, "_run") else None
        self._mem: dict[str, dict] = {}
        self._lock = threading.Lock()

    # ---------- writes ----------
    def save(self, d: Declaration, img: bytes | None = None, req: ConfirmRequest | None = None, broker: str | None = None,
             result: ConfirmResult | None = None, seeded: bool = False) -> None:
        status = "confirmed" if result is not None else "draft"
        s = summarize(d, req, broker, status)
        rec = {**{k: v for k, v in s.items() if k not in ("chapters", "rows")}, "chapters_json": json.dumps(s["chapters"]),
               "rows_json": json.dumps(s["rows"], ensure_ascii=False), "decl_json": d.model_dump_json(),
               "confirm_json": req.model_dump_json() if req else None, "seeded": seeded}
        thumb = _thumb(img)
        if self._neo is not None:
            if status == "draft" and self._neo._run("MATCH (x:Declaration {id: $id}) WHERE x.status = 'confirmed' RETURN 1 AS c",
                                                    id=d.decl_id):
                return  # never downgrade a confirmed declaration
            self._neo._run("MERGE (x:Declaration {id: $id}) SET x += $rec "
                           "WITH x MATCH (i:Importer {id: $imp}) MERGE (x)-[:FOR]->(i)",
                           id=d.decl_id, rec=rec, imp=d.importer.id)
            if thumb:
                self._neo._run("MATCH (x:Declaration {id: $id}) SET x.image_b64 = $img", id=d.decl_id, img=thumb)
        else:
            with self._lock:
                cur = self._mem.get(d.decl_id, {})
                if status == "draft" and cur.get("status") == "confirmed":
                    return
                self._mem[d.decl_id] = {**cur, **rec, "image_b64": thumb or cur.get("image_b64")}

    def save_many(self, items: list[tuple[Declaration, ConfirmRequest, str]]) -> None:
        """Bulk insert of confirmed declarations (seed history), without images."""
        recs = []
        for d, req, broker in items:
            s = summarize(d, req, broker, "confirmed")
            recs.append({**{k: v for k, v in s.items() if k not in ("chapters", "rows")}, "chapters_json": json.dumps(s["chapters"]),
                         "rows_json": json.dumps(s["rows"], ensure_ascii=False), "decl_json": d.model_dump_json(),
                         "confirm_json": req.model_dump_json(), "seeded": True, "id": d.decl_id})
        if self._neo is not None:
            for i in range(0, len(recs), 50):
                self._neo._run("UNWIND $rows AS r MERGE (x:Declaration {id: r.id}) SET x += r "
                               "WITH x, r MATCH (i:Importer {id: r.importer_id}) MERGE (x)-[:FOR]->(i)", rows=recs[i:i + 50])
        else:
            with self._lock:
                for r in recs:
                    self._mem[r["id"]] = r

    # ---------- reads ----------
    def _query(self, year=None, quarter=None, month=None, importer_id=None, status="all", q=None, limit=2000,
               country=None) -> list[dict]:
        if self._neo is not None:
            rows = self._neo._run(
                "MATCH (x:Declaration) WHERE x.status IS NOT NULL "
                "AND ($year IS NULL OR x.year = $year) AND ($quarter IS NULL OR x.quarter = $quarter) "
                "AND ($month IS NULL OR x.month = $month) AND ($imp IS NULL OR x.importer_id = $imp) "
                "AND ($status = 'all' OR x.status = $status) AND ($country IS NULL OR coalesce(x.country, 'JP') = $country) "
                "AND ($search IS NULL OR toLower(coalesce(x.invoice_no,'') + ' ' + coalesce(x.supplier_name,'') + ' ' + coalesce(x.descs,'')) CONTAINS toLower($search)) "
                "RETURN x {.*, image_b64: null, decl_json: null, confirm_json: null} AS x ORDER BY x.received_at DESC LIMIT $limit",
                year=year, quarter=quarter, month=month, imp=importer_id, status=status, search=q or None, limit=limit,
                country=country)
            return [r["x"] for r in rows]
        out = []
        for r in self._mem.values():
            if year and r.get("year") != year or quarter and r.get("quarter") != quarter or month and r.get("month") != month:
                continue
            if importer_id and r.get("importer_id") != importer_id or status != "all" and r.get("status") != status:
                continue
            if country and (r.get("country") or "JP") != country:
                continue
            if q and q.lower() not in f"{r.get('invoice_no') or ''} {r.get('supplier_name') or ''} {r.get('descs') or ''}".lower():
                continue
            out.append({k: v for k, v in r.items() if k not in ("image_b64", "decl_json", "confirm_json")})
        return sorted(out, key=lambda r: r["received_at"], reverse=True)[:limit]

    def items(self, **f) -> list[dict]:
        imps = load_importers()
        out = []
        for r in self._query(**f):
            imp = imps.get(r.get("importer_id"))
            out.append({"decl_id": r.get("decl_id") or r.get("id"), "received_at": r["received_at"],
                        "importer_id": r.get("importer_id"), "importer_name_ja": imp.name_ja if imp else "",
                        "importer_name_en": imp.name_en if imp else "", "supplier_name": r.get("supplier_name"),
                        "invoice_no": r.get("invoice_no"), "currency": r.get("currency"), "lines": r.get("lines", 0),
                        "green": r.get("green", 0), "asked": r.get("asked", 0), "questions": r.get("questions", 0),
                        "flags": list(r.get("flags") or []), "goods_value_jpy": r.get("goods_value_jpy", 0),
                        "addon_jpy": r.get("addon_jpy", 0), "outside_invoice_flagged_jpy": r.get("outside_invoice_flagged_jpy", 0),
                        "taxable_jpy": r.get("taxable_jpy", 0), "chapters": json.loads(r.get("chapters_json") or "{}"),
                        "broker": r.get("broker") or "", "broker_en": broker_en(r.get("broker")),
                        "status": r.get("status"), "seeded": bool(r.get("seeded")),
                        "country": r.get("country") or "JP",
                        "_rows": r.get("rows_json")})
        return out

    def get(self, decl_id: str) -> tuple[Declaration, bytes | None, ConfirmRequest | None, str] | None:
        if self._neo is not None:
            r = self._neo._run("MATCH (x:Declaration {id: $id}) WHERE x.decl_json IS NOT NULL "
                               "RETURN x.decl_json AS d, x.image_b64 AS img, x.confirm_json AS c, x.status AS s, x.broker AS b",
                               id=decl_id)
            if not r:
                return None
            r = r[0]
        else:
            m = self._mem.get(decl_id)
            if not m or not m.get("decl_json"):
                return None
            r = {"d": m["decl_json"], "img": m.get("image_b64"), "c": m.get("confirm_json"), "s": m.get("status"), "b": m.get("broker")}
        d = Declaration.model_validate_json(r["d"])
        img = base64.b64decode(r["img"]) if r.get("img") else None
        req = ConfirmRequest.model_validate_json(r["c"]) if r.get("c") else None
        return d, img, req, r.get("s") or "draft"


def period(year: int | None, quarter: int | None, month: int | None) -> dict:
    if year == 0:
        return {"label": "All time", "year": None, "from": None, "to": None, "months": None}
    y = year or datetime.now(JST).year
    if month:
        last = (date(y + (month == 12), month % 12 + 1, 1) - date.resolution).isoformat()
        return {"label": f"{y}-{month:02d}", "year": y, "quarter": (month - 1) // 3 + 1, "month": month,
                "from": f"{y}-{month:02d}-01", "to": last, "months": [f"{y}-{month:02d}"]}
    if quarter:
        m0 = (quarter - 1) * 3 + 1
        last = (date(y + (quarter == 4), (m0 + 3 - 1) % 12 + 1, 1) - date.resolution).isoformat()
        return {"label": f"{y} Q{quarter}", "year": y, "quarter": quarter, "from": f"{y}-{m0:02d}-01", "to": last,
                "months": [f"{y}-{m:02d}" for m in range(m0, m0 + 3)]}
    return {"label": str(y), "year": y, "from": f"{y}-01-01", "to": f"{y}-12-31", "months": [f"{y}-{m:02d}" for m in range(1, 13)]}


def summary(hist: History, year=None, quarter=None, month=None, importer_id=None, status="all", country=None) -> dict:
    p = period(year, quarter, month)
    if p["year"] is None:
        quarter = month = None
    items = hist.items(year=p["year"], quarter=quarter, month=month, importer_id=importer_id, status=status, country=country)
    if p["months"] is None:  # all time: every month that has data
        p["months"] = sorted({r["received_at"][:7] for r in items})
    conf = [i for i in items if i["status"] == "confirmed"]

    def agg(rows):
        lines = sum(r["lines"] for r in rows)
        return {"declarations": len(rows), "lines": lines, "questions": sum(r["questions"] for r in rows),
                "auto_rate": round(sum(r["green"] for r in rows) / lines, 3) if lines else 0.0,
                "goods_value_jpy": sum(r["goods_value_jpy"] for r in rows), "addon_jpy": sum(r["addon_jpy"] for r in rows),
                "outside_invoice_flagged_jpy": sum(r["outside_invoice_flagged_jpy"] for r in rows),
                "taxable_jpy": sum(r["taxable_jpy"] for r in rows)}

    k = agg(items)
    kpis = {**k, "confirmed": len(conf), "drafts": len(items) - len(conf)}
    by_month = []
    for m in p["months"]:
        a = agg([r for r in items if r["received_at"][:7] == m])
        by_month.append({"month": m, **{x: a[x] for x in ("declarations", "taxable_jpy", "addon_jpy", "outside_invoice_flagged_jpy",
                                                           "questions", "auto_rate", "lines")}})
    quarters = sorted({(int(m[:4]), (int(m[5:7]) - 1) // 3 + 1) for m in p["months"]})
    by_quarter = []
    for y, qn in quarters:
        a = agg([r for r in items if int(r["received_at"][:4]) == y and (int(r["received_at"][5:7]) - 1) // 3 + 1 == qn])
        by_quarter.append({"quarter": f"{y} Q{qn}", **{x: a[x] for x in ("declarations", "taxable_jpy", "addon_jpy",
                                                                          "outside_invoice_flagged_jpy", "questions", "auto_rate")}})
    imps = load_importers()
    by_importer = []
    for iid, imp in imps.items():
        rows = [r for r in items if r["importer_id"] == iid]
        if rows:
            a = agg(rows)
            by_importer.append({"importer_id": iid, "name_ja": imp.name_ja, "name_en": imp.name_en, "declarations": a["declarations"],
                                "taxable_jpy": a["taxable_jpy"], "addon_jpy": a["addon_jpy"],
                                "outside_invoice_flagged_jpy": a["outside_invoice_flagged_jpy"]})
    chap: dict[str, list[int]] = {}
    for r in items:
        rows = json.loads(r.get("_rows") or "[]")
        for ch, v in r["chapters"].items():
            chap.setdefault(ch, [0, 0])[0] += v
        for row in rows:
            ch = (row.get("hs") or "")[:2]
            if ch:
                chap.setdefault(ch, [0, 0])[1] += 1
    tree = hs_tree()
    by_chapter = sorted(({"chapter": ch, "desc": tree[ch].desc if ch in tree else "", "value_jpy": v[0], "lines": v[1]}
                         for ch, v in chap.items()), key=lambda x: -x["value_jpy"])
    brokers: dict[str, list[int]] = {}
    for r in conf:
        b = brokers.setdefault(r["broker"] or "?", [0, 0])
        b[0] += 1
        b[1] += r["lines"]
    by_broker = sorted(({"name": n, "name_en": broker_en(n), "declarations": v[0], "lines_approved": v[1]} for n, v in brokers.items()),
                       key=lambda x: -x["declarations"])
    from jizen.countries import profile
    by_country = []
    for c in sorted({r["country"] for r in items}):
        a = agg([r for r in items if r["country"] == c])
        cp = profile(c)
        by_country.append({"country": c, "name_ja": cp["name_ja"], "name_en": cp["name_en"], "basis": cp["basis"],
                           "declarations": a["declarations"], "taxable_jpy": a["taxable_jpy"], "addon_jpy": a["addon_jpy"],
                           "outside_invoice_flagged_jpy": a["outside_invoice_flagged_jpy"]})
    return {"period": {k: v for k, v in p.items() if k != "months"}, "kpis": kpis, "by_month": by_month,
            "by_quarter": by_quarter, "by_importer": by_importer, "by_chapter": by_chapter, "by_broker": by_broker,
            "by_country": by_country}


def export(hist: History, fmt: str, year=None, quarter=None, month=None, importer_id=None, status="all", q=None,
           country=None, lang: str = "ja") -> tuple[str, str, str]:
    """(body, media type, filename)."""
    p = period(year, quarter, month)
    if p["year"] is None:
        quarter = month = None
    items = hist.items(year=p["year"], quarter=quarter, month=month, importer_id=importer_id, status=status, q=q, country=country)
    label = p["label"].replace(" ", "-") + (f"_{importer_id}" if importer_id else "") + (f"_{country}" if country else "")
    if fmt == "json":
        body = json.dumps({"period": {k: v for k, v in p.items() if k != "months"},
                           "summary": summary(hist, year, quarter, month, importer_id, status, country)["kpis"],
                           "declarations": [{k: v for k, v in i.items() if k != "_rows"} | {"lines_detail": json.loads(i["_rows"] or "[]")}
                                            for i in items]}, ensure_ascii=False, indent=1)
        return body, "application/json", f"jizen_{label}.json"
    buf = io.StringIO()
    w = csv.writer(buf)
    if fmt == "lines":
        w.writerow(["decl_id", "received_at", "importer", "supplier", "invoice_no", "line", "description", "hs6", "qty", "unit",
                    "amount", "currency", "value_jpy", "status", "basis", "approved_by"])
        for i in items:
            for r in json.loads(i["_rows"] or "[]"):
                w.writerow([i["decl_id"], i["received_at"][:16], i["importer_name_en" if lang == "en" else "importer_name_ja"],
                            i["supplier_name"] or "", i["invoice_no"] or "", r["line"], r["desc"], r["hs"], r["qty"], r["unit"] or "",
                            r["amount"], i["currency"] or "", r["value_jpy"], r["status"], r["basis"],
                            broker_en(r["approved_by"]) if lang == "en" else r["approved_by"]])
        name = f"jizen_{label}_lines.csv"
    else:
        w.writerow(["decl_id", "received_at", "importer", "supplier", "invoice_no", "currency", "lines", "auto_passed", "asked",
                    "goods_value_jpy", "addon_jpy", "outside_invoice_flagged_jpy", "taxable_jpy", "broker", "status"])
        for i in items:
            w.writerow([i["decl_id"], i["received_at"][:16], i["importer_name_en" if lang == "en" else "importer_name_ja"],
                        i["supplier_name"] or "", i["invoice_no"] or "", i["currency"] or "", i["lines"], i["green"], i["asked"],
                        i["goods_value_jpy"], i["addon_jpy"], i["outside_invoice_flagged_jpy"], i["taxable_jpy"],
                        i["broker_en"] if lang == "en" else i["broker"], i["status"]])
        name = f"jizen_{label}.csv"
    return "﻿" + buf.getvalue(), "text/csv; charset=utf-8", name
