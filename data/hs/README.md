# Japan tariff data: chapters 73 (iron/steel articles) and 85 (electrical equipment)

Downloaded 2026-12-12 from Japan Customs, 実行関税率表 **2026-12-03 edition** (the latest listed at https://www.customs.go.jp/tariff/index.htm).

## Files
| File | What |
|---|---|
| `raw/j_73.htm`, `raw/j_85.htm` | Japanese chapter pages (Shift_JIS/CP932), from `/tariff/2026_12_03/data/` |
| `raw/e_73.htm`, `raw/e_85.htm` | English chapter pages, from `/english/tariff/2026_12_03/data/` |
| `raw/73r.pdf`, `raw/85r.pdf` | Chapter notes (類注), HS2022 edition, from `/tariff/2022_01_01/data/` |
| `raw/G15b.pdf`, `raw/H16b.pdf` | Section XV and XVI notes (部注) |
| `raw/tuusoku.pdf` | General Interpretive Rules (関税率表の解釈に関する通則) |
| `notes/*.txt` | Text extracted from those PDFs (Japanese only; the English site has no notes PDFs) |
| `tariff_rows.csv` | Every row of both chapters (788): headings, subheadings, text-only levels, 9-digit codes |
| `codes.csv` | Only the 529 nine-digit statistical codes (169 in ch. 73, 360 in ch. 85) |

Rebuild the CSVs with `python3 -I scripts/build_hs.py data/hs/raw data/hs 73 85`.

## Columns
- `hs4`, `hs6`, `code9`: heading, subheading, Japan's 9-digit statistical code (6 HS digits + 3 Japanese).
- `path_ja`, `path_en`: the full chain of descriptions from the heading down to this row. Use these for embeddings: a leaf alone often just says "Other".
- `general`, `temporary`, `wto`, `gsp`, `ldc`: the page prints these once, at the level they apply from, so the script copies each one down to the codes beneath. `mfn_from_rows` names the row(s) it was copied from.
- `epa_*`, `us_trade_agreement`: printed on every 9-digit row; taken as they are.
- `unit1`, `unit2`: the quantity units the declaration must report (e.g. `NO` and `KG`).
- `other_laws`: codes for other laws that apply (e.g. `CR`, `IL`, `FD`).

## Caveats
- A WTO rate in brackets, e.g. `(無税)` or `(4.8%)`, is understood to mean the general or temporary rate is the same or lower and applies instead. **Verify** this before writing the duty rule.
- The notes PDFs are the HS2022 edition the index links to. The schedule itself is the 2026-12-03 edition.

## All chapters, by edition (added 2026-12-12)
Every chapter of an edition now lives in its own folder, so editions can be compared.

| Step | Command | Output |
|---|---|---|
| Download (polite: one page at a time, 1.5 s apart; resumable) | `python3 -I scripts/tariff_fetch.py 2026_12_03` | `raw/2026_12_03/{j,e}_NN.htm`, `index_*.htm`, `chapters.txt`, `fetch_log.json` (url, sha256) |
| Clean | `python3 -I scripts/tariff_build.py 2026_12_03` | `2026_12_03/tariff_rows.csv`, `codes.csv`, `manifest.json` (counts, checks, failures) |
| Compare editions | `python3 -I scripts/tariff_diff.py 2026_12_03/codes.csv <new>/codes.csv --approvals approvals.csv --out diff.json` | split / renumbered / removed / added / changed codes, and the saved approvals to re-check, each with a question and options |

`codes.csv` has one row per 9-digit code. Extra columns: `units` (unit I and II joined; many codes only use II, e.g. `KG`),
`variants` and `rate_variants`: a few codes are printed on two rows whose duty depends on the season (bananas, oranges, grapes);
they are merged into one code, each differing rate is shown with its period, e.g. `40% [1st April to 30th September] | 50% [1st October to 31st March]`,
and `rate_variants` keeps every row as JSON. The top-level `codes.csv` / `tariff_rows.csv` (chapters 73 and 85 only) are the earlier build and are kept for reference.
