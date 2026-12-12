"""Make phone-style test photos of supplier invoices for Jizen, with answer keys, in testset/user_data/.

Run from the repo root:  .venv/bin/python -I testset/user_data/make_user_photos.py
Writes photos/<name>.jpg (one .heic) and truth/<name>.json in the README's format, then
  .venv/bin/python -I testset/jizen_regression/run_regression.py --group user

These are deliberately NOT Jizen's own invoice template: six supplier-style layouts (Vietnamese ceramics, Chinese
pro-forma with a company stamp, typed export invoice, Korean, Portuguese with decimal commas and VAT, Taiwanese
bilingual), different currencies (USD, RMB, EUR, NT$), new suppliers, a handwritten added line, a wrong total, a
qty x price error, a printed HS code against the importer's approval, a missing consignee code, and phone damage
(tilt, perspective, shadow, noise, blur, JPEG). Every company is fictional; the importers and the known suppliers are
Jizen's demo ones (jizen/data), so precedent lines can turn green.
"""
from __future__ import annotations

import html
import io
import json
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
PHOTOS, TRUTH = HERE / "photos", HERE / "truth"
FONTS = ("https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;700&family=Noto+Serif:wght@400;700"
         "&family=Noto+Sans+SC:wght@400;700&family=Noto+Sans+TC:wght@400;700&family=Noto+Sans+KR:wght@400;700"
         "&family=Courier+Prime:wght@400;700&family=Inter:wght@400;600;700&family=Caveat:wght@500;700&display=swap")
IMPORTERS = {
    "kirari": ("IM-101", "Kirari Zakka Co., Ltd.", "2-4-1 Demo-machi, Setagaya-ku, Tokyo 154-0000, Japan"),
    "minami": ("IM-202", "Minami Denshi Kogyo Co., Ltd.", "0-0-0 Demo-cho, Minato-ku, Tokyo 105-0000, Japan"),
    "aoba": ("IM-303", "Aoba Shoten Co., Ltd.", "1-2-3 Demo-dori, Sendai, Miyagi 980-0000, Japan"),
}
SUPPLIERS = {  # the first three are on file in jizen/data/suppliers.json; the others are new on purpose
    "hanoi": ("Hanoi Craft Ceramics JSC", "Lot 14, Bat Trang Craft Village, Gia Lam, Hanoi, Vietnam", "VN"),
    "brightway": ("Shenzhen Brightway Electronics Co., Ltd.", "No. 12, Demo Street, Bao'an District, Shenzhen, China", "CN"),
    "ningbo": ("Ningbo Evergreen Housewares Co., Ltd.", "88 Demo Road, Yinzhou District, Ningbo, Zhejiang, China", "CN"),
    "busan": ("Busan Living Co., Ltd.", "77 Demo-ro, Haeundae-gu, Busan 48000, Republic of Korea", "KR"),
    "aveiro": ("Fábrica de Loiça Aveiro, Lda.", "Rua da Demonstração 21, 3800-000 Aveiro, Portugal", "PT"),
    "taipei": ("Taipei Precision Components Co., Ltd.", "5F, No. 9, Demo Rd., Neihu Dist., Taipei 114, Taiwan", "TW"),
}


def L(desc, qty, unit, price, amount=None, hs=None, hs6=None, status=None, hand=False):
    amt = round(qty * price, 2) if amount is None else amount
    return {"desc": desc, "qty": qty, "unit": unit, "unit_price": price, "amount": amt, "hs": hs, "hs6": hs6,
            "status": status, "handwritten": hand}


