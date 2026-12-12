"""Build the three printed Jizen document sets (chapters 73 and 85) and their answer key.

Each set = commercial invoice (Jizen's own layout, so the reader sees what it was built for) + packing list
+ bill of lading + the set's supporting paper. Every page is marked as a fictional demo prop.

Run from the repo root:  .venv/bin/python -I jizen/forms/make_sets.py
Reads  jizen/forms/sets.json, jizen/data/{importers,suppliers}.json, data/hs/codes.csv
Writes out/jizen_sets/{SET-A,SET-B,SET-C,print_pack}.pdf, png/*.png (150 dpi), truth/*.json, ANSWER_KEY.md
"""
from __future__ import annotations

import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FORMS = ROOT / "jizen" / "forms"
sys.path.insert(0, str(FORMS))
import make_invoices as mi  # noqa: E402  (Jizen's invoice page, fonts and CSS)

OUT = ROOT / "out" / "jizen_sets"
CODES = ROOT / "data" / "hs" / "codes.csv"
EPA_COLS = {"CN": ["epa_rcep_china"], "VN": ["epa_vietnam", "epa_asean", "epa_rcep_asean_au_nz"]}
esc = mi.esc


def money(v) -> str:
    """2 decimals, or up to 4 when the price needs them (0.045 must not print as 0.04)."""
    v = float(v)
    return f"{v:,.2f}" if round(v, 2) == v else f"{v:,.4f}".rstrip("0")


mi.fmt_money = money  # Jizen's invoice rows print unit prices with this; its own invoices only use 2-decimal prices

EXTRA_CSS = """
table.grid { width: 100%; border-collapse: collapse; margin-top: 5mm; table-layout: fixed; }
table.grid th, table.grid td { border: 1px solid #000; padding: 1.8mm 2mm; vertical-align: top; font-size: 9.5pt; }
table.grid th { font-size: 7.8pt; font-weight: 700; background: #e9e9e9; text-align: left; line-height: 1.25; }
table.grid th .ja { display: block; font-weight: 400; }
table.grid td.r { text-align: right; } table.grid td.c { text-align: center; }
table.grid tr.total td { font-weight: 700; }
.remarks { margin-top: 4mm; border: 1.5px solid #000; padding: 2.5mm 3mm; font-size: 9.5pt; line-height: 1.45; }
.remarks b { font-size: 8pt; letter-spacing: 0.04em; }
.bl { display: grid; grid-template-columns: 1fr 1fr; border: 1px solid #000; border-right: 0; border-bottom: 0; margin-top: 5mm; }
.bl > div { border-right: 1px solid #000; border-bottom: 1px solid #000; padding: 2mm 3mm; min-height: 15mm; font-size: 9.5pt; line-height: 1.4; }
.bl .lbl, .kv .lbl { font-size: 7.5pt; font-weight: 700; text-transform: uppercase; letter-spacing: 0.04em; display: block; margin-bottom: 0.8mm; }
.bl .wide { grid-column: span 2; }
.big { font-size: 13pt; font-weight: 700; letter-spacing: 0.05em; }
.stamp { display: inline-block; border: 2.5px solid #b3261e; color: #b3261e; font-weight: 700; padding: 1.5mm 4mm; transform: rotate(-6deg);
         font-size: 13pt; letter-spacing: 0.1em; margin-top: 6mm; }
.note { font-size: 8.5pt; line-height: 1.5; margin-top: 4mm; }
.codebox .val.long { font-size: 14pt; letter-spacing: 0.02em; white-space: nowrap; }
.carrier { font-size: 9pt; margin-top: 1.5mm; }
"""


# --------------------------------------------------------------------------- data
def load_codes() -> dict[str, dict]:
    with CODES.open(encoding="utf-8") as f:
        return {r["code9"]: r for r in csv.DictReader(f)}


def pct(s: str) -> float | None:
    """'2.8%', '(4.8%)', '無税', '(無税)' -> fraction; anything else (specific duties, ranges) -> None."""
    s = (s or "").strip().strip("()（）")
    if s == "無税":
        return 0.0
    m = re.fullmatch(r"([\d.]+)%", s)
    return float(m.group(1)) / 100 if m else None


