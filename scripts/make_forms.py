"""Build printable order sheets, the helper pack, test-set truth and rendered handwritten photos.

Run:  .venv/bin/python -I scripts/make_forms.py
"""
from __future__ import annotations

import html
import io
import json
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from itsumono.data import load_catalog, load_customers, load_history  # noqa: E402
from itsumono.models import SKU  # noqa: E402

TEMPLATES = ROOT / "templates"
OUT = ROOT / "out" / "forms"
TESTSET = ROOT / "testset"
CUSTOMER = "sakura"
FONT_LINK = (
    "https://fonts.googleapis.com/css2?family=Noto+Sans+JP:wght@400;500;700"
    "&family=Yomogi&family=Zen+Kurenaido&family=Klee+One:wght@400;600&display=swap"
)
HAND_FONTS = ["Yomogi", "Zen Kurenaido", "Klee One"]


# --------------------------------------------------------------------------- data
def sheet_rows(customer_id: str, n: int = 12) -> list[SKU]:
    """Customer's top n SKUs by frequency in history; ties broken by code."""
    cat = load_catalog()
    freq = Counter(
        l["sku"] for o in load_history() if o["customer_id"] == customer_id for l in o["lines"]
    )
    ranked = sorted(freq, key=lambda c: (-freq[c], c))
    return [cat[c] for c in ranked if c in cat][:n]


