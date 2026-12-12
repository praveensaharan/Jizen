# Jizen (事前): pitch kit

## One line
"Customs audits found 72.3% of audited importers under-declared last year, and 84% of those errors were made when a correct invoice became a wrong declaration. Jizen is the audit before the audit: it checks every declaration the way customs will, and it remembers what each 通関士 approved."

## Numbers (all checked on the original pages)
| Number | Source |
|---|---|
| 3,657 importers audited; **72.3%** had under-declarations; **¥12.7bn** back tax and penalties (year to June 2026) | MOF 輸入事後調査, published 2026-11-11 |
| **84.0%** of errors: 「インボイスは正しいが申告に誤りがあるもの」; 15.9% invoice wrong | same, 別添2 図解 |
| Top items: electrical 30.4%, medical 15.7%, optical 10.8% | same |
| Import permits **≈190M in 2024 (+35%)**; ~90% small parcels | MOF 少額輸入貨物 WG, 2025-06-12 |
| Volume **6x since 2016**; broker revenue **flat for 20 years**; 通関士 **8,372** (2026) | 日本通関業連合会 deck (MLIT 検討会); Japan Customs |

## Submission paragraph (sponsors)
> Jizen helps a licensed customs broker (通関士) check an import declaration before customs does. **Nebius Token Factory** runs two independent vision readers (Qwen3.8-27B and Nemotron-3.5-Super-VL) on a phone photo of the invoice; any disagreement becomes a question, never a silent error. Qwen3-Embedding-8B embeds all 5,613 HS2022 subheadings, and gpt-oss-120b proposes a code with the one fact the broker must confirm. **Neo4j** is the source of truth: the HS tree (section › chapter › heading › subheading) with a native vector index, each importer's approved classifications with who approved them and when, and money the importer paid a supplier outside the invoice (moulds, free parts). A line is green only when it matches this importer's own approved history and both readers agree; model picks are never green. Every answer is written back to the graph, so the next invoice with the same words is green.

## 2-minute table demo
Before the judges arrive: `./reset_demo.sh`, restart the server, open the laptop on **`/app`** (the review screen; `/` is the home page), phone on `/upload`. Run 動作確認 / System check on the home page once.
1. **(15 s) The problem.** "Last month, Japan's Ministry of Finance published this: 72% of audited importers under-declared, ¥12.7bn collected. 84% of the errors weren't on the invoice. They were made when someone typed the declaration."
2. **(15 s)** Hand the judge **INV-HC-1207** (Kirari Zakka). "You're the supplier. Add any product you like on the blank line: description, quantity, price, amount."
3. **(25 s)** Photo with the phone. It appears on the laptop in about 10 s.
   - Printed lines: green. "Kirari has imported these before. 田中-san approved 6912.00 in August, and both AIs read the same numbers."
   - The judge's line: amber, with the expert question (e.g. "porcelain or other ceramic?").
   - The FOB flag: "Japan values on CIF; freight and insurance added?"