def rates(row: dict, origin: str) -> tuple[float, float | None]:
    """(MFN rate that applies with no origin proof, best EPA rate for this origin or None)."""
    base = pct(row["temporary"]) if row["temporary"] else pct(row["general"])
    mfn = min(r for r in (base, pct(row["wto"])) if r is not None)
    epa = [r for r in (pct(row[c]) for c in EPA_COLS.get(origin, [])) if r is not None]
    return mfn, (min(epa) if epa else None)


def norm_desc(text: str) -> str:
    """Same key as jizen.data.norm_desc: NFKC, lower-case, no spaces or punctuation."""
    return re.sub(r"[\s\-_.,/·・'\"()\[\]]+", "", unicodedata.normalize("NFKC", text or "").lower())


def load_precedents(importer_id: str) -> dict[str, dict]:
    with (ROOT / "jizen" / "data" / "precedents.csv").open(encoding="utf-8") as f:
        return {norm_desc(r["description"]): r for r in csv.DictReader(f) if r["importer_id"] == importer_id}


def jizen_status(l: dict, math_ok: bool, known: dict[str, dict]) -> tuple[str, str]:
    """What Jizen's green rule should show for this line, given what the importer has approved so far."""
    if not math_ok:
        return "red", "qty × unit price ≠ amount"
    prec = known.get(norm_desc(l["desc"]))
    printed = re.sub(r"\D", "", l.get("hs") or "")[:6]
    if prec and printed and printed != prec["hs6"]:
        return "amber", f"supplier printed {l['hs']}, approved code is {prec['hs6'][:4]}.{prec['hs6'][4:]} ({prec['approved_by']} {prec['approved_at']})"
    if prec:
        return "green", f"approved before: {prec['hs6'][:4]}.{prec['hs6'][4:]} ({prec['approved_by']} {prec['approved_at']})"
    return "amber", "new wording: the model proposes, the broker confirms" + (f"; asks: {l['question_en']}" if l.get("question_en") else "")


def expected(st: dict, codes: dict, fx: float, ctax: float, known: dict[str, dict]) -> dict:
    inv = st["invoice"]
    lines = inv["lines"]
    correct = [round(l["qty"] * l["unit_price"], 2) for l in lines]
    fob_total = sum(correct)
    # freight + insurance to Japan (FOB sets): allocated over lines by value
    add_usd = 0.0
    for d in st["docs"]:
        if d["kind"] == "freight_invoice":
            add_usd = sum(i.get("usd", 0) + i.get("jpy", 0) / fx for i in d["items"] if i["add_to_value"])
    # costs paid outside the invoice (JPY), attached to the line they were for
    add_jpy = {}
    for d in st["docs"]:
        if d["kind"] == "tooling_invoice":
            add_jpy[d["applies_to"]] = add_jpy.get(d["applies_to"], 0) + round(d["usd"] * fx)
        if d["kind"] == "foc_note":
            add_jpy[d["applies_to"]] = add_jpy.get(d["applies_to"], 0) + d["qty"] * d["unit_jpy"]
    out_lines, tot = [], {"value_jpy": 0, "duty_jpy": 0, "duty_with_epa_jpy": 0, "ctax_jpy": 0}
    for i, (l, amt) in enumerate(zip(lines, correct)):
        code = l.get("code9") or l["code9_options"][0]
        mfn, epa = rates(codes[code], inv["origin_code"])
        for alt in l.get("code9_options", [])[1:]:
            if rates(codes[alt], inv["origin_code"])[0] != mfn:
                raise SystemExit(f"{st['id']} line {i}: options {l['code9_options']} differ in duty; pick one")
        value = round((amt + add_usd * amt / fob_total) * fx) + add_jpy.get(l["desc"], 0)
        duty = round(value * mfn)
        duty_epa = round(value * min(mfn, epa)) if epa is not None else duty
        status, why = jizen_status(l, abs(l["amount"] - amt) < 0.005, known)
        out_lines.append({
            "idx": i, "desc": l["desc"], "printed_hs": l["hs"] or None, "jizen_status": status, "jizen_why": why,
            "hs6": (l.get("code9") or l["code9_options"][0])[:6] if not l.get("precedent_hs6") else l["precedent_hs6"],
            "code9": l.get("code9"), "code9_options": l.get("code9_options"),
            "question_en": l.get("question_en"), "question_ja": l.get("question_ja"),
            "printed_amount": l["amount"], "correct_amount": amt, "math_ok": abs(l["amount"] - amt) < 0.005,
            "planted": l.get("planted"),
            "rate_mfn": mfn, "rate_epa": epa, "taxable_value_jpy": value,
            "added_jpy": value - round(amt * fx), "duty_jpy": duty, "duty_with_origin_proof_jpy": duty_epa,
            "unit1": codes[code]["unit1"], "unit2": codes[code]["unit2"], "net_kg": l["net_kg"], "other_laws": codes[code]["other_laws"],
        })
        tot["value_jpy"] += value
        tot["duty_jpy"] += duty
        tot["duty_with_epa_jpy"] += duty_epa
    tot["ctax_jpy"] = round((tot["value_jpy"] + tot["duty_jpy"]) * ctax)
    naive_value = round(sum(l["amount"] for l in lines) * fx)  # what you'd declare straight off the paper
    tot["naive_value_jpy"] = naive_value
    tot["naive_ctax_jpy"] = round(naive_value * ctax)
    return {"set": st["id"], "title_en": st["title_en"], "title_ja": st["title_ja"], "invoice_no": inv["id"],
            "incoterms": inv["incoterms"], "fx_rate": fx, "lines": out_lines, "flags": st["expected_flags"],
            "origin_proof": st["origin_proof"], "totals": tot,
            "note": "Estimate: ignores customs rounding (value to ¥1,000, tax to ¥100). Consumption tax shown as 10% of value + duty."}