CASES = [
    dict(name="kirari-hanoi-fob-1214", style="classic", importer="kirari", supplier="hanoi", no="HC-2612-031",
         date="14 Dec 2026", terms="FOB Haiphong", cur="USD", sym="US$", effect="tilt_shadow",
         lines=[L("Stoneware mug 350ml", 600, "pcs", 1.10, hs6="691200"),
                L("Porcelain dinner plate 25cm", 300, "pcs", 2.40, hs6="691110"),
                L("Ceramic soup bowl 15cm", 250, "pcs", 1.65)],
         flags=["cif"], why="known supplier, two approved items and one new item, FOB (freight question)"),
    dict(name="minami-brightway-cif-0419", style="pi", importer="minami", supplier="brightway", no="SBE-PI-0419",
         date="2026-12-09", terms="CIF Tokyo", cur="USD", sym="USD", effect="persp",
         lines=[L("USB-C cable 1m", 2000, "pcs", 0.85, hs="8544.42", hs6="854442"),
                L("AC adapter 65W", 300, "pcs", 6.20, hs="8504.40", hs6="850440"),
                L("LED module 12V", 500, "pcs", 1.30, hs="9405.42", hs6="853951", status="amber")],
         flags=["addon:free_parts", "addon:mould"],
         why="the supplier printed 9405.42 for the LED module; Minami's approved code is 8539.51; mould and free parts paid outside the invoice"),
    dict(name="aoba-ningbo-exw-rmb", style="typed", importer="aoba", supplier="ningbo", no="NEH-26-1188",
         date="2026/12/02", terms="EXW Ningbo", cur="CNY", sym="RMB", effect="dim_noise",
         lines=[L("Paper cup 8oz", 10000, "pcs", 0.18, hs6="482369"),
                L("Ceramic coffee cup", 400, "pcs", 7.50, hs6="691200"),
                L("Bamboo stirrer 14cm", 5000, "pcs", 0.05)],
         flags=["cif"], why="currency written as RMB, EXW terms, typed layout, dim light"),
    dict(name="kirari-ningbo-handwritten", style="classic", importer="kirari", supplier="ningbo", no="NEH-26-1201",
         date="05 Dec 2026", terms="FOB Ningbo", cur="USD", sym="USD", effect="heic_tilt", hand_total=True,
         lines=[L("Glass tumbler 300ml", 800, "pcs", 0.95, hs6="701337"),
                L("Stainless vacuum bottle 500ml", 200, "pcs", 4.30, hs6="961700"),
                L("Enamel mug 300ml", 150, "pcs", 2.10, hand=True)],
         flags=["cif"], why="a line and the total added by pen, saved as HEIC like an iPhone photo"),
    dict(name="kirari-busan-new-supplier", style="korean", importer="kirari", supplier="busan", no="BL-2026-0907",
         date="2026.12.07", terms="FOB Busan", cur="USD", sym="USD", effect="persp_jpeg",
         lines=[L("Cotton tote bag", 500, "pcs", 1.80, hs6="420222"),
                L("Cotton tea towel", 400, "pcs", 1.20, hs6="630291"),
                L("Linen table runner 180cm", 120, "pcs", 5.50)],
         flags=["cif", "supplier_new"], why="a Korean supplier Jizen has never seen, approved item names"),
    dict(name="aoba-aveiro-eur-comma", style="eu", importer="aoba", supplier="aveiro", no="FT 2026/0412",
         date="11-12-2026", terms="FCA Porto", cur="EUR", sym="€", effect="tilt_light", comma=True,
         lines=[L("Porcelain espresso cup", 600, "pcs", 2.35, hs6="691110"),
                L("Stoneware teapot 1L", 80, "pcs", 14.90),
                L("Ceramic coffee cup", 300, "pcs", 3.10, hs6="691200")],
         flags=["cif", "supplier_new"], why="euro amounts with decimal commas (1.410,00), a 0% VAT row, new Portuguese supplier"),
    dict(name="minami-taipei-ntd", style="taiwan", importer="minami", supplier="taipei", no="TPC-1207-88",
         date="2026/12/07", terms="FOB Keelung", cur="TWD", sym="NT$", effect="persp_noise",
         lines=[L("Bluetooth module", 1000, "pcs", 95.00, hs6="851762"),
                L("Li-ion battery pack 3.7V 2000mAh", 500, "pcs", 180.00, hs6="850760"),
                L("Thermal pad 20x20mm", 3000, "pcs", 4.50)],
         flags=["cif", "supplier_new"], why="NT$ amounts, bilingual Chinese/English layout, new Taiwanese supplier"),
    dict(name="kirari-hanoi-total-wrong", style="classic", importer="kirari", supplier="hanoi", no="HC-2612-044",
         date="10 Dec 2026", terms="CIF Tokyo", cur="USD", sym="US$", effect="desk", total=1140.00,
         lines=[L("Stoneware mug 350ml", 300, "pcs", 1.10, hs6="691200"),
                L("Bamboo cutting board 30cm", 150, "pcs", 3.20, hs6="441911"),
                L("Cotton tea towel", 200, "pcs", 1.15, hs6="630291")],
         flags=["total"], why="the printed total (1,140.00) is 100.00 more than the lines (1,040.00)"),
    dict(name="minami-brightway-math-error", style="pi", importer="minami", supplier="brightway", no="SBE-PI-0436",
         date="2026-12-11", terms="FOB Shenzhen", cur="USD", sym="USD", effect="shadow_strong",
         lines=[L("USB-C cable 1m", 1000, "pcs", 0.85, hs6="854442"),
                L("Bluetooth module", 500, "pcs", 2.40, amount=1250.00, status="red"),
                L("AC adapter 65W", 100, "pcs", 6.20, hs6="850440")],
         flags=["addon:free_parts", "addon:mould", "cif"], why="500 x 2.40 is 1,200.00 but 1,250.00 is printed"),
    dict(name="aoba-ningbo-cfr-hard-photo", style="typed", importer="aoba", supplier="ningbo", no="NEH-26-1215",
         date="2026/12/12", terms="CFR Tokyo", cur="USD", sym="USD", effect="combo",
         lines=[L("Paper cup 8oz", 20000, "pcs", 0.026, hs6="482369"),
                L("Ceramic coffee cup", 240, "pcs", 1.05, hs6="691200")],
         flags=[], why="a hard photo: perspective, shadow, noise, blur and heavy JPEG; three-decimal unit price"),
    dict(name="no-consignee-code", style="eu_plain", importer=None, buyer="kirari", supplier="hanoi", no="HC-2612-050",
         date="12 Dec 2026", terms="FOB Haiphong", cur="USD", sym="USD", effect="tilt_shadow",
         lines=[L("Stoneware mug 350ml", 200, "pcs", 1.10, hs6="691200"),
                L("Porcelain dinner plate 25cm", 100, "pcs", 2.40, hs6="691110")],
         flags=None, why="no consignee code box: Jizen must ask which importer (422 importer_needed) unless a reader finds it"),
]


