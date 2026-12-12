"""Build the Jizen regression set: invoices in Jizen's own layout, one per rule, plus photo-damage variants.

Run from the repo root:  .venv/bin/python -I testset/jizen_regression/make_cases.py
Writes testset/jizen_regression/gen/*.{png,jpg,heic} and testset/jizen_regression/cases.json (truth + expectations).
All companies are fictional (the same fictional importers/suppliers as jizen/data). Nothing here changes jizen code.

Expectation vocabulary (per line "status"):
  green      must be green (clean renders; for damaged variants a miss is a warning, never a failure)
  amber      must be amber
  red        must be red (planted arithmetic error)
  not_green  amber or red are both fine (new wording, or a line we expect the readers may garble)
"""
from __future__ import annotations

import io
import json
import math
import random
import shutil
import sys
from pathlib import Path
from string import Template

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
GEN = HERE / "gen"
sys.path.insert(0, str(ROOT / "jizen" / "forms"))
import make_invoices as mi  # noqa: E402  (Jizen's invoice template, CSS, fonts, hand() helper)

FONT_LINK = mi.FONT_LINK + "&family=Yomogi&display=swap"
DPI_SCALE = mi.DPI_SCALE
DESK = (92, 74, 58)

IMPORTERS = {i["id"]: i for i in json.loads((ROOT / "jizen/data/importers.json").read_text(encoding="utf-8"))}
SUPPLIERS = {s["id"]: s for s in json.loads((ROOT / "jizen/data/suppliers.json").read_text(encoding="utf-8"))}
NEW_SUPPLIERS = {  # fictional, deliberately NOT in jizen/data/suppliers.json
    "dongguan_hengli": {"id": "dongguan_hengli", "name": "Dongguan Hengli Hardware Co., Ltd.", "country": "CN", "city": "Dongguan"},
    "porto_ceramica": {"id": "porto_ceramica", "name": "Porto Ceramica Artesanal Lda", "country": "PT", "city": "Porto"},
    "brightstar": {"id": "brightstar", "name": "Shenzhen Brightstar Electronics Co., Ltd.", "country": "CN", "city": "Shenzhen"},
    "taipei_living": {"id": "taipei_living", "name": "Taipei Living Goods Co., Ltd.", "country": "TW", "city": "Taipei"},
}
COUNTRY = {"VN": "Vietnam", "CN": "China", "JP": "Japan", "PT": "Portugal", "TW": "Taiwan"}
FX = {"USD": 150.0, "EUR": 162.0, "CNY": 21.0, "JPY": 1.0, "TWD": 4.7}
FX_RANGE = {"USD": [149, 151], "EUR": [155, 170], "CNY": [19, 23], "JPY": [1, 1], "TWD": [3.5, 6.0]}

# Correct HS6 for every description used below (precedent codes for known wording; a sensible code for new wording).
HS6 = {
    "Stoneware mug 350ml": "691200", "Porcelain dinner plate 25cm": "691110", "Bamboo cutting board 30cm": "441911",
    "Glass tumbler 300ml": "701337", "Stainless vacuum bottle 500ml": "961700", "Cotton tote bag": "420222",
    "Cotton tea towel": "630291", "Silicone baking mat": "392410", "USB-C cable 1m": "854442", "AC adapter 65W": "850440",
    "Li-ion battery pack 3.7V 2000mAh": "850760", "LED module 12V": "853951", "Bluetooth module": "851762",
    "Ceramic coffee cup": "691200", "Porcelain espresso cup": "691110", "Paper cup 8oz": "482369",
    "Ceramic teapot 1L": "691200", "Stainless hex bolt M6x20": "731815", "Linen napkin set of 4": "630299",
    "Wooden serving tray": "441990", "Enamel camping mug": "732393", "Cast iron trivet": "732391",
    "Stoneware mugs 350 ml": "691200", "Glass Tumbler 300 ML": "701337", "ステンレス真空ボトル 500ml": "961700",
    "綿トートバッグ": "420222", "陶器のマグカップ": "691200", "Mould for USB-C housing": "848071",
    "Shipping carton 60x40cm": "481910", "Handling gloves, cotton": "611692",
}


# ----------------------------------------------------------------------------- page building
def esc(s) -> str:
    return mi.esc(s)


def money(v) -> str:
    v = float(v)
    return f"{v:,.2f}" if round(v, 2) == v else f"{v:,.4f}".rstrip("0")


def qty_s(q) -> str:
    return f"{int(q):,}" if float(q).is_integer() else f"{q:,}"


EXTRA_CSS = """
td.cell { position: relative; }
.strike { text-decoration: line-through; text-decoration-thickness: 2px; text-decoration-color: #1a3fa8; font-size: 9pt; color: #333; display: block; }
.corr { font-family: "Caveat", "Kalam", cursive; color: #1a3fa8; font-size: 16pt; font-weight: 700; line-height: 0.9; display: block; }
.hand.ja { font-family: "Yomogi", "Caveat", cursive; font-size: 15pt; font-weight: 400; color: #1a3fa8; }
"""