# --------------------------------------------------------------------------- pages
def header(title_en: str, title_ja: str, code: str | None = None, code_lbl: str = "Consignee code / 輸入者コード") -> str:
    long = " long" if code and len(code) > 10 else ""
    box = (f'<div class="codebox"><div class="lbl">{code_lbl}</div><div class="val num{long}">{esc(code)}</div></div>' if code else "")
    return (f'<div class="top"><div class="title"><h1>{esc(title_en)}</h1><div class="ja">{esc(title_ja)}</div></div>{box}</div>')


def party(lbl: str, name: str, extra: str = "") -> str:
    return f'<div class="party"><div class="lbl">{lbl}</div><div class="name">{esc(name)}</div>{extra}</div>'


def addr_sup(sup: dict) -> str:
    return f'<div class="addr">No. 12, Demo Street, {esc(sup["city"])}<br>{esc(mi.COUNTRY.get(sup["country"], sup["country"]))}</div>'


def addr_imp(imp: dict) -> str:
    return (f'<div class="name-ja">{esc(imp["name_ja"])}</div>'
            '<div class="addr">0-0-0 Demo-cho, Minato-ku, Tokyo, Japan<br>TEL 03-0000-0000</div>')


def page(body: str) -> str:
    return f'<section class="page">{body}<div class="demo">DEMO — fictional companies and documents / 架空の会社・書類です · Jizen hackathon prop</div></section>'


def invoice_page(st, imps, sups) -> str:
    inv = dict(st["invoice"], blank_rows=0, total=round(sum(l["amount"] for l in st["invoice"]["lines"]), 2))
    html = mi.page_html(inv, imps, sups)
    if inv.get("remarks"):
        html = html.replace('<div class="decl">', f'<div class="remarks"><b>REMARKS / 備考</b><br>{esc(inv["remarks"])}</div>\n  <div class="decl">', 1)
    return html


