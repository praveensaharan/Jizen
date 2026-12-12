"""Team view for enterprise use: the audit log (who approved what, when) and who carries how much of the memory."""
from __future__ import annotations

from jizen.data import fmt_hs, load_importers, load_suppliers
from jizen.names import broker_en


def audit_log(graph, importer_id: str | None = None, limit: int = 50) -> list[dict]:
    imps = load_importers()
    ids = [importer_id] if importer_id else list(imps)
    rows = []
    for iid in ids:
        if iid not in imps:
            continue
        for p in graph.precedents(iid):
            rows.append({"importer_id": iid, "importer_name_ja": imps[iid].name_ja, "importer_name_en": imps[iid].name_en,
                         "desc": p["desc"], "hs": fmt_hs(p["hs"]), "approved_by": p.get("approved_by"),
                         "approved_by_en": broker_en(p.get("approved_by")),
                         "approved_at": p.get("approved_at"), "n": int(p.get("n") or 0)})
    rows.sort(key=lambda r: (r["approved_at"] or "", r["n"]), reverse=True)
    return rows[:limit]


def team_stats(graph) -> dict:
    log = audit_log(graph, limit=10_000)
    brokers: dict[str, dict] = {}
    for r in log:
        b = brokers.setdefault(r["approved_by"] or "?", {"name": r["approved_by"] or "?", "name_en": broker_en(r["approved_by"]),
                                                         "items": 0, "uses": 0, "last_at": ""})
        b["items"] += 1
        b["uses"] += r["n"]
        b["last_at"] = max(b["last_at"], r["approved_at"] or "")
    importers = []
    for iid, imp in load_importers().items():
        items = [r for r in log if r["importer_id"] == iid]
        importers.append({"id": iid, "code": imp.code, "name_ja": imp.name_ja, "name_en": imp.name_en,
                          "approved_items": len(items), "brokers": sorted({r["approved_by"] for r in items if r["approved_by"]}),
                          "suppliers": [s.name for s in load_suppliers().values() if iid in s.buyers],
                          "outside_invoice_payments": len(graph.addons_for(iid))})
    return {"brokers": sorted(brokers.values(), key=lambda b: -b["uses"]), "importers": importers,
            "totals": {"approved_items": len(log), "brokers": len(brokers), "importers": len(importers)}}