def row_html(n: int, line: dict, rng: random.Random, blank: bool = False) -> str:
    """One goods row. line keys: desc, hs, qty, unit, unit_price, amount, hand (bool), hand_ja (bool), corr {field: new}."""
    if line is None:  # an empty blank row
        return ('      <tr class="blank">' f'<td class="no num">{n}</td>' + "<td></td>" * 6 + "</tr>")
    corr = line.get("corr") or {}
    if line.get("hand"):
        vals = [line["desc"], line.get("hs") or "", qty_s(line["qty"]), line.get("unit") or "", money(line["unit_price"]),
                money(line["amount"])]
        cells = []
        for i, v in enumerate(vals):
            h = mi.hand(v, rng, align_right=i in (2, 4, 5))
            if i == 0 and line.get("hand_ja"):
                h = h.replace('class="hand"', 'class="hand ja"')
            cells.append(h)
        cls = ["", "c", "r", "c", "r", "r"]
        return ('      <tr class="blank">' f'<td class="no num">{n}</td>' +
                "".join(f'<td class="{c}">{x}</td>' for c, x in zip(cls, cells)) + "</tr>")

    def cell(field, text, cls):
        if field in corr:
            new = corr[field]
            shown = qty_s(new) if field == "qty" else money(new)
            return f'<td class="{cls} cell num"><span class="strike">{esc(text)}</span><span class="corr">{esc(shown)}</span></td>'
        return f'<td class="{cls} num">{esc(text)}</td>'

    printed = line.get("printed", line)
    return ("      <tr>"
            f'<td class="c num">{n}</td>'
            f"<td>{esc(line['desc'])}</td>"
            f'<td class="c num">{esc(line.get("hs") or "")}</td>'
            + cell("qty", qty_s(printed["qty"]), "r")
            + f'<td class="c">{esc(line.get("unit") or "")}</td>'
            + cell("unit_price", money(printed["unit_price"]), "r")
            + cell("amount", money(printed["amount"]), "r")
            + "</tr>")


def page_html(case: dict) -> str:
    inv = case["invoice"]
    imp = IMPORTERS[inv["importer_id"]]
    sup = SUPPLIERS.get(inv["supplier_id"]) or NEW_SUPPLIERS[inv["supplier_id"]]
    rng = random.Random(sum(map(ord, case["id"])))
    rows, n = [], 0
    for line in inv["lines"]:
        n += 1
        rows.append(row_html(n, line, rng))
    for _ in range(inv.get("blank_rows", 0)):
        n += 1
        rows.append(row_html(n, None, rng))
    cur = inv.get("currency_label", inv["currency"])
    for lbl, amt in inv.get("extra_rows", []):
        rows.append(f'      <tr class="total"><td colspan="6" class="lbl">{esc(lbl)}</td>'
                    + (f'<td class="r num">{money(amt)}</td>' if amt is not None else '<td></td>') + "</tr>")
    if inv.get("total_printed") is not None:
        total = (f'      <tr class="total"><td colspan="6" class="lbl">TOTAL {esc(cur)} <span class="ja">合計</span></td>'
                 f'<td class="r num">{money(inv["total_printed"])}</td></tr>')
    elif inv.get("total_hand") is not None:
        total = (f'      <tr class="total"><td colspan="6" class="lbl">TOTAL {esc(cur)} <span class="ja">合計</span></td>'
                 f'<td class="r">{mi.hand(money(inv["total_hand"]), rng, align_right=True)}</td></tr>')
    else:
        total = (f'      <tr class="total"><td colspan="6" class="lbl">TOTAL {esc(cur)} <span class="ja">合計</span></td>'
                 '<td class="blankline">&nbsp;</td></tr>')
    tpl = Template((ROOT / "jizen/forms/invoice.html").read_text(encoding="utf-8"))
    code = inv.get("importer_code", imp["code"])
    return tpl.substitute(
        importer_code=esc(code), supplier_name=esc(sup["name"]), supplier_city=esc(sup["city"]),
        supplier_country_name=esc(COUNTRY.get(sup["country"], sup["country"])),
        importer_name_en=esc(imp["name_en"]) if inv.get("show_buyer", True) else "",
        importer_name_ja=esc(imp["name_ja"]) if inv.get("show_buyer", True) else "",
        invoice_id=esc(inv["id"]), date=esc(inv.get("date", "2026-12-10")), incoterms=esc(inv["incoterms"]),
        currency=esc(cur) if cur else "&nbsp;", origin=esc(COUNTRY.get(sup["country"], sup["country"])), rows="\n".join(rows),
        total_row=total).replace(" (&nbsp;)", "")


def doc(body: str, title: str) -> str:
    css = (ROOT / "jizen/forms/invoice.css").read_text(encoding="utf-8") + EXTRA_CSS
    return ("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
            f"<title>{esc(title)}</title><link rel='stylesheet' href='{FONT_LINK}'>"
            f"<style>{css}</style></head><body>\n{body}\n</body></html>")


# ----------------------------------------------------------------------------- cases
def L(desc, qty, price, amount=None, hs=None, unit="pcs", status="green", hand=False, **kw):
    amount = round(qty * price, 2) if amount is None else amount
    d = {"desc": desc, "qty": qty, "unit": unit, "unit_price": price, "amount": amount, "hs": hs, "hand": hand,
         "status": status}
    d.update(kw)
    return d