def packing_page(st, imps, sups, tare: float) -> str:
    inv, sh = st["invoice"], st["shipment"]
    imp, sup = imps[inv["importer_id"]], sups[inv["supplier_id"]]
    rows, c0 = [], 1
    tc = tn = tg = 0.0
    for n, l in enumerate(inv["lines"], 1):
        g = round(l["net_kg"] + tare * l["cartons"], 1)
        c1 = c0 + l["cartons"] - 1
        rows.append(f'<tr><td class="c num">{n}</td><td>{esc(l["desc"])}</td><td class="r num">{mi.fmt_qty(l["qty"])}</td>'
                    f'<td class="c">{esc(l["unit"])}</td><td class="c num">{c0}–{c1}</td><td class="r num">{l["cartons"]}</td>'
                    f'<td class="r num">{l["net_kg"]:,.1f}</td><td class="r num">{g:,.1f}</td></tr>')
        c0 = c1 + 1
        tc += l["cartons"]; tn += l["net_kg"]; tg += g
    rows.append(f'<tr class="total"><td colspan="5" class="r">TOTAL 合計</td><td class="r num">{int(tc)}</td>'
                f'<td class="r num">{tn:,.1f}</td><td class="r num">{tg:,.1f}</td></tr>')
    body = (header("PACKING LIST", "包装明細書", imp["code"])
            + f'<div class="parties">{party("Seller / Shipper <span class=ja>売主・荷送人</span>", sup["name"], addr_sup(sup))}'
            + f'{party("Buyer / Consignee <span class=ja>買主・荷受人</span>", imp["name_en"], addr_imp(imp))}</div>'
            + '<div class="meta">'
            + f'<div><div class="lbl">Invoice No. <span class="ja">送り状番号</span></div><div class="val num">{esc(inv["id"])}</div></div>'
            + f'<div><div class="lbl">Date <span class="ja">日付</span></div><div class="val num">{esc(inv["date"])}</div></div>'
            + f'<div><div class="lbl">B/L No. <span class="ja">船荷証券番号</span></div><div class="val num">{esc(sh["bl_no"])}</div></div>'
            + f'<div><div class="lbl">Port of loading <span class="ja">積出港</span></div><div class="val">{esc(sh["pol"])}</div></div>'
            + f'<div><div class="lbl">Destination <span class="ja">仕向地</span></div><div class="val">{esc(sh["pod"])}</div></div>'
            + f'<div><div class="lbl">Measurement <span class="ja">容積</span></div><div class="val num">{sh["cbm"]:.2f} CBM</div></div></div>'
            + '<table class="grid"><colgroup><col style="width:9mm"><col style="width:58mm"><col style="width:20mm"><col style="width:12mm">'
            + '<col style="width:20mm"><col style="width:14mm"><col style="width:23mm"><col style="width:26mm"></colgroup>'
            + '<thead><tr><th>No.</th><th>Description<span class="ja">品名</span></th><th>Qty<span class="ja">数量</span></th>'
            + '<th>Unit<span class="ja">単位</span></th><th>C/No.<span class="ja">箱番号</span></th><th>Ctns<span class="ja">箱数</span></th>'
            + '<th>Net kg<span class="ja">正味重量</span></th><th>Gross kg<span class="ja">総重量</span></th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table>"
            + f'<div class="remarks"><b>SHIPPING MARKS / 荷印</b><br>{"<br>".join(esc(m) for m in sh["marks"])}</div>'
            + f'<div class="sign"><div class="box">Signed: (fictional) for {esc(sup["name"])}</div></div>')
    return page(body)


