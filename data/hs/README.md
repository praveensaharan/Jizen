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