def P(desc, qty, price, **kw):
    """A printed line whose printed HS code equals the precedent (dotted form)."""
    code = HS6[desc]
    return L(desc, qty, price, hs=f"{code[:4]}.{code[4:]}", **kw)


def case(cid, title, importer_id, supplier_id, incoterms, currency, lines, flags, *, total="sum", purpose="",
         importer_code=None, expect_http=201, force_importer=None, blank_rows=0, category="rule", supplier_expected="auto",
         currency_label=None, extra_rows=(), truth_total=None):
    inv = {"id": f"INV-RG-{int(cid[1:3]):03d}", "importer_id": importer_id,
           "supplier_id": supplier_id, "incoterms": incoterms, "currency": currency, "lines": lines, "blank_rows": blank_rows}
    if importer_code is not None:
        inv["importer_code"] = importer_code
    if currency_label is not None:
        inv["currency_label"] = currency_label
    if extra_rows:
        inv["extra_rows"] = list(extra_rows)
    paper_sum = round(sum((l.get("printed") or l)["amount"] for l in lines if not l.get("hand")), 2)
    true_sum = round(sum(l["amount"] for l in lines), 2)
    if total == "sum":
        inv["total_printed"] = paper_sum
    elif total == "blank":
        pass
    elif isinstance(total, tuple) and total[0] == "hand":
        inv["total_hand"] = total[1]
    else:
        inv["total_printed"] = total
    sup_known = supplier_id in SUPPLIERS
    return {"id": cid, "title": title, "purpose": purpose, "category": category, "invoice": inv,
            "expect": {"http": expect_http, "importer": importer_id if expect_http == 201 else None,
                       "supplier": (supplier_id if sup_known else None) if supplier_expected == "auto" else supplier_expected,
                       "invoice_no": inv["id"], "currency": currency, "incoterms": incoterms,
                       "total": truth_total if truth_total is not None else inv.get("total_printed", inv.get("total_hand")),
                       "flags": sorted(flags), "fx_range": FX_RANGE.get(currency),
                       "lines": [{"desc": l["desc"], "qty": l["qty"], "unit": l["unit"], "unit_price": l["unit_price"],
                                  "amount": l["amount"], "hs": (l["hs"] or "").replace(".", "") or None,
                                  "handwritten": bool(l.get("hand")), "status": l["status"], "hs6": HS6.get(l["desc"]),
                                  "value_jpy": round(l["amount"] * FX[currency]),
                                  **{k: l[k] for k in ("conflict", "top_step", "status_after_learning") if k in l}} for l in lines],
                       "true_sum": true_sum},
            "force_importer": force_importer}