# printed: {sku: qty}; free: (text, sku, qty, unit-or-None)
# Free text is exactly what the writer writes. 白いの is sakura's unconfirmed nickname for 白菜 (V-001).
SCRIPTS: dict[int, dict] = {
    # ---- helper (Japanese) 01-10
    1: dict(printed={"B-001": 3, "V-003": 2, "Z-001": 2},
            free=[("白いの 3", "V-001", 3, None), ("生中樽 2", "B-004", 2, None), ("上撰 1箱", "S-017", 1, "case")]),
    2: dict(printed={"M-001": 5, "V-005": 3, "F-001": 2, "B-020": 2},
            free=[("キャベ 4玉", "V-004", 4, "piece"), ("ナンコツ 2", "M-017", 2, None)]),
    3: dict(printed={"B-004": 2, "M-012": 2, "V-002": 4},
            free=[("白いの 2", "V-001", 2, None), ("ねぎ 1.5", "V-003", 1.5, None), ("ウーロン 3", "B-020", 3, None)]),
    4: dict(printed={"S-001": 2, "Z-001": 3, "M-001": 4},
            free=[("むぎ焼酎 2", "S-011", 2, None), ("大びん 1ケース", "B-002", 1, "case")]),
    5: dict(printed={"B-001": 4, "F-001": 1, "V-004": 5},
            free=[("たまねぎ 3", "V-005", 3, None), ("割りばし 1箱", "C-001", 1, "case"), ("ささみ 2", "M-003", 2, None)]),
    6: dict(printed={"V-005": 5, "M-001": 6},
            free=[("白いの 4", "V-001", 4, None), ("だいこん 2", "V-002", 2, None), ("ほたて 1kg", "M-036", 1, "kg")]),
    7: dict(printed={"B-004": 3, "V-003": 2, "M-012": 1.5, "B-020": 2},
            free=[("中瓶 2ケース", "B-001", 2, "case"), ("ポン酢 1", "G-032", 1, None)]),
    8: dict(printed={"S-001": 1, "V-004": 3, "Z-001": 2},
            free=[("白いの 2", "V-001", 2, None), ("レモン箱 1", "F-001", 1, None), ("シソ 2袋", "V-041", 2, "bag")]),
    9: dict(printed={"B-001": 2, "M-001": 3, "V-005": 4, "F-001": 2},
            free=[("氷 2", "Z-029", 2, None), ("上撰 2", "S-017", 2, None)]),
    10: dict(printed={"B-004": 1, "M-012": 2, "V-002": 3},
             free=[("白いの 5", "V-001", 5, None), ("ハイボール 3", "S-001", 3, None), ("軟骨 1.5", "M-017", 1.5, None)]),
    # ---- builder (English / katakana) 11-20
    11: dict(printed={"B-004": 2, "V-005": 4},
             free=[("lemon box x1", "F-001", 1, "case"), ("ハイボール ×3", "S-001", 3, None)]),
    12: dict(printed={"B-001": 3, "M-001": 5, "V-002": 2},
             free=[("green onion 2kg", "V-003", 2, "kg"), ("ウーロン茶 2ケース", "B-020", 2, "case")]),
    13: dict(printed={"Z-001": 2, "V-004": 4},
             free=[("pork belly 1.5kg", "M-012", 1.5, "kg"), ("ジンジャーエール 1ケース", "B-019", 1, "case")]),
    14: dict(printed={"S-001": 2, "F-001": 1, "B-004": 3},
             free=[("white radish 3", "V-002", 3, None), ("フライドポテト 2袋", "Z-003", 2, "bag")]),
    15: dict(printed={"M-012": 2, "V-005": 3, "B-020": 2},
             free=[("chicken thigh 4kg", "M-001", 4, "kg"), ("ナマ樽 1", "B-004", 1, None)]),
    16: dict(printed={"B-001": 2, "V-003": 1.5},
             free=[("edamame 2 bags", "Z-004", 2, "bag"), ("シロイノ 2", "V-001", 2, None), ("ポン酢 1ケース", "G-032", 1, "case")]),
    17: dict(printed={"Z-001": 3, "V-004": 2, "M-001": 3},
             free=[("tonkatsu sauce x1", "G-031", 1, None), ("レモンバコ 2", "F-001", 2, None)]),
    18: dict(printed={"B-004": 1, "S-001": 3, "F-001": 2},
             free=[("sake (jousen) 2", "S-017", 2, None)]),
    19: dict(printed={"B-001": 4, "M-012": 3, "V-002": 3, "V-005": 2},
             free=[("eggs M 1 case", "M-047", 1, "case"), ("ネギ 1kg", "V-003", 1, "kg")]),
    20: dict(printed={"V-004": 5, "B-020": 3},
             free=[("shiroino 3", "V-001", 3, None), ("ハイボール 2", "S-001", 2, None), ("plastic wrap 1 case", "C-008", 1, "case")]),
    # ---- rendered (handwriting fonts) 21-30
    21: dict(printed={"B-001": 3, "V-005": 4, "Z-001": 2},
             free=[("白いの 3", "V-001", 3, None), ("生中樽 2", "B-004", 2, None)]),
    22: dict(printed={"M-001": 5, "F-001": 2, "V-004": 4},
             free=[("ハイボール 2", "S-001", 2, None), ("ウーロン 3", "B-020", 3, None)]),
    23: dict(printed={"B-004": 2, "M-012": 2, "V-002": 3},
             free=[("ねぎ 2kg", "V-003", 2, "kg"), ("白いの 1", "V-001", 1, None)]),
    24: dict(printed={"S-001": 1, "Z-001": 3},
             free=[("中瓶 4", "B-001", 4, None), ("レモン箱 2", "F-001", 2, None), ("むぎ焼酎 1", "S-011", 1, None)]),
    25: dict(printed={"V-003": 1.5, "V-005": 3, "M-001": 4},
             free=[("から揚げ 3", "Z-001", 3, None), ("ポテト 2", "Z-003", 2, None)]),
    26: dict(printed={"B-001": 2, "B-020": 2, "V-004": 3, "F-001": 1},
             free=[("白いの 2", "V-001", 2, None), ("上撰 2", "S-017", 2, None)]),
    27: dict(printed={"M-012": 2, "V-002": 2, "S-001": 2},
             free=[("鳥もも 5", "M-001", 5, None), ("ささみ 1", "M-003", 1, None), ("たまねぎ 3", "V-005", 3, None)]),
    28: dict(printed={"B-004": 3, "Z-001": 2},
             free=[("だいこん 3", "V-002", 3, None), ("ほっけ 2", "M-031", 2, None)]),
    29: dict(printed={"B-001": 3, "V-005": 2, "V-003": 1},
             free=[("白いの 4", "V-001", 4, None), ("キャベ 5", "V-004", 5, None), ("割りばし 1", "C-001", 1, None)]),
    30: dict(printed={"M-001": 3, "F-001": 2, "B-020": 2},
             free=[("生中樽 2", "B-004", 2, None), ("ハイボール 3", "S-001", 3, None), ("上撰 1", "S-017", 1, None)]),
}