4. **(15 s)** The judge taps the answer and Confirm. Toast: 「学習: きらり雑貨「…」= 6912.00 (承認 田中)」.
5. **(15 s)** "Next week, same supplier." Photo of **INV-HC-1214** with the same words on the blank line: all green. Show the Graph tab: the new edge, labelled with who approved it.
6. **(25 s) The 84%.** Open **INV-SB-0388** (Minami Denshi, electronics, the #1 audit category). Lines are green, but: "Minami paid this supplier ¥1.8M for a mould in October, outside the invoice. That is exactly MOF's 事例4." Also: the supplier printed 9405.42 for the LED module, but Minami's approved code is 8539.51.
7. **(10 s)** "Every answer has a name and a date, ready for the day customs audits you."

## 3-minute live (if top 5)
Problem (20 s, the MOF numbers) → live photo + question + confirm (60 s) → same words next shipment, green + graph (30 s) → the mould cost flag (30 s) → who pays + why us (30 s) → sponsors (10 s).

## What if we remove a part? (measured, 6 demo invoices, 24 lines, synthetic)
| Removed | Passed without a question | Questions | Wrong but passed | Left undeclared |
|---|---|---|---|---|
| Nothing (full Jizen) | 16 | 18 | **0** | ¥0 |
| The approval memory (Neo4j) | 0 | 34 | 0 | ¥0 |
| The second reader | 0 | 34 | 0 | ¥0 |
| The outside-invoice check (graph) | 16 | 14 | 0 | **¥4,240,000** |
| Everything, copy the supplier's HS code | 24 | 0 | **6** | ¥4,240,000 |
| The human, let the AI decide | 24 | 0 | **8 of 24** | ¥4,240,000 |
Say it as: "The AI alone was wrong on 8 of 24 lines. With the graph and the two readers, nothing wrong got through, and the broker answered only the new items."

## Global: same rules, different basis (research 2026-12-12; sources in ideas/.../evidence/H_jizen_global.md)
- **Same rule everywhere:** every WTO member applies the Customs Valuation Agreement; Art. 8 makes moulds, parts supplied free and royalties part of the customs value (US 19 U.S.C. §1401a, EU UCC Art. 71, UK HMRC Method 1, India CVR 2007 Rule 10). 212 countries and economies use the HS.
- **US (next market):** CBP FY2025: 465 audits, **$235.5M** collected (FY2024 $117.7M), 2,432 trade penalties; **14,454** licensed brokers; duties $88.1bn → **$216.7bn**. Assist cases: Echelon Fitness **$2.1M** (Apr 2026), Alexis LLC ~**$7.6M** (2024), both for components they supplied and didn't declare (law-firm / trade-press sources).
- **UK:** 84.6M customs declarations in 2024; 74.3% of imports filed by third parties.
- **What changes per country (built: country switch):** CIF (JP, EU, UK, KR, IN: add freight) vs FOB (US: deduct freight); national digits (JP 9, US 10, EU 8/10, IN 8); law cited on each flag; filing system (NACCS, ACE/ABI, CDS, UNI-PASS, ICEGATE).
- **US go-to-market:** sell to licensed brokers who stay in the loop (CBP ruling HQ H350722, 2026-01-16).
- **Competitors abroad** (Digicust, Zonos, Amari AI, Gaia Dynamics, Descartes, Avalara…): none publicly claims an Art. 8 (assist/royalty) check.
- Demo line: switch to **US**, run SET-C (a CIF invoice) → "deduct international freight and insurance", and the mould flag cites 19 U.S.C. §1401a.

## Individual or enterprise
- **Individual** (one broker, or a small importer filing itself): open the URL, photograph the invoice. Memory grows as you work. CSV/JSON export.
- **Enterprise** (broker firm or import team): shared memory across brokers (佐藤's approval turns 田中's next declaration green), audit log of who approved what and when, per-client memory and outside-invoice payments, API/JSON/entry CSV for broker software or an ERP. Next: two-step approval (preparer → 通関士), SSO and roles, Japan-region or on-prem, direct NACCS.

## Who pays / why us (expect this question)
- **Pays:** importers (they pay the back tax and penalties: ¥12.7bn last year, concentrated in electronics, medical, optical) and large brokers. Small brokers are squeezed (their own association says so), so the pitch is productivity: 6x the volume with the same people.
- **Competitors:** NEC (AI税番判定サポート, 関税計算書システム) and Shippio Clear read invoices and suggest HS codes. "They make the typing faster. Jizen checks what customs actually finds in audits: costs paid outside the invoice, codes that contradict your own past approvals, and lines where two AIs disagree. And it records who approved what."
- **Global:** the first 6 HS digits are the same in every country; only the valuation rules around them change.
- **The engine is general:** the same read-twice, ask-don't-guess, learn-with-provenance engine first ran on wholesaler FAX orders (Itsumono).

## Honest limits (say them if asked)
- Japan's 9-digit national codes and duty rates are not included (6-digit HS only); the exchange rate is a fixed demo rate.
- Data is synthetic and the companies are fictional; the HS nomenclature is the public WCO list.
- It suggests and checks; the 通関士 decides.