# ---------- formatting ----------
def esc(s) -> str:
    return html.escape(str(s))


def num(v, dec=2, comma=False) -> str:
    s = f"{v:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".") if comma else s


def qty_s(q, comma=False) -> str:
    s = f"{int(q):,}"
    return s.replace(",", ".") if comma else s


def price_dec(p) -> int:
    return 3 if abs(round(p * 100) - p * 100) > 1e-6 else 2


# ---------- layouts ----------
BASE_CSS = """
*{box-sizing:border-box} html,body{margin:0;background:#fff}
.page{width:794px;min-height:1123px;padding:56px 58px;position:relative;color:#1d1d1f;font-size:13px;line-height:1.45}
table{border-collapse:collapse;width:100%} td,th{vertical-align:top}
.r{text-align:right} .c{text-align:center} .mono{font-variant-numeric:tabular-nums}
.hand{font-family:'Caveat',cursive;font-size:21px;color:#1f3f9a;display:inline-block;line-height:1}
.code{display:inline-block;border:2px solid #111;padding:4px 12px;font:700 20px 'Courier Prime',monospace;letter-spacing:1px}
.sign{font-family:'Caveat',cursive;font-size:30px;color:#1b2f6b;transform:rotate(-4deg);display:inline-block}
"""

STYLE_CSS = {
    "classic": """
.page{font-family:'Noto Serif',Georgia,serif}
h1{font-size:30px;letter-spacing:6px;text-align:center;margin:0 0 4px} .sub{text-align:center;color:#555;margin-bottom:22px;letter-spacing:2px}
.parties{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-bottom:16px} .box{border:1px solid #333;padding:10px 12px}
.box h4{margin:0 0 6px;font-size:11px;letter-spacing:1.5px;color:#444} .meta td{border:1px solid #333;padding:6px 8px;font-size:12px}
.meta b{display:block;font-size:10px;color:#555;letter-spacing:1px} .items{margin-top:16px} .items th{border:1px solid #333;background:#efe9dc;padding:7px 6px;font-size:11px}
.items td{border:1px solid #333;padding:9px 6px;height:38px} .tot td{border:1px solid #333;padding:8px 6px;font-weight:700}
""",
    "pi": """
.page{font-family:'Noto Sans SC','Noto Sans JP',Arial,sans-serif}
.top{display:flex;justify-content:space-between;align-items:flex-start;border-bottom:3px solid #0b4a8b;padding-bottom:10px}
.top h2{margin:0;color:#0b4a8b;font-size:20px} .top .zh{color:#0b4a8b;font-size:13px}
h1{font-size:22px;margin:14px 0 2px;color:#0b4a8b;letter-spacing:1px} .parties{display:grid;grid-template-columns:1.1fr 1fr;gap:14px;margin:12px 0}
.box{background:#f3f6fa;padding:10px 12px;border-left:4px solid #0b4a8b} .box h4{margin:0 0 4px;font-size:11px;color:#0b4a8b}
.meta td{padding:4px 8px;font-size:12px;border-bottom:1px solid #d5dde8} .meta b{color:#0b4a8b;margin-right:6px}
.items{margin-top:14px} .items th{background:#0b4a8b;color:#fff;padding:7px 6px;font-size:11px} .items td{border-bottom:1px solid #c8d2df;padding:9px 6px;height:36px}
.tot td{padding:8px 6px;font-weight:700;border-top:2px solid #0b4a8b}
.stamp{position:absolute;right:92px;bottom:150px;opacity:.82;transform:rotate(-12deg)}
""",
    "typed": """
.page{font-family:'Courier Prime','Courier New',monospace;font-size:13.5px}
h1{font-size:24px;margin:0 0 6px;letter-spacing:4px;text-decoration:underline} .hdr{display:flex;justify-content:space-between;margin-bottom:16px}
.parties{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin:10px 0 14px} .box h4{margin:0;font-size:13px;text-decoration:underline}
.meta td{padding:2px 10px 2px 0} .items{margin-top:12px;border-top:2px dashed #222;border-bottom:2px dashed #222}
.items th{padding:7px 4px;border-bottom:1px dashed #222;font-size:12px} .items td{padding:9px 4px;height:34px} .tot td{padding:8px 4px;font-weight:700}
""",
    "korean": """
.page{font-family:'Noto Sans KR','Noto Sans JP',Arial,sans-serif;padding-top:0}
.band{margin:0 -58px 18px;padding:26px 58px 18px;background:#123d7a;color:#fff;display:flex;justify-content:space-between;align-items:flex-end}
.band h1{margin:0;font-size:26px;letter-spacing:2px} .band .ko{font-size:13px;opacity:.85}
.parties{display:grid;grid-template-columns:1fr 1fr;gap:16px;margin-bottom:12px} .box{border:1px solid #c5d3e8;border-radius:6px;padding:10px 12px}
.box h4{margin:0 0 4px;font-size:11px;color:#123d7a} .meta td{padding:5px 8px;font-size:12px;background:#f1f5fb;border:2px solid #fff} .meta b{color:#123d7a;display:block;font-size:10px}
.items{margin-top:14px} .items th{border-bottom:2px solid #123d7a;padding:7px 6px;font-size:11px;color:#123d7a} .items td{border-bottom:1px solid #dde5f1;padding:9px 6px;height:36px}
.tot td{padding:9px 6px;font-weight:700;background:#123d7a;color:#fff}
""",
    "eu": """
.page{font-family:'Inter',Arial,sans-serif;font-size:12.5px;color:#222}
.hdr{display:flex;justify-content:space-between;margin-bottom:28px} .logo{font-weight:700;font-size:20px;letter-spacing:-.5px}
.logo small{display:block;font-weight:400;font-size:11px;color:#777;letter-spacing:0}
h1{font-weight:600;font-size:26px;margin:0 0 18px;color:#111} .parties{display:grid;grid-template-columns:1fr 1fr;gap:24px;margin-bottom:18px}
.box h4{margin:0 0 4px;font-size:10px;text-transform:uppercase;letter-spacing:1px;color:#888} .meta td{padding:3px 16px 3px 0;font-size:12px} .meta b{color:#888;font-weight:400;margin-right:6px}
.items{margin-top:16px} .items th{font-weight:600;font-size:10.5px;text-transform:uppercase;color:#888;border-bottom:1px solid #ccc;padding:7px 6px;text-align:left}
.items td{border-bottom:1px solid #eee;padding:10px 6px;height:36px} .tot td{padding:7px 6px} .tot .big td{font-weight:700;font-size:15px;border-top:2px solid #111}
""",
    "taiwan": """
.page{font-family:'Noto Sans TC','Noto Sans JP',Arial,sans-serif}
.top{text-align:center;border-bottom:2px solid #222;padding-bottom:10px} .top h2{margin:0;font-size:18px} .top .zh{font-size:16px;font-weight:700}
h1{text-align:center;font-size:20px;margin:12px 0;letter-spacing:3px} .parties{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-bottom:10px}
.box{border:1px solid #444;padding:8px 10px} .box h4{margin:0 0 4px;font-size:11px} .meta td{border:1px solid #444;padding:5px 8px;font-size:12px} .meta b{font-size:10px;display:block}
.items{margin-top:12px} .items th{border:1px solid #444;background:#eee;padding:6px 5px;font-size:11px;line-height:1.25} .items td{border:1px solid #444;padding:9px 5px;height:36px}
.tot td{border:1px solid #444;padding:8px 5px;font-weight:700}
.stamp{position:absolute;right:100px;bottom:160px;opacity:.8;transform:rotate(8deg)}
""",
}
STYLE_CSS["eu_plain"] = STYLE_CSS["eu"]