def bl_page(st, imps, sups, tare: float) -> str:
    inv, sh = st["invoice"], st["shipment"]
    imp, sup = imps[inv["importer_id"]], sups[inv["supplier_id"]]
    ctns = sum(l["cartons"] for l in inv["lines"])
    gross = sum(l["net_kg"] + tare * l["cartons"] for l in inv["lines"])
    goods = "<br>".join(esc(l["desc"]) for l in inv["lines"])
    dg = f'<br><b>{esc(sh["dg_note"])}</b>' if sh.get("dg_note") else ""
    cell = lambda lbl, v, cls="": f'<div class="{cls}"><span class="lbl">{lbl}</span>{v}</div>'  # noqa: E731
    body = (header("BILL OF LADING", "船荷証券", sh["bl_no"], "B/L No.")
            + '<div class="carrier">Carrier: Demo Ocean Lines (fictional) · Port-to-port shipment</div>'
            + '<div class="bl">'
            + cell("Shipper / 荷送人", f'{esc(sup["name"])}<br>{esc(sup["city"])}, {esc(mi.COUNTRY.get(sup["country"], sup["country"]))}')
            + cell("Booking ref.", f'<span class="num">{esc(inv["id"])}</span>')
            + cell("Consignee / 荷受人", f'{esc(imp["name_en"])}<br>{esc(imp["name_ja"])}<br>Tokyo, Japan')
            + cell("Notify party / 着荷通知先", "SAME AS CONSIGNEE")
            + cell("Vessel / Voyage / 船名・航海番号", f'{esc(sh["vessel"])} {esc(sh["voyage"])}')
            + cell("Port of loading / 積出港", esc(sh["pol"]))
            + cell("Port of discharge / 陸揚港", esc(sh["pod"]))
            + cell("Place of delivery / 引渡地", "Tokyo CFS")
            + cell("Marks &amp; Nos. / 荷印", "<br>".join(esc(m) for m in sh["marks"]))
            + cell("No. of packages / 個数", f'<span class="num">{ctns}</span> CARTONS (LCL)')
            + cell("Description of goods / 品名", f"SAID TO CONTAIN:<br>{goods}{dg}", "wide")
            + cell("Gross weight / 総重量", f'<span class="num">{gross:,.1f} KGS</span>')
            + cell("Measurement / 容積", f'<span class="num">{sh["cbm"]:.2f} CBM</span>')
            + cell("Freight / 運賃", f'<span class="big">FREIGHT {esc(sh["freight"])}</span>')
            + cell("Shipped on board / 船積日", f'<span class="num">{esc(sh["on_board"])}</span>')
            + cell("Number of original B/Ls", "THREE (3)")
            + cell("Place and date of issue", f'{esc(sh["pol"].split(",")[0])}, <span class="num">{esc(sh["on_board"])}</span>')
            + "</div>"
            + '<div class="sign"><div class="box">Signed: (fictional) for Demo Ocean Lines, as carrier</div></div>')
    return page(body)


def freight_invoice_page(st, d, imps, fx: float) -> str:
    imp = imps[st["invoice"]["importer_id"]]
    rows, sub_add, sub_dom = [], 0, 0
    for n, i in enumerate(d["items"], 1):
        jpy = round(i["usd"] * fx) if "usd" in i else i["jpy"]
        src = f'USD {money(i["usd"])} @ {fx:.2f}' if "usd" in i else ""
        rows.append(f'<tr><td class="c num">{n}</td><td>{esc(i["desc"])}<br><span class="ja">{esc(i["desc_ja"])}</span></td>'
                    f'<td class="r num">{src}</td><td class="r num">¥{jpy:,}</td></tr>')
        sub_dom += jpy if i.get("domestic") else 0
        sub_add += jpy
    tax = round(sub_dom * 0.10)
    rows.append(f'<tr><td></td><td>Consumption tax 10% (domestic charges) <span class="ja">消費税</span></td><td></td><td class="r num">¥{tax:,}</td></tr>')
    rows.append(f'<tr class="total"><td colspan="3" class="r">TOTAL 合計</td><td class="r num">¥{sub_add + tax:,}</td></tr>')
    body = (header("FREIGHT INVOICE", "運賃・諸掛り請求書", d["no"], "Invoice No. / 請求書番号")
            + f'<div class="parties">{party("Issued by / 請求元", d["issuer"], "<div class=name-ja>" + esc(d["issuer_ja"]) + "</div><div class=addr>0-0-0 Demo-cho, Koto-ku, Tokyo</div>")}'
            + f'{party("Bill to / 請求先", imp["name_en"], addr_imp(imp))}</div>'
            + '<div class="meta">'
            + f'<div><div class="lbl">Date <span class="ja">日付</span></div><div class="val num">{esc(d["date"])}</div></div>'
            + f'<div><div class="lbl">B/L No.</div><div class="val num">{esc(st["shipment"]["bl_no"])}</div></div>'
            + f'<div><div class="lbl">Supplier invoice <span class="ja">仕入書</span></div><div class="val num">{esc(st["invoice"]["id"])}</div></div></div>'
            + '<table class="grid"><colgroup><col style="width:9mm"><col style="width:95mm"><col style="width:40mm"><col style="width:38mm"></colgroup>'
            + '<thead><tr><th>No.</th><th>Item<span class="ja">項目</span></th><th>Original<span class="ja">原価</span></th><th>Amount (JPY)<span class="ja">金額</span></th></tr></thead><tbody>'
            + "".join(rows) + "</tbody></table>"
            + '<div class="note">Payment: bank transfer within 14 days. / お支払い: 14日以内にお振込みください。</div>')
    return page(body)


