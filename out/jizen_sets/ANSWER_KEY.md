# Jizen document sets: answer key

Fictional companies. FX ¥150.00/USD. Duty rates from `data/hs/codes.csv` (Japan tariff 2026-12-03).
Process **A before B**: Set B reuses Set A's bolt and nut wording, so once Set A is confirmed those lines turn green.

## SET-A: FOB invoice: freight and insurance are not in the value
FOB条件: 運賃・保険料が課税価格に入っていない  ·  invoice `INV-HL-2291`, FOB Shenzhen

| # | Line | Printed HS | Jizen should show | Expected code | Math | Duty rate | Taxable value | Added |
|---|---|---|---|---|---|---|---|---|
| 1 | Stainless hex bolt M6x20 | 7318.15 | **amber**: new wording: the model proposes, the broker confirms | 731815011 | ok | 2.8% (EPA 1.3%) | ¥141,977 | ¥6,977 |
| 2 | Stainless hex nut M6 | 7318.16 | **amber**: new wording: the model proposes, the broker confirms | 731816010 | ok | 2.8% (EPA 0%) | ¥56,791 | ¥2,791 |
| 3 | Stainless spring lock washer M6 | 7318.21 | **amber**: new wording: the model proposes, the broker confirms | 731821000 | ok | 2.8% (EPA 1.3%) | ¥28,395 | ¥1,395 |
| 4 | Steel screw M3x8, zinc plated | — | **amber**: new wording: the model proposes, the broker confirms; asks: Self-tapping (cuts its own thread) or a machine screw? | 731814000 or 731815090 | ok | 2.8% (EPA 1.3%) | ¥47,326 | ¥2,326 |
| 5 | USB-C cable 1m | 8544.42 | **green**: approved before: 8544.42 (佐藤 2026-07-10) | 854442091 or 854442010 | ok | 0% | ¥195,612 | ¥9,612 |

**Flags and the right answers:**
- `cif` → **added**: FOB invoice. Add ocean freight USD 145.00 and insurance ¥1,350 from the freight invoice. THC, D/O and clearance fees arise after arrival and are not added (verify THC).
- `supplier_new` → **none**: Dongguan Hengli is not in jizen/data/suppliers.json (first shipment). Nothing was paid outside the invoice.

**Money:** declared straight off the invoice the value is ¥447,000, giving consumption tax ¥44,700. The correct value is **¥470,101**, giving duty **¥7,685** and consumption tax **¥47,779**.
With a valid proof of origin the duty would be ¥2,830.

## SET-B: The supplier's code disagrees with your approved one, and an EPA rate is claimed with no proof of origin
仕入先の税番が承認済みの税番と違う／原産地証明なしでEPA税率を希望  ·  invoice `INV-HP-0954`, CIF Tokyo

| # | Line | Printed HS | Jizen should show | Expected code | Math | Duty rate | Taxable value | Added |
|---|---|---|---|---|---|---|---|---|
| 1 | Bluetooth module | 8542.31 | **amber**: supplier printed 8542.31, approved code is 8517.62 (田中 2026-10-11) | 851762090 | ok | 0% | ¥945,000 | ¥0 |
| 2 | Li-ion battery pack 3.7V 2000mAh | 8507.60 | **green**: approved before: 8507.60 (田中 2026-08-02) | 850760000 | ok | 0% | ¥442,500 | ¥0 |
| 3 | Stainless hex bolt M6x20 | 7318.15 | **green**: approved before: 7318.15 (broker in SET-A) | 731815011 | ok | 2.8% (EPA 0%) | ¥337,500 | ¥0 |
| 4 | Stainless hex nut M6 | 7318.16 | **green**: approved before: 7318.16 (broker in SET-A) | 731816010 | ok | 2.8% (EPA 0%) | ¥135,000 | ¥0 |

**Flags and the right answers:**
- `origin_proof (not built in Jizen yet)` → **hold EPA claim**: The invoice asks for the EPA/RCEP rate but no certificate of origin or origin declaration is in the set. Without it the WTO rate (2.8%) applies to the bolts and nuts.
- `supplier_new` → **none**: Haiphong Precision is not in jizen/data/suppliers.json. Nothing was paid outside the invoice.

**Money:** declared straight off the invoice the value is ¥1,860,000, giving consumption tax ¥186,000. The correct value is **¥1,860,000**, giving duty **¥13,230** and consumption tax **¥187,323**.
With a valid proof of origin the duty would be ¥0.

## SET-C: Arithmetic error, plus costs paid outside the invoice (mould and free parts)
計算誤り／インボイス外の支払い（金型代金・無償提供部品）  ·  invoice `INV-SB-0412`, CIF Tokyo

| # | Line | Printed HS | Jizen should show | Expected code | Math | Duty rate | Taxable value | Added |
|---|---|---|---|---|---|---|---|---|
| 1 | USB-C cable 1m | 8544.42 | **green**: approved before: 8544.42 (佐藤 2026-07-10) | 854442091 or 854442010 | ok | 0% | ¥2,172,000 | ¥1,800,000 |
| 2 | AC adapter 65W | 8504.40 | **red**: qty × unit price ≠ amount | 850440090 or 850440010 | **WRONG**: printed amount 8,700.00; 1,000 × 7.80 = 7,800.00 (digits transposed) | 0% | ¥1,490,000 | ¥320,000 |
| 3 | LED module 12V | 8539.51 | **green**: approved before: 8539.51 (佐藤 2026-09-18) | 853951000 | ok | 0% | ¥252,000 | ¥0 |

**Flags and the right answers:**
- `addon:mould` → **add**: Tooling invoice TL-0781 / PO-7781: USD 12,000 = ¥1,800,000 paid 2026-10-20, outside the invoice (MOF post-clearance audit case: mould costs).
- `addon:free_parts` → **add**: SHIP-1128: 2,000 PD controller ICs worth ¥320,000 sent free to the supplier for the AC adapters.

**Money:** declared straight off the invoice the value is ¥1,929,000, giving consumption tax ¥192,900. The correct value is **¥3,914,000**, giving duty **¥0** and consumption tax **¥391,400**.

_Estimates: customs rounding is ignored (value to ¥1,000, tax to ¥100). Verify that Tokyo THC stays out of the value, and how a mould is split across shipments._