def stamp_svg(text: str, color="#c8102e") -> str:
    return f"""<svg class="stamp" width="150" height="150" viewBox="0 0 150 150"><circle cx="75" cy="75" r="68" fill="none" stroke="{color}" stroke-width="5"/>
<circle cx="75" cy="75" r="56" fill="none" stroke="{color}" stroke-width="1.5"/><path id="arc" d="M 27 80 A 48 48 0 1 1 123 80" fill="none"/>
<text font-family="Noto Sans SC, sans-serif" font-size="13" font-weight="700" fill="{color}" letter-spacing="1"><textPath href="#arc" startOffset="50%" text-anchor="middle">{esc(text)}</textPath></text>
<text x="75" y="88" font-size="34" text-anchor="middle" fill="{color}">★</text><text x="75" y="118" font-family="Noto Sans SC, sans-serif" font-size="12" font-weight="700" text-anchor="middle" fill="{color}">INVOICE SEAL</text></svg>"""


def page(c: dict, rng: random.Random) -> str:
    s = c["style"]
    comma = c.get("comma", False)
    sup_name, sup_addr, sup_cc = SUPPLIERS[c["supplier"]]
    imp = c["importer"] or c.get("buyer")
    code, buyer, baddr = IMPORTERS[imp]
    show_code = c["importer"] is not None
    sym = c["sym"]
    lines = c["lines"]
    total = c.get("total", round(sum(l["amount"] for l in lines), 2))
    hs_col = any(l["hs"] for l in lines)
    zh = s == "taiwan"

    def H(en, zh_):
        return f"{zh_}<br>{en}" if zh else en

    heads = [H("No.", "項次"), H("Description of goods", "品名"), *([H("HS code", "稅則號列")] if hs_col else []),
             H("Qty", "數量"), H("Unit", "單位"), H(f"Unit price ({sym})", f"單價 ({sym})"), H(f"Amount ({sym})", f"金額 ({sym})")]
    rows = []
    for i, l in enumerate(lines, 1):
        pd = price_dec(l["unit_price"])
        cells = [str(i), esc(l["desc"]), *([esc(l["hs"] or "")] if hs_col else []), qty_s(l["qty"], comma), esc(l["unit"]),
                 num(l["unit_price"], pd, comma), num(l["amount"], 2, comma)]
        if l["handwritten"]:
            cells = [f'<span class="hand">{x}</span>' if x else "" for x in cells]
        cls = ["c", "", *(["mono c"] if hs_col else []), "r mono", "c", "r mono", "r mono"]
        rows.append("<tr>" + "".join(f'<td class="{k}">{v}</td>' for k, v in zip(cls, cells)) + "</tr>")
    for _ in range(max(0, 6 - len(lines))):
        rows.append("<tr>" + "<td></td>" * len(heads) + "</tr>")
    ncols = len(heads)
    total_txt = num(total, 2, comma)
    if c.get("hand_total"):
        total_txt = f'<span class="hand" style="font-size:24px">{total_txt}</span>'
    tot = f'<tr class="tot"><td colspan="{ncols - 1}" class="r">{"合計 TOTAL" if zh else "TOTAL"} {esc(c["terms"].split()[0])} ({esc(sym)})</td><td class="r mono">{total_txt}</td></tr>'
    if s.startswith("eu"):
        tot = (f'<tr class="tot"><td colspan="{ncols - 1}" class="r">Subtotal</td><td class="r mono">{total_txt}</td></tr>'
               f'<tr class="tot"><td colspan="{ncols - 1}" class="r">IVA 0% (isenção, exportação art. 14.º CIVA)</td><td class="r mono">{num(0, 2, comma)}</td></tr>'
               f'<tr class="tot big"><td colspan="{ncols - 1}" class="r">Total ({esc(c["cur"])})</td><td class="r mono">{sym} {total_txt}</td></tr>') if comma else (
              f'<tr class="tot big"><td colspan="{ncols - 1}" class="r">Total {esc(c["terms"])} ({esc(c["cur"])})</td><td class="r mono">{total_txt}</td></tr>')
    items = f'<table class="items"><thead><tr>{"".join(f"<th>{h}</th>" for h in heads)}</tr></thead><tbody>{"".join(rows)}{tot}</tbody></table>'
    consignee = (f'<div style="margin-top:8px">{"收貨人代碼 " if zh else ""}Consignee code: <span class="code">{code}</span></div>' if show_code else "")
    seller = f'<div class="box"><h4>{"賣方 " if zh else ""}SELLER / SHIPPER</h4><b>{esc(sup_name)}</b><br>{esc(sup_addr)}<br>Tel +{rng.randint(10, 99)}-{rng.randint(100, 999)}-{rng.randint(1000, 9999)}</div>'
    buyer_box = f'<div class="box"><h4>{"買方 " if zh else ""}BUYER / CONSIGNEE</h4><b>{esc(buyer)}</b><br>{esc(baddr)}{consignee}</div>'
    origin = {"VN": "Vietnam", "CN": "China", "KR": "Korea", "PT": "Portugal", "TW": "Taiwan"}[sup_cc]
    meta = (f'<table class="meta"><tr><td><b>Invoice No.</b>{esc(c["no"])}</td><td><b>Date</b>{esc(c["date"])}</td><td><b>Terms</b>{esc(c["terms"])}</td></tr>'
            f'<tr><td><b>Currency</b>{esc(c["sym"] if c["sym"] not in ("US$", "€") else c["cur"])}</td><td><b>Origin</b>{origin}</td><td><b>Payment</b>T/T 30 days</td></tr></table>')
    sign = f'<div style="margin-top:34px;display:flex;justify-content:flex-end"><div style="text-align:center;min-width:220px"><span class="sign">{esc(sup_name.split()[0])} {rng.choice(["Ltd", "Co"])}</span><div style="border-top:1px solid #333;font-size:11px;padding-top:3px">Authorized signature</div></div></div>'
    bank = f'<p style="margin-top:22px;font-size:11px;color:#555">Bank: Demo Commercial Bank · SWIFT DEMO{rng.randint(1000, 9999)} · A/C {rng.randint(10**9, 10**10 - 1)}<br>We certify this invoice is true and correct. Marks: {esc(code if show_code else "KZ")} / TOKYO / C/NO. 1-{rng.randint(8, 40)}</p>'

    if s == "classic":
        body = f'<h1>COMMERCIAL INVOICE</h1><div class="sub">{esc(sup_name.upper())}</div><div class="parties">{seller}{buyer_box}</div>{meta}{items}{bank}{sign}'
    elif s == "pi":
        body = (f'<div class="top"><div><h2>{esc(sup_name)}</h2><div class="zh">深圳市明辉电子有限公司</div><div style="font-size:11px;color:#555">{esc(sup_addr)}</div></div>'
                f'<div style="text-align:right;font-size:11px">Tel +86-755-0000-0000<br>sales@brightway.example</div></div>'
                f'<h1>COMMERCIAL INVOICE 商业发票</h1><div class="parties">{buyer_box}<div class="box"><h4>SHIPMENT</h4>From Shenzhen, China<br>To Tokyo, Japan<br>By sea</div></div>{meta}{items}{bank}{sign}'
                + stamp_svg("SHENZHEN BRIGHTWAY ELECTRONICS"))
    elif s == "typed":
        body = (f'<div class="hdr"><div><b>{esc(sup_name)}</b><br>{esc(sup_addr)}</div><div class="r">No. {esc(c["no"])}<br>{esc(c["date"])}</div></div>'
                f'<h1>INVOICE</h1><div class="parties">{buyer_box}<div class="box"><h4>TERMS</h4>{esc(c["terms"])}<br>Currency: {esc(c["sym"])}<br>Payment: T/T</div></div>{items}{bank}{sign}')
    elif s == "korean":
        body = (f'<div class="band"><div><h1>COMMERCIAL INVOICE</h1><div class="ko">상업 송장 · {esc(sup_name)}</div></div><div class="r" style="font-size:12px">{esc(c["no"])}<br>{esc(c["date"])}</div></div>'
                f'<div class="parties">{seller}{buyer_box}</div>{meta}{items}{bank}{sign}')
    elif s in ("eu", "eu_plain"):
        tax_id = f"NIF PT 5{rng.randint(10**7, 10**8 - 1)}" if sup_cc == "PT" else f"Tax code {rng.randint(10**9, 10**10 - 1)}"
        doc_word = "Fatura / Invoice" if sup_cc == "PT" else "Invoice"
        body = (f'<div class="hdr"><div class="logo">{esc(sup_name)}<small>{esc(sup_addr)}</small><small>{tax_id}</small></div>'
                f'<div class="r" style="font-size:12px;color:#666">{doc_word}<br><b style="color:#111;font-size:14px">{esc(c["no"])}</b><br>{esc(c["date"])}</div></div>'
                f'<h1>Commercial invoice</h1><div class="parties">{buyer_box}<div class="box"><h4>Delivery</h4>{esc(c["terms"])}<br>Currency {esc(c["cur"])}<br>Origin {origin}</div></div>{items}{bank}{sign}')
    elif s == "taiwan":
        body = (f'<div class="top"><div class="zh">臺北精密零件股份有限公司</div><h2>{esc(sup_name)}</h2><div style="font-size:11px">{esc(sup_addr)}</div></div>'
                f'<h1>商業發票 COMMERCIAL INVOICE</h1><div class="parties">{seller}{buyer_box}</div>{meta}{items}{bank}{sign}' + stamp_svg("TAIPEI PRECISION COMPONENTS"))
    else:
        raise ValueError(s)
    return (f"<!doctype html><html><head><meta charset='utf-8'><link rel='stylesheet' href='{FONTS}'>"
            f"<style>{BASE_CSS}{STYLE_CSS[s]}</style></head><body><div class='page'>{body}</div></body></html>")