def writer_of(i: int) -> str:
    return "helper" if i <= 10 else "builder" if i <= 20 else "rendered"


def day_of(i: int) -> int:
    """Each writer group spreads across days 1-5, two forms per day (six per day overall)."""
    return (i - 1) % 5 + 1


def build_truth(i: int, rows: list[SKU]) -> dict:
    cat = load_catalog()
    sc = SCRIPTS[i]
    lines = []
    for r in rows:  # printed rows in sheet order
        if r.code in sc["printed"]:
            lines.append({"row_type": "printed", "text": r.name_ja, "sku": r.code,
                          "qty": sc["printed"][r.code], "unit": None})
    assert len(lines) == len(sc["printed"]), f"form {i}: printed SKU not on sheet"
    for text, sku, qty, unit in sc["free"]:
        lines.append({"row_type": "free", "text": text, "sku": sku, "qty": qty, "unit": unit})
    for l in lines:
        assert l["qty"] <= cat[l["sku"]].stock
    return {"form": i, "customer_id": CUSTOMER, "writer": writer_of(i), "day": day_of(i), "lines": lines}


# --------------------------------------------------------------------------- html
def esc(s: str) -> str:
    return html.escape(s, quote=True)


def fill(template: str, **kw: str) -> str:
    for k, v in kw.items():
        template = template.replace("{{" + k + "}}", v)
    return template


def doc(body: str, extra_css: str = "") -> str:
    css = (TEMPLATES / "sheet.css").read_text(encoding="utf-8")
    return (f'<!doctype html><html lang="ja"><head><meta charset="utf-8">'
            f'<link rel="stylesheet" href="{FONT_LINK}"><style>{css}{extra_css}</style></head><body>{body}</body></html>')


def hw(text: str, rng: random.Random, font: str, size: float, dx=(0, 0), dy=(0, 0), rot=2.2) -> str:
    x = rng.uniform(*dx)
    y = rng.uniform(*dy)
    r = rng.uniform(-rot, rot)
    s = size * rng.uniform(0.92, 1.1)
    return (f'<span class="hw" style="font-family:\'{font}\',cursive;font-size:{s:.1f}pt;color:#1b2a4a;'
            f'transform:translate({x:.1f}px,{y:.1f}px) rotate({r:.2f}deg)">{esc(text)}</span>')


def sheet_html(customer_id: str = CUSTOMER, rows: list[SKU] | None = None, n_other: int = 4,
               written: dict | None = None, formno: str = "", seed: int = 0,
               blank_customer: bool = False, template: str = "order_sheet.html") -> str:
    """One A4 sheet. `written` = {"printed": {code: qty}, "free": [text,...], "font": name} overlays handwriting."""
    cust = load_customers()[customer_id]
    rows = rows if rows is not None else sheet_rows(customer_id)
    rng = random.Random(seed)
    font = (written or {}).get("font", HAND_FONTS[0])
    row_html = []
    for k, s in enumerate(rows, 1):
        qty_cell = ""
        if written and s.code in written["printed"]:
            q = written["printed"][s.code]
            qty_cell = hw(f"{q:g}", rng, font, 24, dx=(-8, 8), dy=(-3, 3), rot=3)
        row_html.append(
            f'<tr><td class="no">{k}</td><td class="name"><div class="code">{esc(s.code)}</div>'
            f'<div class="ja">{esc(s.name_ja)}</div><div class="en">{esc(s.name_en)}</div></td>'
            f'<td class="qty" style="text-align:center">{qty_cell}</td></tr>')
    other_html = []
    for k in range(n_other):
        cell = ""
        if written and k < len(written["free"]):
            cell = hw(written["free"][k], rng, font, 19, dx=(2, 22), dy=(-3, 3), rot=1.8)
        other_html.append(f'<tr><td class="no">{"①②③④⑤⑥"[k]}</td><td>{cell}</td></tr>')
    fn = ""
    if formno:
        fn = hw(formno, rng, font, 17, dx=(-2, 4), dy=(-1, 2), rot=3)
        fn = f'<span class="hw-wrap" style="position:absolute;left:19mm;top:4.5mm">{fn}</span>'
    return fill((TEMPLATES / template).read_text(encoding="utf-8"),
                CUSTOMER_NAME="" if blank_customer else esc(cust.name),
                CUSTOMER_CODE="" if blank_customer else esc(cust.code),
                FORMNO=fn, ROWS="\n".join(row_html), OTHER="\n".join(other_html))


