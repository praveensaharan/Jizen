"""Build the printed Jizen demo invoices (PDF for printing, PNG for offline reader tests).

Run from the repo root:  .venv/bin/python -I jizen/forms/make_invoices.py
"""
from __future__ import annotations

import html
import json
import random
import sys
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

FORMS = ROOT / "jizen" / "forms"
DATA = ROOT / "jizen" / "data"
OUT = ROOT / "out" / "jizen_forms"
PNG = OUT / "png"

FONT_LINK = (
    "https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;700"
    "&family=Roboto+Mono:wght@400;500;700&family=Caveat:wght@500;600;700&family=Kalam:wght@400;700&display=swap"
)
COUNTRY = {"VN": "Vietnam", "CN": "China", "JP": "Japan"}
PACK = [("INV-HC-1207", 10), ("INV-HC-1214", 10), ("INV-SB-0388", 3)]
# The judge's pen line: invoice id -> (1-based row number, desc, hs, qty, unit, unit_price, amount)
FILLED = {
    "INV-HC-1207": (5, "Ceramic mug", "", "200", "pcs", "1.20", "240.00"),
    "INV-HC-1214": (3, "Ceramic mug", "", "150", "pcs", "1.20", "180.00"),
}
# 150 dpi A4 = 1240 px wide; CSS A4 = 794 px at 96 dpi.
DPI_SCALE = 150 / 96


def load(name: str):
    return json.loads((DATA / name).read_text(encoding="utf-8"))


def esc(s) -> str:
    return html.escape(str(s))


def fmt_qty(q) -> str:
    return f"{int(q):,}" if float(q).is_integer() else f"{q:,}"


def fmt_money(v) -> str:
    return f"{float(v):,.2f}"


def hand(text: str, rng: random.Random, align_right: bool = False) -> str:
    if not text:
        return ""
    rot = rng.uniform(-3.0, 2.0)
    dx = rng.uniform(-2.5, 0.0) if align_right else rng.uniform(0.0, 2.0)
    dy = rng.uniform(-2.5, 0.5)
    return (f'<span class="hand" style="transform: translate({dx:.1f}mm,{dy:.1f}mm) rotate({rot:.1f}deg)">'
            f"{esc(text)}</span>")


def rows_html(inv: dict, filled: tuple | None, seed: int) -> str:
    out = []
    n = 0
    for line in inv["lines"]:
        n += 1
        out.append(
            "      <tr>"
            f'<td class="c num">{n}</td>'
            f"<td>{esc(line['desc'])}</td>"
            f'<td class="c num">{esc(line.get("hs") or "")}</td>'
            f'<td class="r num">{fmt_qty(line["qty"])}</td>'
            f'<td class="c">{esc(line["unit"])}</td>'
            f'<td class="r num">{fmt_money(line["unit_price"])}</td>'
            f'<td class="r num">{fmt_money(line["amount"])}</td>'
            "</tr>"
        )
    rng = random.Random(seed)
    for b in range(inv.get("blank_rows", 0)):
        n += 1
        hint = ('<span class="hint">↓ 追加品目を記入 / write an extra item: description · qty · unit price · amount</span>'
                if b == 0 else "")
        cells = ["", "", "", "", "", ""]
        if filled and filled[0] == n:
            _, desc, hs, qty, unit, price, amt = filled
            cells = [hand(x, rng, align_right=i in (2, 4, 5)) for i, x in enumerate((desc, hs, qty, unit, price, amt))]
        out.append(
            '      <tr class="blank">'
            f'<td class="no num">{n}</td>'
            f"<td>{cells[0]}{hint}</td>"
            f'<td class="c">{cells[1]}</td>'
            f'<td class="r">{cells[2]}</td>'
            f'<td class="c">{cells[3]}</td>'
            f'<td class="r">{cells[4]}</td>'
            f'<td class="r">{cells[5]}</td>'
            "</tr>"
        )
    return "\n".join(out)


def total_html(inv: dict) -> str:
    if inv.get("print_total"):
        return ('      <tr class="total"><td colspan="6" class="lbl">TOTAL ' + esc(inv["currency"]) +
                ' <span class="ja">合計</span></td>'
                f'<td class="r num">{fmt_money(inv["total"])}</td></tr>')
    return ('      <tr class="total"><td colspan="6" class="lbl">TOTAL ' + esc(inv["currency"]) +
            ' <span class="ja">合計</span></td><td class="blankline">&nbsp;</td></tr>')


def page_html(inv: dict, importers: dict, suppliers: dict, filled: bool = False) -> str:
    imp = importers[inv["importer_id"]]
    sup = suppliers[inv["supplier_id"]]
    tpl = Template((FORMS / "invoice.html").read_text(encoding="utf-8"))
    fill = FILLED.get(inv["id"]) if filled else None
    return tpl.substitute(
        importer_code=esc(imp["code"]),
        supplier_name=esc(sup["name"]),
        supplier_city=esc(sup["city"]),
        supplier_country_name=esc(COUNTRY.get(sup["country"], sup["country"])),
        importer_name_en=esc(imp["name_en"]),
        importer_name_ja=esc(imp["name_ja"]),
        invoice_id=esc(inv["id"]),
        date=esc(inv["date"]),
        incoterms=esc(inv["incoterms"]),
        currency=esc(inv["currency"]),
        origin=esc(inv["origin"]),
        rows=rows_html(inv, fill, seed=sum(map(ord, inv["id"]))),
        total_row=total_html(inv),
    )


def doc(pages: list[str], title: str) -> str:
    css = (FORMS / "invoice.css").read_text(encoding="utf-8")
    return (
        "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
        f"<title>{esc(title)}</title>"
        "<link rel='preconnect' href='https://fonts.googleapis.com'>"
        "<link rel='preconnect' href='https://fonts.gstatic.com' crossorigin>"
        f"<link rel='stylesheet' href='{FONT_LINK}'>"
        f"<style>{css}</style></head><body>\n" + "\n".join(pages) + "\n</body></html>"
    )


def main() -> None:
    from playwright.sync_api import sync_playwright

    invoices = {i["id"]: i for i in load("invoices.json")}
    importers = {i["id"]: i for i in load("importers.json")}
    suppliers = {s["id"]: s for s in load("suppliers.json")}
    OUT.mkdir(parents=True, exist_ok=True)
    PNG.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 794, "height": 1123}, device_scale_factor=DPI_SCALE)

        def load_doc(d: str) -> None:
            page.set_content(d, wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            page.wait_for_timeout(400)

        def pdf(d: str, path: Path) -> None:
            load_doc(d)
            page.pdf(path=str(path), format="A4", print_background=True, prefer_css_page_size=True)
            print("wrote", path.relative_to(ROOT))

        def png(d: str, path: Path) -> None:
            load_doc(d)
            page.locator(".page").first.screenshot(path=str(path))
            print("wrote", path.relative_to(ROOT))

        for inv_id, inv in invoices.items():
            single = page_html(inv, importers, suppliers)
            pdf(doc([single], inv_id), OUT / f"{inv_id}.pdf")
            png(doc([single], inv_id), PNG / f"{inv_id}.png")
            if inv_id in FILLED:
                filled = page_html(inv, importers, suppliers, filled=True)
                png(doc([filled], inv_id + " filled"), PNG / f"{inv_id}_filled.png")

        pack = [page_html(invoices[i], importers, suppliers) for i, n in PACK for _ in range(n)]
        pdf(doc(pack, "Jizen print pack"), OUT / "print_pack.pdf")
        browser.close()


if __name__ == "__main__":
    main()