def tooling_invoice_page(st, d, imps, sups, fx: float) -> str:
    imp, sup = imps[st["invoice"]["importer_id"]], sups[st["invoice"]["supplier_id"]]
    body = (header("TOOLING INVOICE", "金型代金 請求書", d["no"], "Invoice No.")
            + f'<div class="parties">{party("Seller / 売主", sup["name"], addr_sup(sup))}{party("Buyer / 買主", imp["name_en"], addr_imp(imp))}</div>'
            + '<div class="meta">'
            + f'<div><div class="lbl">Date <span class="ja">日付</span></div><div class="val num">{esc(d["date"])}</div></div>'
            + f'<div><div class="lbl">Buyer PO <span class="ja">注文番号</span></div><div class="val num">{esc(d["po"])}</div></div>'
            + '<div><div class="lbl">Payment <span class="ja">支払条件</span></div><div class="val">T/T in advance</div></div></div>'
            + '<table class="grid"><colgroup><col style="width:9mm"><col style="width:120mm"><col style="width:53mm"></colgroup>'
            + '<thead><tr><th>No.</th><th>Description<span class="ja">品名</span></th><th>Amount (USD)<span class="ja">金額</span></th></tr></thead><tbody>'
            + f'<tr><td class="c num">1</td><td>{esc(d["desc"])}</td><td class="r num">{money(d["usd"])}</td></tr>'
            + f'<tr class="total"><td colspan="2" class="r">TOTAL USD 合計</td><td class="r num">{money(d["usd"])}</td></tr></tbody></table>'
            + '<div class="note">This charge is invoiced separately from the goods and is not included in any commercial invoice.<br>'
            + '本請求は製品代金とは別に請求するもので、商業送り状には含まれません。</div>'
            + f'<div class="stamp">PAID {esc(d["paid_at"])}</div>'
            + f'<div class="sign"><div class="box">Signed: (fictional) for {esc(sup["name"])}</div></div>')
    return page(body)


def foc_note_page(st, d, imps, sups) -> str:
    imp, sup = imps[st["invoice"]["importer_id"]], sups[st["invoice"]["supplier_id"]]
    value = d["qty"] * d["unit_jpy"]
    body = (header("SHIPPING NOTE — FREE OF CHARGE", "無償提供部品 出荷案内", d["no"], "Note No. / 番号")
            + f'<div class="parties">{party("From / 送り主", imp["name_en"], addr_imp(imp))}{party("To / 送り先", sup["name"], addr_sup(sup))}</div>'
            + '<div class="meta">'
            + f'<div><div class="lbl">Date <span class="ja">日付</span></div><div class="val num">{esc(d["date"])}</div></div>'
            + '<div><div class="lbl">Purpose <span class="ja">目的</span></div><div class="val">For production / 生産用</div></div>'
            + '<div><div class="lbl">Charge <span class="ja">代金</span></div><div class="val">None / 無償</div></div></div>'
            + '<table class="grid"><colgroup><col style="width:9mm"><col style="width:88mm"><col style="width:25mm"><col style="width:25mm"><col style="width:35mm"></colgroup>'
            + '<thead><tr><th>No.</th><th>Parts<span class="ja">部品</span></th><th>Qty<span class="ja">数量</span></th>'
            + '<th>Unit value<span class="ja">単価</span></th><th>Value (JPY)<span class="ja">価額</span></th></tr></thead><tbody>'
            + f'<tr><td class="c num">1</td><td>{esc(d["desc"])}</td><td class="r num">{d["qty"]:,}</td>'
            + f'<td class="r num">¥{d["unit_jpy"]:,}</td><td class="r num">¥{value:,}</td></tr></tbody></table>'
            + '<div class="note">Supplied free of charge to be built into goods we buy from you. No commercial value is charged.<br>'
            + '当社が購入する製品に組み込むため、無償で提供します。</div>')
    return page(body)


