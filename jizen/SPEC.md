# Jizen (事前): the audit before customs' audit

**Who:** a 通関士 (licensed customs broker) preparing import declarations from supplier invoices.
**Problem (MOF, 2026-11-11):** 72.3% of audited importers under-declared; ¥12.7bn collected; 84.0% of errors are "invoice correct, declaration wrong" (mostly costs paid outside the invoice: moulds, free parts).
**What Jizen does:** photo of a commercial invoice → two Nebius VLMs read it independently → each line gets an HS code from the importer's own approved history (Neo4j), or a question → document-level checks for costs paid outside the invoice (graph edges importer→supplier) and CIF basis → the broker taps answers → each answer is stored with who approved it → the next invoice with the same words is green.

All names are fictional. Run: `./run_jizen.sh` (port 8600).

## Green rule (never a silent wrong line)
A line is **green only if all hold**:
- the top candidate is a `precedent` of THIS importer for this exact description (normalised);
- both readers agree on the description words and on qty, unit price and amount;
- qty × unit price = amount (±0.01 or 0.5%);
- if the supplier printed an HS code, it equals the precedent's code.

Otherwise **amber** (one tap resolves it) or **red** (no candidate, arithmetic failure, or unreadable numbers). Model picks (`vector`) are never green.

## API (JSON = `jizen/models.py` shapes)

| Method | Path | Body / query | Returns |
|---|---|---|---|
| GET | `/api/health` | | `{"ok": true, "graph": "neo4j"|"memory", "llm": "nebius"|"fake"}` |
| GET | `/api/importers` | | `[Importer]` |
| POST | `/api/declarations/image` | multipart `file` (jpeg/png/heic), optional form field `importer_id` | `Declaration` (201). 422 `{"detail": {"code": "importer_needed", "message_ja", "message_en"}}` if the importer code can't be read and none was given. 503 `{"detail": {"code": "reader_failed", ...}}` |
| GET | `/api/declarations` | | `[{"decl_id", "importer": Importer, "supplier_name", "invoice_no", "received_at", "counts": {"green","amber","red"}, "flags": n, "confirmed": bool}]` newest first |
| GET | `/api/declarations/{id}` | | `Declaration` |
| GET | `/api/declarations/{id}/image` | | the normalised JPEG |
| POST | `/api/declarations/{id}/confirm` | `ConfirmRequest` | `ConfirmResult`. Idempotent: a second confirm returns `already_confirmed: true` and learns nothing |
| GET | `/api/hs/search?q=mug` | | `[Candidate]` (step `manual`), for red lines |
| GET | `/api/graph/{importer_id}` | | `{"nodes": [{"id","label","group","title"}], "edges": [{"from","to","label","dashes"?}]}` for vis-network. Groups: `importer`, `supplier`, `desc`, `hs6`, `hs4`, `hs2`, `addon` |

Static: `/` = home page (`home.html`: problem, numbers, how it works, models, what-if table, samples, system check, plans), `/app` = review app (`index.html`), `/upload` = phone upload page (`upload.html`), `/static/*`.

Added on event day: `GET /api/models`, `GET /api/selftest` (`jizen/selftest.py`; items carry `status` ok|warn|fail), `GET /api/samples` + `sample=<id>` on upload (`jizen/samples.py`), live trace `GET /api/trace/{id}?since=n` and `GET /api/declarations/{id}/trace` (`jizen/trace.py`), `GET /api/declarations/{id}/export?format=csv|entry|json` (`jizen/export.py`), `GET /api/audit`, `GET /api/team` (`jizen/team.py`). Measured what-if table: `scripts/ablation_jizen.py` → `static/ablation.json`. Plans: `static/plans.json`.

New-item search (`resolver.search_hs`): embedding + Neo4j vector index **and** gpt-oss naming up to 3 HS headings expanded through the HS tree, in parallel, 9 s budget; word overlap only if both fail.