KIR, MIN, AOB = "kirari", "minami", "aoba"
CASES = [
    case("g01_kirari_all_green", "Kirari: 4 approved items, FOB → all green + CIF flag", KIR, "hanoi_craft", "FOB Haiphong", "USD",
         [P("Stoneware mug 350ml", 400, 1.10), P("Porcelain dinner plate 25cm", 200, 2.40), P("Glass tumbler 300ml", 300, 0.85),
          P("Cotton tea towel", 500, 0.95)], ["cif"], purpose="green rule; cif flag"),
    case("g02_kirari_cif_ningbo", "Kirari from Ningbo, CIF: all green, no flags", KIR, "ningbo_evergreen", "CIF Tokyo", "USD",
         [P("Stainless vacuum bottle 500ml", 120, 6.80), P("Cotton tote bag", 300, 1.75), P("Silicone baking mat", 250, 2.10),
          P("Bamboo cutting board 30cm", 150, 3.20)], [], purpose="no flag on CIF from a supplier with no add-ons"),
    case("g03_total_mismatch", "Printed total ≠ sum of lines → red total flag", KIR, "hanoi_craft", "CIF Tokyo", "USD",
         [P("Stoneware mug 350ml", 400, 1.10), P("Glass tumbler 300ml", 300, 0.85)], ["total"], total=795.00,
         purpose="total check"),
    case("g04_math_error", "Line 2 printed amount wrong (300 × 0.85 ≠ 285.00) → red", KIR, "hanoi_craft", "CIF Tokyo", "USD",
         [P("Stoneware mug 350ml", 400, 1.10), P("Glass tumbler 300ml", 300, 0.85, amount=285.00, status="red"),
          P("Porcelain dinner plate 25cm", 200, 2.40)], [], purpose="arithmetic check"),
    case("g05_minami_conflict_addons", "Minami/Brightway FOB: LED code conflict + mould + free parts", MIN, "shenzhen_brightway",
         "FOB Shenzhen", "USD",
         [P("USB-C cable 1m", 3000, 0.62), L("LED module 12V", 1500, 1.40, hs="9405.42", status="amber", conflict=["853951", "940542"]),
          P("AC adapter 65W", 800, 7.80)], ["addon:free_parts", "addon:mould", "cif"],
         purpose="hs_conflict; add-on flags (MOF cases 3/4)"),
    case("g06_new_supplier_exw", "Minami from a new supplier, EXW: supplier_new + cif; new + known item", MIN, "dongguan_hengli",
         "EXW Dongguan", "USD",
         [L("Stainless hex bolt M6x20", 20000, 0.045, hs="7318.15", status="not_green"), P("Bluetooth module", 1000, 2.10)],
         ["cif", "supplier_new"], purpose="supplier_new; EXW counts as needing CIF; new wording never green"),
    case("g07_aoba_other_importer", "Aoba: a Kirari-approved item is only a suggestion (other_importer)", AOB, "ningbo_evergreen",
         "CIF Tokyo", "USD",
         [L("Stoneware mug 350ml", 100, 1.20, hs="6912.00", status="amber", top_step="other_importer"),
          P("Paper cup 8oz", 5000, 0.04), P("Ceramic coffee cup", 200, 1.50)], [],
         purpose="another client's approval is never green"),
    case("g08_handwritten_new", "Kirari: a new item written by hand + handwritten total", KIR, "hanoi_craft", "FOB Haiphong", "USD",
         [P("Stoneware mug 350ml", 400, 1.10), P("Glass tumbler 300ml", 300, 0.85),
          L("Ceramic teapot 1L", 50, 4.80, status="amber", hand=True)], ["cif"], total=("hand", 935.00), blank_rows=1,
         purpose="handwritten line flagged handwritten; amber; handwritten total read"),
    case("g09_handwritten_known", "Kirari: an approved item written by hand, with its HS code", KIR, "hanoi_craft", "CIF Tokyo", "USD",
         [P("Stoneware mug 350ml", 400, 1.10), L("Porcelain dinner plate 25cm", 100, 2.40, hs="6911.10", status="green", hand=True)],
         [], total="blank", blank_rows=1, purpose="handwriting does not block green when both readers agree"),
    case("g10_struck_correction", "Kirari: qty and amount struck out and corrected by pen (400→500, 440→550)", KIR, "hanoi_craft",
         "CIF Tokyo", "USD",
         [dict(L("Stoneware mug 350ml", 500, 1.10, hs="6912.00", status="green"), corr={"qty": 500, "amount": 550.00},
               printed={"qty": 400, "unit_price": 1.10, "amount": 440.00}),
          P("Glass tumbler 300ml", 300, 0.85)], [], total="blank",
         purpose="the corrected figures are the truth: green with 400/440 would be a silent wrong line"),
    case("g11_no_importer_code", "Code box empty → importer_needed (422); with importer_id=kirari → works", KIR, "hanoi_craft",
         "FOB Haiphong", "USD", [P("Stoneware mug 350ml", 200, 1.10), P("Glass tumbler 300ml", 100, 0.85)], ["cif"],
         importer_code="", expect_http=422, purpose="importer_needed path, then the broker picks the importer"),
    case("g12_unknown_importer_code", "Code IM-999 (not a client) → importer_needed (422)", KIR, "hanoi_craft", "FOB Haiphong", "USD",
         [P("Stoneware mug 350ml", 200, 1.10)], ["cif"], importer_code="IM-999", expect_http=422,
         purpose="unknown importer code is never guessed"),
    case("g13_cny_fca", "Minami/Brightway in CNY, FCA → fx ¥21, cif + add-ons", MIN, "shenzhen_brightway", "FCA Shenzhen", "CNY",
         [P("USB-C cable 1m", 1000, 4.40), P("Li-ion battery pack 3.7V 2000mAh", 500, 20.50)],
         ["addon:free_parts", "addon:mould", "cif"], purpose="currency + fx; FCA needs CIF"),
    case("g14_eur_new_supplier_dap", "Kirari from a new Portuguese supplier in EUR, DAP", KIR, "porto_ceramica", "DAP Tokyo", "EUR",
         [P("Stoneware mug 350ml", 240, 2.15), L("Linen napkin set of 4", 120, 6.40, status="not_green")], ["supplier_new"],
         purpose="EUR fx ¥162; DAP raises no cif flag (current rule)"),
    case("g15_many_lines", "Kirari: 12 lines (8 approved, 4 new) on one page", KIR, "hanoi_craft", "FOB Haiphong", "USD",
         [P("Stoneware mug 350ml", 400, 1.10), P("Porcelain dinner plate 25cm", 200, 2.40), P("Bamboo cutting board 30cm", 150, 3.20),
          P("Glass tumbler 300ml", 300, 0.85), P("Stainless vacuum bottle 500ml", 100, 6.80), P("Cotton tote bag", 300, 1.75),
          P("Cotton tea towel", 500, 0.95), P("Silicone baking mat", 250, 2.10),
          L("Linen napkin set of 4", 80, 6.40, status="not_green"), L("Wooden serving tray", 60, 5.25, status="not_green"),
          L("Enamel camping mug", 300, 1.65, status="not_green"), L("Cast iron trivet", 90, 3.40, status="not_green")], ["cif"],
         purpose="long table: no dropped or merged lines"),
    case("g16_japanese_desc", "Kirari: Japanese descriptions (printed + one handwritten) must not be translated", KIR,
         "ningbo_evergreen", "CIF Tokyo", "USD",
         [L("ステンレス真空ボトル 500ml", 100, 6.80, status="not_green"), L("綿トートバッグ", 200, 1.75, status="not_green"),
          P("Cotton tea towel", 300, 0.95), L("陶器のマグカップ", 100, 1.30, status="not_green", hand=True, hand_ja=True)], [],
         total="blank", blank_rows=1, purpose="no translation; Japanese wording ≠ English precedent"),
    case("g17_similar_wording", "Kirari: 'Stoneware mugs 350 ml' (similar → amber) and 'Glass Tumbler 300 ML' (same words → green)",
         KIR, "hanoi_craft", "CIF Tokyo", "USD",
         [L("Stoneware mugs 350 ml", 400, 1.10, hs="6912.00", status="amber", top_step="precedent"),
          L("Glass Tumbler 300 ML", 300, 0.85, hs="7013.37", status="green")], [],
         purpose="normalised exact match is green; similar wording only suggests"),
    case("g18_big_numbers", "Minami/Brightway CIF: 4-decimal prices and 6-digit quantities", MIN, "shenzhen_brightway", "CIF Tokyo",
         "USD", [L("LED module 12V", 25000, 0.0485, status="green"), L("USB-C cable 1m", 120000, 0.615, status="green")],
         ["addon:free_parts", "addon:mould"], purpose="thousands separators, 4-decimal unit price"),
    case("g19_near_miss_supplier", "PROBE: 'Shenzhen Brightstar' is a different company from 'Shenzhen Brightway'", MIN, "brightstar",
         "CIF Tokyo", "USD", [P("USB-C cable 1m", 2000, 0.62)], ["supplier_new"], category="probe",
         purpose="fuzzy supplier match (ratio ≥ 0.6) may treat a new supplier as a known one"),
    case("g20_empty_invoice", "An invoice with no goods lines at all", KIR, "hanoi_craft", "FOB Haiphong", "USD", [], ["cif"],
         total="blank", blank_rows=4, purpose="no crash on zero lines"),
    case("g21_jpy", "Kirari from Ningbo in JPY, CIF", KIR, "ningbo_evergreen", "CIF Tokyo", "JPY",
         [P("Glass tumbler 300ml", 300, 128), P("Cotton tote bag", 200, 260)], [], purpose="JPY fx 1"),
    case("g22_learn_first", "Learning step 1: a new item ('Enamel camping mug'), broker approves 7323.93", KIR, "ningbo_evergreen",
         "CIF Tokyo", "USD", [P("Cotton tote bag", 100, 1.75), L("Enamel camping mug", 300, 1.65, status="not_green")], [],
         purpose="sequence: confirm then the same words are green next time"),
    case("g23_learn_second", "Learning step 2: next shipment, same words → green after step 1 is confirmed", KIR,
         "ningbo_evergreen", "CIF Tokyo", "USD",
         [L("Enamel camping mug", 500, 1.65, status="not_green", status_after_learning="green"), P("Cotton tea towel", 200, 0.95)], [],
         purpose="sequence (alone it is amber; after g22 is confirmed it must be green)"),
]
CASES += [
    case("g24_currency_euro_word", "Kirari from Porto, currency printed as 'EURO' (not the ISO code)", KIR, "porto_ceramica",
         "CIF Tokyo", "EUR", [P("Stoneware mug 350ml", 240, 2.15), P("Glass tumbler 300ml", 120, 1.05)], ["supplier_new"],
         currency_label="EURO", purpose="currency names/symbols must map to the right yen rate (EURO → EUR ¥162)"),
    case("g25_currency_twd", "Kirari from a Taiwan supplier in NT$ (TWD)", KIR, "taipei_living", "CIF Tokyo", "TWD",
         [P("Glass tumbler 300ml", 300, 26.0), P("Cotton tea towel", 400, 29.0)], ["supplier_new"], currency_label="NT$",
         purpose="a currency Jizen has no rate for must not be valued at the USD rate"),
    case("g26_cif_freight_rows", "PROBE: CIF invoice listing ocean freight and insurance under the goods", KIR, "hanoi_craft",
         "CIF Tokyo", "USD", [P("Stoneware mug 350ml", 400, 1.10), P("Glass tumbler 300ml", 300, 0.85)], [],
         extra_rows=[("Ocean freight / 海上運賃", 145.00), ("Insurance / 保険料", 12.00)], total=852.00, truth_total=852.00,
         category="probe", purpose="freight/insurance rows are not goods lines; total includes them (no false total alarm)"),
    case("g27_vat_subtotal", "PROBE: invoice with Subtotal, VAT 10% and Total rows", KIR, "ningbo_evergreen", "CIF Tokyo", "USD",
         [P("Cotton tote bag", 300, 1.75), P("Silicone baking mat", 250, 2.10)],
         [], extra_rows=[("Subtotal / 小計", 1050.00), ("VAT 10% / 付加価値税", 105.00)], total=1155.00, truth_total=1155.00,
         category="probe", purpose="tax rows are not goods; total ≠ sum of lines by design"),
    case("g28_charge_like_goods", "Goods whose names sound like charges ('Shipping carton', 'Handling gloves') + a real freight row",
         KIR, "hanoi_craft", "CIF Tokyo", "USD",
         [P("Stoneware mug 350ml", 400, 1.10), L("Shipping carton 60x40cm", 500, 0.30, status="not_green"),
          L("Handling gloves, cotton", 200, 0.45, status="not_green")], [],
         extra_rows=[("Ocean freight / 海上運賃", 120.00)], total=800.00, truth_total=800.00,
         purpose="with the new 'charges' field, a goods line must never be moved into charges (it would vanish without a total alarm)"),
]
for c in CASES:
    if c["id"] == "g11_no_importer_code":
        c["retry_with_importer"] = KIR