# ---------- phone damage ----------
DESK = np.array([88, 72, 58], np.float32)


def on_desk(img: Image.Image, margin: float, seed: int) -> Image.Image:
    w, h = img.size
    m = int(max(w, h) * margin)
    rng = np.random.default_rng(seed)
    small = rng.normal(0, 10, ((h + 2 * m) // 10 + 1, (w + 2 * m) // 10 + 1)).astype(np.float32)
    tex = np.array(Image.fromarray(small).resize((w + 2 * m, h + 2 * m), Image.BILINEAR))[:, :, None]
    bg = Image.fromarray(np.clip(DESK + tex, 0, 255).astype(np.uint8))
    bg.paste(img, (m, m))
    return bg


def warp(img: Image.Image, dst_frac, margin=0.1, seed=0) -> Image.Image:
    page = on_desk(img, margin, seed)
    w, h = page.size
    src = [(w * margin, h * margin), (w * (1 - margin), h * margin), (w * (1 - margin), h * (1 - margin)), (w * margin, h * (1 - margin))]
    dst = [(w * x, h * y) for x, y in dst_frac]
    a, b = [], []
    for (x, y), (u, v) in zip(dst, src):
        a += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        b += [u, v]
    coeffs = np.linalg.solve(np.array(a, np.float64), np.array(b, np.float64)).tolist()
    return page.transform(page.size, Image.PERSPECTIVE, coeffs, Image.BICUBIC, fillcolor=tuple(DESK.astype(int)))


def light(img: Image.Image, strength=0.45, angle=0.3, gain=1.0) -> Image.Image:
    a = np.asarray(img.convert("RGB"), np.float32)
    h, w = a.shape[:2]
    x, y = np.linspace(0, 1, w)[None, :], np.linspace(0, 1, h)[:, None]
    mask = 1.0 - strength * np.clip((x * 1.2 + y * angle - 0.55) * 2.0, 0, 1)
    vign = 1.0 - 0.18 * ((x - 0.5) ** 2 + (y - 0.5) ** 2) * 4
    warm = np.array([1.0, 0.97, 0.9], np.float32)
    return Image.fromarray(np.clip(a * (mask * vign)[:, :, None] * warm * gain, 0, 255).astype(np.uint8))


def grain(img: Image.Image, sigma=6.0, seed=3) -> Image.Image:
    a = np.asarray(img.convert("RGB"), np.float32)
    return Image.fromarray(np.clip(a + np.random.default_rng(seed).normal(0, sigma, a.shape), 0, 255).astype(np.uint8))


def save_jpeg(img: Image.Image, path: Path, q=88):
    img.convert("RGB").save(path, "JPEG", quality=q)


def damage(img: Image.Image, effect: str, seed: int):
    """Return (PIL image, extension, save kwargs)."""
    if effect == "tilt_shadow":
        return light(on_desk(img, 0.06, seed).rotate(3.2, Image.BICUBIC, fillcolor=tuple(DESK.astype(int))), 0.45), "jpg", 86
    if effect == "tilt_light":
        return light(on_desk(img, 0.06, seed).rotate(-2.0, Image.BICUBIC, fillcolor=tuple(DESK.astype(int))), 0.25), "jpg", 88
    if effect == "persp":
        return light(warp(img, [(0.15, 0.07), (0.87, 0.11), (0.95, 0.94), (0.05, 0.9)], seed=seed), 0.25), "jpg", 86
    if effect == "persp_jpeg":
        return light(warp(img, [(0.08, 0.1), (0.9, 0.05), (0.93, 0.92), (0.11, 0.95)], seed=seed), 0.3), "jpg", 58
    if effect == "persp_noise":
        return grain(light(warp(img, [(0.12, 0.06), (0.92, 0.09), (0.89, 0.95), (0.07, 0.92)], seed=seed), 0.35), 7, seed), "jpg", 80
    if effect == "dim_noise":
        x = light(on_desk(img, 0.05, seed), 0.3, gain=0.72)
        return grain(x.filter(ImageFilter.GaussianBlur(0.8)), 9, seed), "jpg", 78
    if effect == "shadow_strong":
        return light(on_desk(img, 0.05, seed).rotate(-1.5, Image.BICUBIC, fillcolor=tuple(DESK.astype(int))), 0.62, angle=0.6), "jpg", 85
    if effect == "desk":
        return light(on_desk(img, 0.07, seed).rotate(1.0, Image.BICUBIC, fillcolor=tuple(DESK.astype(int))), 0.15), "jpg", 90
    if effect == "heic_tilt":
        return light(on_desk(img, 0.06, seed).rotate(-2.4, Image.BICUBIC, fillcolor=tuple(DESK.astype(int))), 0.35), "heic", 80
    if effect == "combo":
        x = warp(img, [(0.14, 0.09), (0.85, 0.06), (0.95, 0.95), (0.03, 0.88)], seed=seed)
        x = grain(light(x.rotate(-2.5, Image.BICUBIC, fillcolor=tuple(DESK.astype(int))), 0.5), 6, seed)
        return x.filter(ImageFilter.GaussianBlur(1.2)), "jpg", 48
    raise ValueError(effect)


def truth_of(c: dict) -> dict:
    total = c.get("total", round(sum(l["amount"] for l in c["lines"]), 2))
    out = {"importer_id": c["importer"],
           "header": {"supplier_name": SUPPLIERS[c["supplier"]][0], "invoice_no": c["no"], "currency": c["cur"],
                      "incoterms": c["terms"], "total": total},
           "lines": []}
    for l in c["lines"]:
        t = {"desc": l["desc"], "qty": l["qty"], "unit": l["unit"], "unit_price": l["unit_price"], "amount": l["amount"],
             "hs": l["hs"], "handwritten": l["handwritten"]}
        if l["hs6"]:
            t["hs6"] = l["hs6"]
        if l["status"]:
            t["status"] = l["status"]
        out["lines"].append(t)
    if c["flags"] is not None:
        out["flags"] = c["flags"]
    out["note"] = c["why"]
    return out


def main() -> None:
    PHOTOS.mkdir(exist_ok=True)
    TRUTH.mkdir(exist_ok=True)
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
        heic = True
    except Exception:  # noqa: BLE001
        heic = False
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 794, "height": 1123}, device_scale_factor=1.6)
        for i, c in enumerate(CASES):
            rng = random.Random(100 + i)
            pg.set_content(page(c, rng), wait_until="networkidle")
            pg.evaluate("document.fonts.ready")
            pg.wait_for_timeout(300)
            img = Image.open(io.BytesIO(pg.screenshot(full_page=True))).convert("RGB")
            out, ext, q = damage(img, c["effect"], seed=i + 7)
            if ext == "heic" and not heic:
                ext = "jpg"
            for old in PHOTOS.glob(f"{c['name']}.*"):
                old.unlink()
            path = PHOTOS / f"{c['name']}.{ext}"
            if ext == "heic":
                out.convert("RGB").save(path, "HEIF", quality=q)
            else:
                save_jpeg(out, path, q)
            (TRUTH / f"{c['name']}.json").write_text(json.dumps(truth_of(c), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            print(f"{path.name:40} {out.size[0]}x{out.size[1]}  {c['why']}")
        b.close()
    print(f"{len(CASES)} photos → {PHOTOS.relative_to(HERE.parents[1])}, answer keys → {TRUTH.relative_to(HERE.parents[1])}")


if __name__ == "__main__":
    main()
