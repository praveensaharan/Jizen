# History and dashboard API (past declarations)

Every declaration is persisted in Neo4j as `(:Declaration)` when it is read (status `draft`) and updated when the broker confirms (status `confirmed`). The dashboard (`/dashboard`) reads only these endpoints. Past declarations from 2026-01 to 2026-12-11 are seeded as **synthetic demo history** (`seeded: true`); rehearsal declarations are removed by `./reset_demo.sh`.

Money is in yen. `goods_value_jpy` = invoice amount × demo FX. `addon_jpy` = payments outside the invoice the broker chose to **add**. `outside_invoice_flagged_jpy` = all such payments Jizen raised (added or not). `taxable_jpy` = goods + addons (freight/insurance are asked about, not computed).

## GET /api/history
Query: `year` (e.g. 2026), `quarter` (1-4), `month` (1-12), `importer_id`, `status` (`confirmed` | `draft` | `all`, default `all`), `q` (matches invoice no, supplier, description), `limit` (default 500).
```json
{"count": 2, "items": [
 {"decl_id": "minami-20261208101500-ab12cd", "received_at": "2026-12-08T10:15:00+09:00",
  "importer_id": "minami", "importer_name_ja": "ミナミ電子工業株式会社", "importer_name_en": "Minami Denshi Kogyo Co., Ltd.",
  "supplier_name": "Shenzhen Brightway Electronics Co., Ltd.", "invoice_no": "INV-SB-0388", "currency": "USD",
  "lines": 4, "green": 3, "asked": 1, "flags": ["addon:mould", "addon:free_parts", "cif"],
  "goods_value_jpy": 2835000, "addon_jpy": 1800000, "outside_invoice_flagged_jpy": 2120000, "taxable_jpy": 4635000,
  "chapters": {"85": 2835000}, "broker": "田中", "status": "confirmed", "seeded": false}
]}
```

## GET /api/history/summary
Same filters (`year`, `quarter`, `month`, `importer_id`). Default: the current year.
```json
{"period": {"label": "2026 Q4", "year": 2026, "quarter": 4, "from": "2026-10-01", "to": "2026-12-31"},
 "kpis": {"declarations": 21, "confirmed": 20, "drafts": 1, "lines": 96, "auto_rate": 0.71, "questions": 38,
          "goods_value_jpy": 41250000, "addon_jpy": 3600000, "outside_invoice_flagged_jpy": 4240000, "taxable_jpy": 44850000},
 "by_month":   [{"month": "2026-10", "declarations": 7, "taxable_jpy": 15100000, "addon_jpy": 1800000, "questions": 14, "auto_rate": 0.66}],
 "by_quarter": [{"quarter": "2026 Q1", "declarations": 18, "taxable_jpy": 30100000, "addon_jpy": 0, "questions": 40, "auto_rate": 0.52}],
 "by_importer":[{"importer_id": "minami", "name_ja": "ミナミ電子工業株式会社", "name_en": "Minami Denshi Kogyo Co., Ltd.", "declarations": 9, "taxable_jpy": 30000000, "addon_jpy": 3600000}],
 "by_chapter": [{"chapter": "85", "desc": "Electrical machinery and equipment ...", "value_jpy": 25000000, "lines": 30}],
 "by_broker":  [{"name": "田中", "declarations": 12, "lines_approved": 50}]}
```
`by_month` and `by_quarter` always cover the whole selected period (zero rows included), oldest first. `auto_rate` = green lines ÷ lines (0..1).

## GET /api/history/export
Query: the same filters plus `format`: `csv` (one row per declaration), `lines` (one row per line: decl, HS, description, qty, value, approved by), or `json`. Returns a download (`Content-Disposition: attachment; filename="jizen_2026-Q4.csv"`). CSV is UTF-8 with BOM, so Excel opens Japanese correctly.

## Existing endpoints that now also work for past declarations
`GET /api/declarations/{id}`, `GET /api/declarations/{id}/image` (stored downscaled), `GET /api/declarations/{id}/export?format=...`. So `/app#<decl_id>` opens any past declaration read-only if it is confirmed.