def script_page(i: int, rows: list[SKU], lang: str) -> str:
    sc = SCRIPTS[i]
    cat = load_catalog()
    ja = lang == "ja"
    trs = []
    for k, r in enumerate(rows, 1):
        if r.code in sc["printed"]:
            q = sc["printed"][r.code]
            nm = (f'{esc(r.name_ja)}<span class="en">{esc(r.name_en)}</span>' if ja
                  else f'{esc(r.name_en)}<span class="en">{esc(r.name_ja)}</span>')
            trs.append(f'<tr><td class="n">{k}</td><td>{nm}</td><td class="q">{q:g}</td></tr>')
    frees = "".join(
        f'<div class="free">{esc(t)}<small>{("意味 / means" if ja else "means")}: {esc(cat[s].name_ja)} / {esc(cat[s].name_en)}</small></div>'
        for t, s, _q, _u in sc["free"])
    fn = f"{i:02d}"
    if ja:
        return f'''<section class="page hp">
<div class="top"><div class="t">台本 / Script<small>この通りに書いてください。 Please write exactly as shown.</small></div><div class="big">{fn}</div></div>
<h2>1. 用紙の右上に番号を書く<small>Write the form number in the top-right corner</small></h2>
<div class="box" style="margin-top:0">「用紙No.」の欄に <b>{fn}</b> と書いてください。 / Write <b>{fn}</b> in the “Form no.” box.</div>
<h2>2. 印刷された欄に数量を書く<small>Write these quantities in the printed rows</small></h2>
<table class="t"><thead><tr><th>No.</th><th>品名 / Item（用紙の行）</th><th>書く数量 / Write</th></tr></thead><tbody>{"".join(trs)}</tbody></table>
<div class="tips">数字だけで構いません。ほかの欄は空けたままにしてください。 / Numbers only. Leave the other rows empty.</div>
<h2>3. 「その他」欄に書く<small>Write these in the “Other” lines, top to bottom</small></h2>
{frees}
<div class="tips">書き方は普段どおりで構いません。居酒屋の忙しいときのつもりで、少し急いで書いてください。<br>
<span style="color:#666;font-size:8.5pt">Write the way you normally would, as if busy. Keep each line on its own row.</span><br>
撮影後のファイル名 / File name: <b>form_{fn}.jpg</b></div>
</section>'''
    return f'''<section class="page hp">
<div class="top"><div class="t">Builder script / 台本<small>Write the lines exactly as shown, in your own natural handwriting.</small></div><div class="big">{fn}</div></div>
<h2>1. Write the form number<small>top-right “Form no.” box</small></h2>
<div class="box" style="margin-top:0">Write <b>{fn}</b> in the “Form no.” box.</div>
<h2>2. Quantities in the printed rows</h2>
<table class="t"><thead><tr><th>No.</th><th>Item (row on the sheet)</th><th>Write</th></tr></thead><tbody>{"".join(trs)}</tbody></table>
<div class="tips">Numbers only. Leave the other rows empty.</div>
<h2>3. “Other” lines<small>top to bottom, one line each</small></h2>
{frees}
<div class="tips">File name after photographing: <b>form_{fn}.jpg</b></div>
</section>'''