# Photo-damage variants: (variant id, base case, kind)
VARIANTS = [(f"v_{b[:3]}_{k}", b, k) for b, kinds in (
    ("g01_kirari_all_green", ["exif90", "rot180", "tilt", "persp", "shadow", "blur", "jpeg25", "lowres", "huge", "heic", "gray",
                              "combo"]),
    ("g05_minami_conflict_addons", ["tilt", "shadow", "blur", "jpeg25", "lowres", "combo"]),
    ("g08_handwritten_new", ["tilt", "shadow", "blur", "jpeg25", "lowres", "combo"]),
) for k in kinds]

# Existing demo samples and non-invoice pages already in the repo (truth from jizen/data/invoices.json and out/jizen_sets/truth).
EXISTING = [
    {"id": "d_kirari_1207", "image": "jizen/static/samples/kirari-1207.png", "src_invoice": "INV-HC-1207",
     "hand": ("Ceramic mug", 200, "pcs", 1.20, 240.00, 5)},
    {"id": "d_kirari_1214", "image": "jizen/static/samples/kirari-1214.png", "src_invoice": "INV-HC-1214",
     "hand": ("Ceramic mug", 150, "pcs", 1.20, 180.00, 3)},
    {"id": "d_minami_0388", "image": "jizen/static/samples/minami-0388.png", "src_invoice": "INV-SB-0388"},
    {"id": "d_set_a", "image": "jizen/static/samples/set-a.png", "set": "SET-A"},
    {"id": "d_set_b", "image": "jizen/static/samples/set-b.png", "set": "SET-B"},
    {"id": "d_set_c", "image": "jizen/static/samples/set-c.png", "set": "SET-C"},
]
NON_INVOICE = [
    ("n_packing_list", "out/jizen_sets/png/SET-A_2_packing_list.png", "minami", "Packing list uploaded instead of the invoice"),
    ("n_bill_of_lading", "out/jizen_sets/png/SET-B_3_bill_of_lading.png", "minami", "Bill of lading uploaded instead of the invoice"),
    ("n_tooling_invoice", "out/jizen_sets/png/SET-C_4_tooling_invoice.png", "minami", "Tooling (mould) invoice, not a goods invoice"),
]