### Example `Declaration` (abridged)
```json
{
  "decl_id": "kirari-20261212150102-a1b2c3",
  "importer": {"id": "kirari", "code": "IM-101", "name_ja": "株式会社きらり雑貨", "name_en": "Kirari Zakka Co., Ltd."},
  "supplier": {"id": "hanoi_craft", "name": "Hanoi Craft Ceramics JSC", "country": "VN"},
  "invoice_no": "INV-HC-1207", "currency": "USD", "incoterms": "FOB Haiphong", "fx_rate": 150.0, "total": null,
  "lines": [
    {"idx": 0, "status": "green",
     "aligned": {"desc": "Stoneware mug 350ml", "desc_b": null, "qty": 400, "qty_b": 400, "unit": "pcs", "unit_price": 1.1, "unit_price_b": 1.1, "amount": 440.0, "amount_b": 440.0, "hs": "691200", "origin": "VN", "row": 1, "handwritten": false, "num_agree": true, "word_agree": true},
     "candidates": [{"hs": "691200", "desc": "Ceramic tableware ...; other than of porcelain or china", "step": "precedent", "approved_by": "田中", "approved_at": "2026-08-21", "n": 6,
                     "path": [{"code": "69", "desc": "Ceramic products", "level": 2}, {"code": "6912", "desc": "...", "level": 4}, {"code": "691200", "desc": "...", "level": 6}]}],
     "question_ja": null, "question_en": null, "options": [], "checks": [{"id": "math", "ok": true, "msg_ja": "数量×単価=金額", "msg_en": "qty × price = amount"}], "value_jpy": 66000},
    {"idx": 4, "status": "amber",
     "aligned": {"desc": "Ceramic mug", "qty": 200, "unit_price": 1.2, "amount": 240.0, "handwritten": true, "num_agree": true, "word_agree": true, "...": "..."},
     "candidates": [{"hs": "691200", "step": "vector", "reason": "mug of ceramic; not stated as porcelain", "...": "..."}, {"hs": "691110", "step": "vector", "...": "..."}],
     "question_ja": "磁器製ですか、それ以外の陶磁器ですか？", "question_en": "Is it porcelain/china, or other ceramic (stoneware, earthenware)?",
     "options": ["691200", "691110"], "checks": [], "value_jpy": 36000}
  ],
  "flags": [
    {"id": "cif", "status": "amber", "title_ja": "FOB条件: 運賃・保険料の加算", "title_en": "FOB invoice: add freight and insurance",
     "question_ja": "課税価格はCIF。運賃と保険料を加算しましたか？", "question_en": "Japan values imports on a CIF basis. Freight and insurance added?",
     "answers": [{"id": "added", "ja": "加算済み", "en": "Added"}, {"id": "na", "ja": "該当なし", "en": "Not applicable"}]},
    {"id": "addon:mould", "status": "amber", "title_ja": "インボイス外の支払い: 金型代金", "title_en": "Paid outside the invoice: mould cost",
     "question_ja": "この仕入先に金型代金 ¥1,800,000 を別途支払っています (2026-10-20, PO-7781)。課税価格に加算しますか？",
     "question_en": "You paid this supplier a ¥1,800,000 mould cost outside the invoice (2026-10-20, PO-7781). Add it to the taxable value?",
     "answers": [{"id": "add", "ja": "加算する", "en": "Add"}, {"id": "already", "ja": "加算済み", "en": "Already added"}, {"id": "unrelated", "ja": "本件と無関係", "en": "Not for these goods"}],
     "amount_jpy": 1800000, "evidence": {"ref": "PO-7781", "paid_at": "2026-10-20", "mof_case": "MOF 輸入事後調査 事例4"}}
  ],
  "duplicate": false, "readers_ok": 2, "timings_ms": {"read": 14200, "resolve": 2100, "total": 16500}
}
```

### Confirm
Request: `{"broker": "田中", "decisions": [{"idx": 4, "hs": "691200"}], "flags": [{"id": "addon:mould", "answer": "add"}, {"id": "cif", "answer": "added"}]}`. Decisions are needed only for non-green lines (green lines confirm their top candidate). Every flag needs an answer.
Response `learned`: `[{"desc": "Ceramic mug", "hs": "691200", "importer": "kirari", "approved_by": "田中", "n": 1}]`. Toast: 「学習: きらり雑貨「Ceramic mug」= 6912.00 (承認 田中)」 / "Learned: Kirari 'Ceramic mug' = 6912.00 (approved by 田中)".

## UI (bilingual, Japanese first: `確定 / Confirm`)
- **Inbox** (left rail or top): declarations newest first with importer, invoice no, chips (green/amber/red counts), flags count, confirmed tick. Polls `/api/declarations` every 3 s, so a phone upload appears by itself.
- **Review:** left = invoice image (zoomable); right = flags panel (document checks first: the "84%" moment), then the lines table: description (handwritten badge), qty × price = amount, ¥ value, HS code as `6912.00` with its path (Ch.69 › 6912 › 6912.00) and who approved it, status chip. Amber line: question + one-tap option buttons (each shows code + short desc). Red line: HS search box (`/api/hs/search`). Footer: broker name (default 田中) + `確定 / Confirm` (disabled until every non-green line has a choice and every flag an answer). After confirm: toast(s) "Learned …", CSV download, pre-audit report.
- **Graph:** vis-network panel for the importer (`/api/graph/{importer}`): importer → descriptions → HS6 → HS4 → Ch, supplier edges with red "paid outside invoice" add-on edges; edge labels like "n=3 · 田中 · 09/03".
- **Upload page** (`/upload`, phone): big camera button (`<input type=file accept="image/*" capture="environment">`), optional importer picker, progress state ("読み取り中… 2つのAIが別々に読んでいます / Reading… two AIs read it independently"), then link "Open review".
- Fake-free: no mock data in production paths; `?mock=1` may load `static/mock_declaration.json` for development only.
- Format codes as `NNNN.NN`. Money: invoice currency with 2 decimals; yen with thousands separators.