def helper_instructions() -> str:
    items = [
        ("普段どおり、忙しい居酒屋のスタッフになったつもりで自然に書いてください。", "Write naturally, the way a busy izakaya staff member would."),
        ("いつも使っているペンを使ってください。", "Use the pen you normally use."),
        ("台本ごとに用紙を1枚使ってください（1台本＝1枚）。", "One sheet per script."),
        ("用紙の右上の「用紙No.」欄に、台本の番号（01〜10）を書いてください。", "Write the form number (01–10) in the corner of the sheet."),
        ("書き終えた用紙は、明るい場所で平らに置いて、真上から撮影してください。難しい場合は依頼者が撮影します。",
         "Photograph each sheet flat in good light. If that is difficult, the requester will do it."),
        ("ファイル名は form_01.jpg ～ form_10.jpg にします。", "The files will be named form_01.jpg … form_10.jpg."),
    ]
    lis = "".join(f'<li>{esc(a)}<span class="en">{esc(b)}</span></li>' for a, b in items)
    return f'''<section class="page hp">
<div class="top"><div class="t">手書き注文書 ご協力のお願い<small>Handwritten order sheets — a request for your help</small></div><div class="big" style="font-size:22pt">1/10</div></div>
<div class="lead">お忙しいところ恐れ入ります。居酒屋さくらから卸会社（株式会社みなと食品）へ送るFAX注文書を、10枚手書きしていただきます。
各ページの「台本」に従って、数量と品名を書き込んでください。（登場する会社・お店はすべて架空です。）<br>
<span style="color:#555;font-size:9pt">Thank you for helping. You will handwrite 10 FAX order sheets from the izakaya Sakura to the wholesaler Minato Foods, following one script page per sheet. All companies and shops are fictional.</span></div>
<ol>{lis}</ol>
<div class="box"><b>この冊子の構成 / What is in this pack</b><br>
1ページ目：このご案内 ／ 2〜11ページ：台本 01〜10 ／ 12〜23ページ：書き込み用の注文書 12枚（10枚＋予備2枚）<br>
<span style="color:#555">Page 1: these instructions · Pages 2–11: scripts 01–10 · Pages 12–23: 12 blank order sheets (10 + 2 spares)</span></div>
</section>'''


def builder_instructions() -> str:
    return '''<section class="page hp">
<div class="top"><div class="t">Builder forms 11–20<small>Handwritten by the builder: English and katakana</small></div><div class="big" style="font-size:22pt">11–20</div></div>
<div class="lead">Write the ten sheets below on the 12 blank sakura order sheets (or any spare sheets). One sheet per script, number in the corner,
photograph flat in good light, save as form_11.jpg … form_20.jpg. These scripts use English and katakana, which the Japanese helper's set does not.</div>
</section>'''