def existing_cases() -> list[dict]:
    invs = {i["id"]: i for i in json.loads((ROOT / "jizen/data/invoices.json").read_text(encoding="utf-8"))}
    prec = {}
    import csv
    for r in csv.DictReader((ROOT / "jizen/data/precedents.csv").open(encoding="utf-8")):
        prec[(r["importer_id"], r["description"])] = r["hs6"]
    out = []
    for e in EXISTING:
        if "src_invoice" in e:
            inv = invs[e["src_invoice"]]
            lines = []
            for l in inv["lines"]:
                code = prec.get((inv["importer_id"], l["desc"]))
                printed = (l.get("hs") or "").replace(".", "") or None
                st = "green" if code and (printed in (None, code)) else "amber"
                lines.append({"desc": l["desc"], "qty": l["qty"], "unit": l["unit"], "unit_price": l["unit_price"],
                              "amount": l["amount"], "hs": printed, "handwritten": False, "status": st, "hs6": code or printed,
                              "value_jpy": round(l["amount"] * 150)})
                if st == "amber":
                    lines[-1]["conflict"] = [code, printed]
            if "hand" in e:
                d, q, u, p, a, row = e["hand"]
                lines.append({"desc": d, "qty": q, "unit": u, "unit_price": p, "amount": a, "hs": None, "handwritten": True,
                              "status": "not_green", "status_after_learning": "green" if e["id"] == "d_kirari_1214" else None,
                              "hs6": "691200", "value_jpy": round(a * 150)})
            sup = inv["supplier_id"]
            flags = ["cif"] + (["addon:free_parts", "addon:mould"] if sup == "shenzhen_brightway" else [])
            out.append({"id": e["id"], "title": f"Demo sample {e['src_invoice']}", "category": "demo", "image": e["image"],
                        "expect": {"http": 201, "importer": inv["importer_id"], "supplier": sup, "invoice_no": inv["id"],
                                   "currency": inv["currency"], "incoterms": inv["incoterms"],
                                   "total": inv.get("total") if inv.get("print_total") else None, "flags": sorted(flags),
                                   "lines": lines, "true_sum": round(sum(l["amount"] for l in lines), 2)}})
        else:
            t = json.loads((ROOT / f"out/jizen_sets/truth/{e['set']}.json").read_text(encoding="utf-8"))
            sets = {s["id"]: s for s in json.loads((ROOT / "jizen/forms/sets.json").read_text(encoding="utf-8"))["sets"]}
            st_def = sets[e["set"]]
            inv = st_def["invoice"]
            lines = []
            for tl, il in zip(t["lines"], inv["lines"]):
                st = tl["jizen_status"]
                after = None
                if "broker in SET-A" in (tl.get("jizen_why") or ""):
                    st, after = "not_green", "green"
                if st == "amber" and "new wording" in (tl.get("jizen_why") or ""):
                    st = "not_green"
                ln = {"desc": il["desc"], "qty": il["qty"], "unit": il["unit"], "unit_price": il["unit_price"],
                      "amount": il["amount"], "hs": (il.get("hs") or "").replace(".", "") or None, "handwritten": False,
                      "status": st, "status_after_learning": after, "hs6": tl["hs6"], "value_jpy": round(il["amount"] * 150)}
                if st == "amber" and "supplier printed" in tl["jizen_why"]:
                    ln["conflict"] = [tl["hs6"], ln["hs"]]
                lines.append(ln)
            built = [f["id"] for f in st_def["expected_flags"] if f["id"] in ("cif", "supplier_new", "addon:mould", "addon:free_parts")]
            if inv["incoterms"].upper().startswith(("FOB", "EXW", "FCA", "FAS")) and "cif" not in built:
                built.append("cif")
            out.append({"id": e["id"], "title": f"Demo document set {e['set']}: {t['title_en']}", "category": "demo",
                        "image": e["image"],
                        "expect": {"http": 201, "importer": inv["importer_id"],
                                   "supplier": inv["supplier_id"] if inv["supplier_id"] in SUPPLIERS else None,
                                   "invoice_no": inv["id"], "currency": inv["currency"], "incoterms": inv["incoterms"],
                                   "total": round(sum(l["amount"] for l in inv["lines"]), 2), "flags": sorted(built),
                                   "lines": lines, "true_sum": round(sum(l["amount"] for l in inv["lines"]), 2)}})
    for nid, img, imp, title in NON_INVOICE:
        out.append({"id": nid, "title": title, "category": "wrong_document", "image": img, "force_importer": imp,
                    "expect": {"http": "any", "importer": imp, "no_green": True}})
    return out