def precedent_page(st, d, imps) -> str:
    imp = imps[st["invoice"]["importer_id"]]
    rows = "".join(f'<tr><td>{esc(r["desc"])}</td><td class="c num">{esc(r["hs6"])}</td><td class="c">{esc(r["approved_by"])}</td>'
                   f'<td class="c num">{esc(r["approved_at"])}</td><td class="r num">{r["n"]}</td></tr>' for r in d["rows"])
    body = (header("CLASSIFICATION RECORD", "品目分類記録（通関業者控）", imp["code"])
            + f'<div class="parties">{party("Broker / 通関業者", d["issuer"], "<div class=name-ja>" + esc(d["issuer_ja"]) + "</div>")}'
            + f'{party("Importer / 輸入者", imp["name_en"], addr_imp(imp))}</div>'
            + f'<div class="note">Codes this broker has approved for this importer before. Printed {esc(d["date"])}. / この輸入者について過去に承認した税番。</div>'
            + '<table class="grid"><colgroup><col style="width:72mm"><col style="width:28mm"><col style="width:24mm"><col style="width:32mm"><col style="width:26mm"></colgroup>'
            + '<thead><tr><th>Description on invoice<span class="ja">インボイス品名</span></th><th>HS (6)<span class="ja">税番</span></th>'
            + '<th>Approved by<span class="ja">承認者</span></th><th>Date<span class="ja">承認日</span></th><th>Times used<span class="ja">使用回数</span></th></tr></thead>'
            + f"<tbody>{rows}</tbody></table>")
    return page(body)


def set_pages(st, imps, sups, cfg) -> list[tuple[str, str]]:
    fx, tare = cfg["fx_rate"], cfg["tare_kg_per_carton"]
    pages = [("1_invoice", invoice_page(st, imps, sups)), ("2_packing_list", packing_page(st, imps, sups, tare)),
             ("3_bill_of_lading", bl_page(st, imps, sups, tare))]
    for n, d in enumerate(st["docs"], 4):
        if d["kind"] == "freight_invoice":
            pages.append((f"{n}_freight_invoice", freight_invoice_page(st, d, imps, fx)))
        elif d["kind"] == "tooling_invoice":
            pages.append((f"{n}_tooling_invoice", tooling_invoice_page(st, d, imps, sups, fx)))
        elif d["kind"] == "foc_note":
            pages.append((f"{n}_free_parts_note", foc_note_page(st, d, imps, sups)))
        elif d["kind"] == "precedent_excerpt":
            pages.append((f"{n}_classification_record", precedent_page(st, d, imps)))
    return pages


def doc(pages: list[str], title: str) -> str:
    return mi.doc(pages, title).replace("</style>", EXTRA_CSS + "</style>", 1)


# --------------------------------------------------------------------------- answer key
def yen(v: int) -> str:
    return f"¥{v:,}"