# --------------------------------------------------------------------------- render
def render(html_doc: str, pdf_path: Path | None = None, shots: list[tuple[str, Path]] | None = None) -> None:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 794, "height": 1123}, device_scale_factor=2)
        page.set_content(html_doc, wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(400)
        if pdf_path:
            pdf_path.parent.mkdir(parents=True, exist_ok=True)
            page.pdf(path=str(pdf_path), format="A4", print_background=True, prefer_css_page_size=True)
        for selector, path in shots or []:
            path.parent.mkdir(parents=True, exist_ok=True)
            page.locator(selector).screenshot(path=str(path))
        browser.close()


def render_shots(items: list[tuple[str, Path]]) -> None:
    """Each item: (single-page html doc, png path). One browser, one page per item."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch(args=["--no-sandbox"])
        page = browser.new_page(viewport={"width": 794, "height": 1123}, device_scale_factor=2)
        for html_doc, path in items:
            page.set_content(html_doc, wait_until="networkidle")
            page.evaluate("document.fonts.ready")
            page.wait_for_timeout(300)
            path.parent.mkdir(parents=True, exist_ok=True)
            page.locator(".page").first.screenshot(path=str(path))
        browser.close()


def degrade(png_path: Path, seed: int) -> None:
    """Fax/phone-photo look: rotate +-3 deg, slight blur, vignette, JPEG q70 round trip, saved as PNG."""
    from PIL import Image, ImageChops, ImageFilter
    rng = random.Random(seed)
    im = Image.open(png_path).convert("RGB")
    im = im.resize((im.width * 1600 // im.height, 1600), Image.LANCZOS)
    angle = rng.choice([-1, 1]) * rng.uniform(1.0, 3.0)
    im = im.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=(228, 226, 220))
    im = im.filter(ImageFilter.GaussianBlur(rng.uniform(0.6, 1.1)))
    # soft uneven lighting: darker toward one corner
    w, h = im.size
    grad = Image.linear_gradient("L").resize((w, h)).rotate(rng.uniform(0, 360), expand=False, fillcolor=128)
    grad = grad.point(lambda v: 255 - int((v / 255) * 26))
    im = ImageChops.multiply(im, Image.merge("RGB", (grad, grad, grad)))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=70)
    Image.open(io.BytesIO(buf.getvalue())).convert("RGB").save(png_path, optimize=True)


# --------------------------------------------------------------------------- main
def builder_md(truths: dict[int, dict]) -> str:
    out = ["# Builder forms 11-20 (English / katakana)", "",
           "Write each script on a blank sakura order sheet (use `out/forms/blank_sheet.pdf` or spares from the helper pack).",
           "One sheet per script, form number in the corner box, photograph flat in good light, save as `testset/photos/form_NN.jpg`.",
           "Printed rows: write the quantity in the box. Free lines: write the text exactly as shown on the next free `その他` line.", ""]
    for i in range(11, 21):
        t = truths[i]
        out += [f"## Form {i} (day {t['day']})", "", "| Where | Write | Meaning |", "|---|---|---|"]
        for l in t["lines"]:
            cat = load_catalog()[l["sku"]]
            if l["row_type"] == "printed":
                out.append(f"| printed row: {l['text']} | {l['qty']:g} | {cat.name_en} |")
            else:
                out.append(f"| その他 line | {l['text']} | {cat.name_en} ({cat.name_ja}) |")
        out.append("")
    return "\n".join(out)


def main() -> None:
    rows = sheet_rows(CUSTOMER)
    OUT.mkdir(parents=True, exist_ok=True)
    (TESTSET / "truth").mkdir(parents=True, exist_ok=True)
    (TESTSET / "photos").mkdir(parents=True, exist_ok=True)
    (TESTSET / "scripts").mkdir(parents=True, exist_ok=True)

    truths = {i: build_truth(i, rows) for i in range(1, 31)}
    for i, t in truths.items():
        (TESTSET / "truth" / f"form_{i:02d}.json").write_text(
            json.dumps(t, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    render(doc(sheet_html()), OUT / "sakura_order_sheet.pdf")
    render(doc(sheet_html(n_other=2, template="slip.html")), OUT / "tomorrow_slip.pdf")
    render(doc(sheet_html(rows=rows, blank_customer=True)), OUT / "blank_sheet.pdf")

    helper = [helper_instructions()] + [script_page(i, rows, "ja") for i in range(1, 11)] \
        + [sheet_html() for _ in range(12)]
    render(doc("".join(helper)), OUT / "helper_pack.pdf")

    builder = [builder_instructions()] + [script_page(i, rows, "en") for i in range(11, 21)]
    render(doc("".join(builder)), OUT / "builder_pack.pdf")
    (TESTSET / "scripts" / "form_11-20.md").write_text(builder_md(truths), encoding="utf-8")

    items = []
    for i in range(21, 31):
        sc = SCRIPTS[i]
        written = {"printed": sc["printed"], "free": [f[0] for f in sc["free"]],
                   "font": HAND_FONTS[(i - 21) % 3]}
        items.append((doc(sheet_html(rows=rows, written=written, formno=f"{i}", seed=i)),
                      TESTSET / "photos" / f"form_{i}.png"))
    render_shots(items)
    for i in range(21, 31):
        degrade(TESTSET / "photos" / f"form_{i}.png", seed=i)
    print("done: 5 PDFs, 30 truth files, 10 PNGs, form_11-20.md")


if __name__ == "__main__":
    main()
