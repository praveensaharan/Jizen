# Your invoices for Jizen testing

Drop photos here and they become regression cases on the next run. Nothing is uploaded to the demo server or Neo4j: the run uses a private in-memory graph.

## 1. Photos
Put each photo in `photos/`, named `<name>.<ext>`. Use letters, digits, `-` and `_` (e.g. `acme-2026-11-03.jpg`). JPEG, PNG and HEIC all work, straight from the phone.

## 2. Answer key (optional, but needed for accuracy numbers)
Add `truth/<name>.json` with the same `<name>`. Without it, the run still checks for crashes and wrong greens, and reports what Jizen read.

```json
{
  "importer_id": "kirari",
  "header": {"supplier_name": "Hanoi Craft Ceramics JSC", "invoice_no": "INV-1234", "currency": "USD",
             "incoterms": "FOB Haiphong", "total": 1655.00},
  "lines": [
    {"desc": "Stoneware mug 350ml", "qty": 400, "unit": "pcs", "unit_price": 1.10, "amount": 440.00,
     "hs": "6912.00", "handwritten": false, "hs6": "691200"},
    {"desc": "Ceramic teapot 1L", "qty": 50, "unit": "pcs", "unit_price": 4.80, "amount": 240.00,
     "hs": null, "handwritten": true}
  ],
  "flags": ["cif"]
}
```

- `importer_id`: `kirari`, `minami` or `aoba`. Use `null` if Jizen must read the consignee code box itself (then a missing code is expected to give `importer_needed`).
- `desc`: exactly as written on the paper, with no translation.
- Numbers: plain numbers, with no thousands separators or currency signs. Use `null` for anything blank or unreadable, and list the field names in an optional `"uncertain": ["qty"]` to leave them unscored.
- `hs`: the code printed on the invoice, if any. `hs6` (optional): the correct 6-digit code, used to catch a wrong green.
- `flags` (optional): the document checks Jizen must raise: `cif`, `supplier_new`, `addon:mould`, `addon:free_parts`, `total`.
- Optional `"status"` per line (`green`, `amber`, `red` or `not_green`) pins what Jizen must show.

## 3. Run
```bash
.venv/bin/python -I testset/jizen_regression/run_regression.py --group user
```
Results go to `testset/jizen_regression/report.md` (one section per photo: lines read vs your key, status, HS options, question, flags, timings) and to `summary.json`.

New importers or suppliers in your data need rows in `jizen/data/importers.json`, `suppliers.json` and `precedents.csv` before Jizen can turn their lines green. Send those rows to the backend session (e26fda); the test session doesn't edit Jizen data.