def answer_key(truths: list[dict]) -> str:
    out = ["# Jizen document sets: answer key", "",
           "Fictional companies. FX ¥150.00/USD. Duty rates from `data/hs/codes.csv` (Japan tariff 2026-12-03).",
           "Process **A before B**: Set B reuses Set A's bolt and nut wording, so once Set A is confirmed those lines turn green.", ""]
    for t in truths:
        tot = t["totals"]
        out += [f"## {t['set']}: {t['title_en']}", f"{t['title_ja']}  ·  invoice `{t['invoice_no']}`, {t['incoterms']}", "",
                "| # | Line | Printed HS | Jizen should show | Expected code | Math | Duty rate | Taxable value | Added |", "|---|---|---|---|---|---|---|---|---|"]
        for l in t["lines"]:
            exp = l["code9"] or " or ".join(l["code9_options"])
            math = "ok" if l["math_ok"] else f"**WRONG**: {l['planted']}"
            rate = f"{l['rate_mfn'] * 100:g}%" + (f" (EPA {l['rate_epa'] * 100:g}%)" if l["rate_epa"] is not None and l["rate_epa"] < l["rate_mfn"] else "")
            out.append(f"| {l['idx'] + 1} | {l['desc']} | {l['printed_hs'] or '—'} | **{l['jizen_status']}**: {l['jizen_why']} | {exp} | {math} | {rate} | {yen(l['taxable_value_jpy'])} | {yen(l['added_jpy'])} |")
        out += ["", "**Flags and the right answers:**"]
        out += [f"- `{f['id']}` → **{f['answer']}**: {f['why']}" for f in t["flags"]]
        out += ["", f"**Money:** declared straight off the invoice the value is {yen(tot['naive_value_jpy'])}, giving consumption tax {yen(tot['naive_ctax_jpy'])}. "
                f"The correct value is **{yen(tot['value_jpy'])}**, giving duty **{yen(tot['duty_jpy'])}** and consumption tax **{yen(tot['ctax_jpy'])}**."]
        if tot["duty_with_epa_jpy"] != tot["duty_jpy"]:
            out.append(f"With a valid proof of origin the duty would be {yen(tot['duty_with_epa_jpy'])}.")
        out.append("")
    out += ["_Estimates: customs rounding is ignored (value to ¥1,000, tax to ¥100). Verify that Tokyo THC stays out of the value, and how a mould is split across shipments._", ""]
    return "\n".join(out)


# --------------------------------------------------------------------------- main
def main() -> None:
    from playwright.sync_api import sync_playwright

    cfg = json.loads((FORMS / "sets.json").read_text(encoding="utf-8"))
    imps = {i["id"]: i for i in mi.load("importers.json")}
    sups = {s["id"]: s for s in mi.load("suppliers.json")}
    for s in cfg["new_suppliers"]:
        sups.setdefault(s["id"], s)
    codes = load_codes()
    known_by: dict[str, dict] = {}
    for d in ("png", "truth"):
        (OUT / d).mkdir(parents=True, exist_ok=True)

    truths = []
    for st in cfg["sets"]:  # in order: each confirmed set teaches the next
        known = known_by.setdefault(st["invoice"]["importer_id"], load_precedents(st["invoice"]["importer_id"]))
        t = expected(st, codes, cfg["fx_rate"], cfg["consumption_tax"], known)
        truths.append(t)
        for l in t["lines"]:
            known.setdefault(norm_desc(l["desc"]), {"hs6": l["hs6"], "approved_by": "broker", "approved_at": f"in {t['set']}"})
    for t in truths:
        (OUT / "truth" / f"{t['set']}.json").write_text(json.dumps(t, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (OUT / "ANSWER_KEY.md").write_text(answer_key(truths), encoding="utf-8")

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 794, "height": 1123}, device_scale_factor=mi.DPI_SCALE)

        def load_doc(d: str) -> None:
            page.set_content(d, wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            page.wait_for_timeout(400)

        everything = []
        for st in cfg["sets"]:
            pages = set_pages(st, imps, sups, cfg)
            for name, html in pages:
                load_doc(doc([html], f"{st['id']} {name}"))
                page.locator(".page").first.screenshot(path=str(OUT / "png" / f"{st['id']}_{name}.png"))
            load_doc(doc([h for _, h in pages], st["id"]))
            page.pdf(path=str(OUT / f"{st['id']}.pdf"), format="A4", print_background=True, prefer_css_page_size=True)
            print(f"wrote out/jizen_sets/{st['id']}.pdf ({len(pages)} pages)")
            everything += [h for _, h in pages]
        load_doc(doc(everything, "Jizen document sets"))
        page.pdf(path=str(OUT / "print_pack.pdf"), format="A4", print_background=True, prefer_css_page_size=True)
        browser.close()
    print("wrote out/jizen_sets/print_pack.pdf, png/, truth/, ANSWER_KEY.md")


if __name__ == "__main__":
    main()