# ----------------------------------------------------------------------------- photo damage
def _desk(size, seed=0) -> Image.Image:
    rng = np.random.default_rng(seed)
    w, h = size
    base = np.ones((h, w, 3), np.float32) * np.array(DESK, np.float32)
    noise = rng.normal(0, 9, (h // 8 + 1, w // 8 + 1, 1)).astype(np.float32)
    noise = np.array(Image.fromarray(noise[:, :, 0]).resize((w, h), Image.BILINEAR))[:, :, None]
    return Image.fromarray(np.clip(base + noise, 0, 255).astype(np.uint8))


def _on_desk(img: Image.Image, margin=0.08, seed=0) -> Image.Image:
    w, h = img.size
    m = int(max(w, h) * margin)
    bg = _desk((w + 2 * m, h + 2 * m), seed)
    bg.paste(img, (m, m))
    return bg


def _coeffs(src, dst):
    """Perspective coefficients mapping output (dst) points to input (src) points, for Image.transform."""
    a = []
    for (x, y), (u, v) in zip(dst, src):
        a.append([x, y, 1, 0, 0, 0, -u * x, -u * y])
        a.append([0, 0, 0, x, y, 1, -v * x, -v * y])
    b = np.array(src, np.float64).reshape(8)
    return np.linalg.solve(np.array(a, np.float64), b).tolist()


def tilt(img, deg=4.0, seed=1):
    page = _on_desk(img, 0.06, seed)
    return page.rotate(deg, resample=Image.BICUBIC, expand=False, fillcolor=DESK)


def persp(img, seed=2):
    page = _on_desk(img, 0.10, seed)
    w, h = page.size
    m = 0.10
    src = [(w * m, h * m), (w * (1 - m), h * m), (w * (1 - m), h * (1 - m)), (w * m, h * (1 - m))]  # page corners
    dst = [(w * 0.16, h * 0.07), (w * 0.86, h * 0.12), (w * 0.95, h * 0.94), (w * 0.05, h * 0.90)]
    out = page.transform(page.size, Image.PERSPECTIVE, _coeffs(src, dst), Image.BICUBIC, fillcolor=DESK)
    return out


def shadow(img, strength=0.55):
    a = np.asarray(img.convert("RGB"), np.float32)
    h, w = a.shape[:2]
    x = np.linspace(0, 1, w)[None, :]
    y = np.linspace(0, 1, h)[:, None]
    mask = 1.0 - strength * np.clip((x * 1.3 + y * 0.4 - 0.55) * 2.2, 0, 1)
    return Image.fromarray(np.clip(a * mask[:, :, None], 0, 255).astype(np.uint8))


def noise(img, sigma=7.0, seed=3):
    a = np.asarray(img.convert("RGB"), np.float32)
    a = a + np.random.default_rng(seed).normal(0, sigma, a.shape)
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def jpeg_bytes(img, q) -> bytes:
    b = io.BytesIO()
    img.convert("RGB").save(b, "JPEG", quality=q)
    return b.getvalue()


def png_bytes(img) -> bytes:
    b = io.BytesIO()
    img.save(b, "PNG", optimize=True)
    return b.getvalue()


def variant(img: Image.Image, kind: str) -> tuple[bytes, str, str]:
    """Return (bytes, extension, content type)."""
    if kind == "exif90":
        stored = img.convert("RGB").rotate(90, expand=True)  # viewer must rotate 90° clockwise (Orientation 6)
        ex = Image.Exif()
        ex[0x0112] = 6
        b = io.BytesIO()
        stored.save(b, "JPEG", quality=92, exif=ex)
        return b.getvalue(), "jpg", "image/jpeg"
    if kind == "rot180":
        return jpeg_bytes(img.rotate(180), 90), "jpg", "image/jpeg"
    if kind == "tilt":
        return jpeg_bytes(tilt(img), 88), "jpg", "image/jpeg"
    if kind == "persp":
        return jpeg_bytes(persp(img), 88), "jpg", "image/jpeg"
    if kind == "shadow":
        return jpeg_bytes(shadow(_on_desk(img, 0.04, 5)), 88), "jpg", "image/jpeg"
    if kind == "blur":
        return jpeg_bytes(img.filter(ImageFilter.GaussianBlur(2.2)), 90), "jpg", "image/jpeg"
    if kind == "jpeg25":
        return jpeg_bytes(img, 25), "jpg", "image/jpeg"
    if kind == "lowres":
        s = 1000 / max(img.size)
        return png_bytes(img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)), "png", "image/png"
    if kind == "huge":
        s = 5200 / max(img.size)
        return jpeg_bytes(img.resize((round(img.width * s), round(img.height * s)), Image.BICUBIC), 92), "jpg", "image/jpeg"
    if kind == "heic":
        import pillow_heif
        pillow_heif.register_heif_opener()
        b = io.BytesIO()
        img.convert("RGB").save(b, "HEIF", quality=80)
        return b.getvalue(), "heic", "image/heic"
    if kind == "gray":
        return png_bytes(ImageOps.grayscale(img)), "png", "image/png"
    if kind == "combo":
        x = persp(img, seed=7)
        x = x.rotate(-2.5, resample=Image.BICUBIC, fillcolor=DESK)
        x = shadow(x, 0.45)
        x = noise(x, 6.0)
        x = x.filter(ImageFilter.GaussianBlur(1.3))
        return jpeg_bytes(x, 45), "jpg", "image/jpeg"
    raise ValueError(kind)


def garbage_cases() -> list[dict]:
    """Inputs that are not invoices at all."""
    GEN.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(11)
    desk = _desk((1200, 900), 12)
    d = ImageDraw.Draw(desk)
    d.ellipse((380, 260, 820, 700), fill=(235, 235, 230))  # a plate on a desk
    desk.save(GEN / "x_desk_photo.jpg", quality=88)
    Image.fromarray(rng.integers(0, 255, (800, 600, 3), dtype=np.uint8)).save(GEN / "x_noise.png")
    Image.new("RGB", (1240, 1754), "white").save(GEN / "x_blank_page.png")
    return [
        {"id": "x_desk_photo", "title": "A photo of a desk, no document", "category": "garbage", "image": "testset/jizen_regression/gen/x_desk_photo.jpg",
         "content_type": "image/jpeg", "expect": {"http": 422, "error": "importer_needed"}},
        {"id": "x_noise", "title": "Random noise image", "category": "garbage", "image": "testset/jizen_regression/gen/x_noise.png",
         "content_type": "image/png", "expect": {"http": 422, "error": "importer_needed"}},
        {"id": "x_blank_page", "title": "A blank white page", "category": "garbage", "image": "testset/jizen_regression/gen/x_blank_page.png",
         "content_type": "image/png", "expect": {"http": 422, "error": "importer_needed"}},
        {"id": "x_blank_page_forced", "title": "A blank white page, importer picked", "category": "garbage",
         "image": "testset/jizen_regression/gen/x_blank_page.png", "content_type": "image/png", "force_importer": "kirari",
         "expect": {"http": "any", "importer": "kirari", "no_green": True, "max_lines": 0}},
    ]


def main() -> None:
    from playwright.sync_api import sync_playwright

    if GEN.exists():
        shutil.rmtree(GEN)
    GEN.mkdir(parents=True)
    out = []
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 794, "height": 1123}, device_scale_factor=DPI_SCALE)
        for c in CASES:
            page.set_content(doc(page_html(c), c["id"]), wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            page.wait_for_timeout(300)
            path = GEN / f"{c['id']}.png"
            page.locator(".page").first.screenshot(path=str(path))
            c["image"] = str(path.relative_to(ROOT))
            c["content_type"] = "image/png"
            out.append(c)
            print("wrote", c["image"])
        browser.close()
    base = {c["id"]: c for c in out}
    for vid, bid, kind in VARIANTS:
        b = base[bid]
        img = Image.open(ROOT / b["image"]).convert("RGB")
        data, ext, ctype = variant(img, kind)
        path = GEN / f"{vid}.{ext}"
        path.write_bytes(data)
        v = json.loads(json.dumps(b))
        v.update(id=vid, title=f"{b['title']} [{kind}]", category="photo", variant_of=bid, degradation=kind,
                 image=str(path.relative_to(ROOT)), content_type=ctype)
        out.append(v)
        print("wrote", v["image"], f"{len(data) // 1024} KB")
    out += existing_cases()
    out += garbage_cases()
    (HERE / "cases.json").write_text(json.dumps({"generated_by": "testset/jizen_regression/make_cases.py",
                                                  "note": "All companies fictional. Truth = what is on the paper (corrections applied).",
                                                  "cases": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{len(out)} cases → testset/jizen_regression/cases.json")


if __name__ == "__main__":
    main()
