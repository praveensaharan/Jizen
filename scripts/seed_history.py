"""Seed SYNTHETIC past declarations (2026-01-05 .. 2026-12-11) so the dashboard has a year of history.

All companies are fictional. The memory effect is simulated honestly: an item is asked the first time an importer
declares it in the year (amber), and passes (green) after that. Payments outside the invoice follow addons.json:
Minami's mould (2026-10-20, ¥1.8M) is added on the next Brightway shipment; free IC chips (¥320k) from late November.
Usage: .venv/bin/python -I scripts/seed_history.py [--reset]   (--reset removes previously seeded history first)
"""
from __future__ import annotations

import hashlib
import random
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from itsumono.config import load_settings  # noqa: E402
from jizen.data import JST, fmt_hs, load_importers, load_suppliers  # noqa: E402
from jizen.graph import make_graph  # noqa: E402
from jizen.history import History  # noqa: E402
from jizen.models import (AlignedLine, Check, ConfirmRequest, Declaration, Flag, FlagDecision, LineDecision,  # noqa: E402
                          LineResult)
from jizen.resolver import _cand  # noqa: E402

R = random.Random(20261212)
CATALOG = {  # importer -> supplier -> [(desc, hs6, unit price USD, qty range)]
    "kirari": {
        "hanoi_craft": [("Stoneware mug 350ml", "691200", 1.10, (200, 600)), ("Porcelain dinner plate 25cm", "691110", 2.40, (100, 400)),
                        ("Bamboo cutting board 30cm", "441911", 3.20, (80, 250)), ("Glass tumbler 300ml", "701337", 0.85, (200, 800)),
                        ("Stoneware salad bowl 20cm", "691200", 1.90, (100, 300)), ("Bamboo chopsticks set", "441919", 0.55, (300, 900))],
        "ningbo_evergreen": [("Stainless vacuum bottle 500ml", "961700", 4.80, (100, 400)), ("Cotton tote bag", "420222", 1.60, (200, 600)),
                             ("Cotton tea towel", "630291", 0.70, (300, 900)), ("Silicone baking mat", "392410", 1.90, (100, 300)),
                             ("Glass carafe 1L", "701349", 3.40, (60, 200)), ("Stainless cutlery set", "821520", 5.20, (60, 200))],
    },
    "minami": {
        "shenzhen_brightway": [("USB-C cable 1m", "854442", 0.62, (2000, 8000)), ("AC adapter 65W", "850440", 7.80, (500, 1500)),
                               ("Li-ion battery pack 3.7V 2000mAh", "850760", 2.95, (1000, 3000)), ("LED module 12V", "853951", 1.40, (800, 2500)),
                               ("Bluetooth module", "851762", 3.60, (500, 2000)), ("Cooling fan 40mm", "841459", 1.15, (500, 2000)),
                               ("Silicone keypad", "401699", 0.38, (2000, 6000))],
    },
    "aoba": {
        "ningbo_evergreen": [("Ceramic coffee cup", "691200", 1.30, (200, 600)), ("Porcelain espresso cup", "691110", 1.50, (100, 300)),
                             ("Paper cup 8oz", "482369", 0.04, (10000, 30000)), ("Wooden stirrer", "441990", 0.01, (20000, 60000)),
                             ("Paper straw", "482390", 0.012, (20000, 50000))],
    },
}
TERMS = {"hanoi_craft": "FOB Haiphong", "ningbo_evergreen": "FOB Ningbo", "shenzhen_brightway": "FOB Shenzhen"}
PREFIX = {"hanoi_craft": "HC", "ningbo_evergreen": "NE", "shenzhen_brightway": "SB"}
PER_MONTH = {"kirari": 2, "minami": 2, "aoba": 1}
BROKERS = ["田中"] * 6 + ["佐藤"] * 3 + ["鈴木"]
ADDONS = [  # (importer, supplier, kind, label_ja, label_en, amount, paid_at, ref, mof_case)
    ("minami", "shenzhen_brightway", "mould", "金型代金", "mould cost", 950_000, date(2026, 3, 9), "PO-7012", "MOF 輸入事後調査 事例4"),
    ("minami", "shenzhen_brightway", "mould", "金型代金", "mould cost", 1_800_000, date(2026, 10, 20), "PO-7781", "MOF 輸入事後調査 事例4"),
]


def workday(d: date) -> date:
    while d.weekday() >= 5:
        d += timedelta(days=1)
    return d


def build() -> list[tuple[Declaration, ConfirmRequest, str]]:
    imps, sups = load_importers(), load_suppliers()
    # Items already approved last year are known from day one; the rest appear as new products during the year.
    seen: dict[str, set[str]] = {i: {it[0] for sup in CATALOG[i].values() for it in sup[:3]} for i in CATALOG}
    launch = {"Stoneware salad bowl 20cm": 4, "Bamboo chopsticks set": 6, "Glass carafe 1L": 8, "Stainless cutlery set": 11,
              "Cooling fan 40mm": 5, "Silicone keypad": 9, "Bluetooth module": 3, "Wooden stirrer": 7, "Paper straw": 10}
    pending_addons = list(ADDONS)
    out = []
    n_inv = {k: 100 for k in PREFIX}
    for month in range(1, 13):
        for imp_id, per in PER_MONTH.items():
            for k in range(per):
                day = workday(date(2026, month, min(28, 3 + k * 13 + R.randint(0, 6))))
                if day >= date(2026, 12, 11):
                    continue
                at = datetime(day.year, day.month, day.day, R.randint(9, 16), R.choice([0, 10, 20, 30, 40, 50]), tzinfo=JST)
                sup_id = R.choice(list(CATALOG[imp_id]))
                pool = [it for it in CATALOG[imp_id][sup_id] if launch.get(it[0], 1) <= month]
                items = R.sample(pool, k=min(len(pool), R.randint(2, 5)))
                fx = round(R.uniform(146.5, 156.5), 2)
                lines, decisions = [], []
                for idx, (desc, hs6, price, (lo, hi)) in enumerate(items):
                    qty = float(R.randrange(lo, hi + 1, 50 if hi < 5000 else 500))
                    amount = round(qty * price, 2)
                    new = desc not in seen[imp_id] or R.random() < 0.06  # a few lines are asked anyway (misread, code conflict)
                    seen[imp_id].add(desc)
                    al = AlignedLine(desc=desc, desc_b=None, qty=qty, qty_b=qty, unit="pcs", unit_price=price, unit_price_b=price,
                                     amount=amount, amount_b=amount, hs=fmt_hs(hs6).replace(".", ""), origin=sups[sup_id].country,
                                     row=idx + 1, handwritten=False, num_agree=True, word_agree=True)
                    if new:
                        c = _cand(hs6, "vector", score=0.71, reason="proposed from the HS text; broker confirmed")
                        status, opts, q_ja, q_en = "amber", [hs6], "この品目の分類を選んでください", "Choose the classification for this item"
                        decisions.append(LineDecision(idx=idx, hs=hs6))
                    else:
                        c = _cand(hs6, "precedent", score=1.0, reason=f"approved for '{desc}'")
                        status, opts, q_ja, q_en = "green", [], None, None
                    lines.append(LineResult(idx=idx, aligned=al, candidates=[c], status=status, question_ja=q_ja, question_en=q_en,
                                            options=opts, checks=[Check(id="math", ok=True, msg_ja="数量×単価=金額 ✓", msg_en="qty × price = amount ✓")],
                                            value_jpy=round(amount * fx)))
                flags, answers = [], []
                flags.append(Flag(id="cif", status="amber", title_ja="FOB条件: 運賃・保険料の加算", title_en="FOB invoice: add freight and insurance",
                                  question_ja="日本の課税価格はCIF。運賃と保険料を加算しましたか？",
                                  question_en="Japan values imports on a CIF basis. Freight and insurance added?",
                                  answers=[{"id": "added", "ja": "加算済み", "en": "Added"}, {"id": "na", "ja": "該当なし", "en": "Not applicable"}]))
                answers.append(FlagDecision(id="cif", answer="added"))
                for a in list(pending_addons):
                    if a[0] == imp_id and a[1] == sup_id and a[6] <= day:
                        pending_addons.remove(a)
                        flags.append(Flag(id=f"addon:{a[2]}", status="amber", title_ja=f"インボイス外の支払い: {a[3]}",
                                          title_en=f"Paid outside the invoice: {a[4]}",
                                          question_ja=f"この仕入先に{a[3]} ¥{a[5]:,} を別途支払っています ({a[6]}, {a[7]})。課税価格に加算しますか？",
                                          question_en=f"You paid this supplier ¥{a[5]:,} ({a[4]}) outside the invoice ({a[6]}, {a[7]}). Add it to the taxable value?",
                                          answers=[{"id": "add", "ja": "加算する", "en": "Add"}, {"id": "already", "ja": "加算済み", "en": "Already added"},
                                                   {"id": "unrelated", "ja": "本件と無関係", "en": "Not for these goods"}],
                                          amount_jpy=a[5], evidence={"ref": a[7], "paid_at": str(a[6]), "mof_case": a[8]}))
                        answers.append(FlagDecision(id=f"addon:{a[2]}", answer="add"))
                if imp_id == "minami" and sup_id == "shenzhen_brightway" and day >= date(2026, 11, 28):
                    flags.append(Flag(id="addon:free_parts", status="amber", title_ja="インボイス外の支払い: 無償提供部品",
                                      title_en="Paid outside the invoice: parts supplied free of charge",
                                      question_ja="ICチップを仕入先へ無償で提供しています (¥320,000)。課税価格に加算しますか？",
                                      question_en="You sent IC chips to this supplier free of charge (¥320,000). Add them to the taxable value?",
                                      answers=[{"id": "add", "ja": "加算する", "en": "Add"}, {"id": "already", "ja": "加算済み", "en": "Already added"}],
                                      amount_jpy=320_000, evidence={"ref": "SHIP-1128", "paid_at": "2026-11-28", "mof_case": "MOF 輸入事後調査 事例3"}))
                    answers.append(FlagDecision(id="addon:free_parts", answer="add"))
                n_inv[sup_id] += R.randint(3, 9)
                inv = f"INV-{PREFIX[sup_id]}-{n_inv[sup_id]:04d}"
                h = hashlib.sha256(f"{imp_id}{at.isoformat()}{inv}".encode()).hexdigest()
                d = Declaration(decl_id=f"{imp_id}-{at:%Y%m%d%H%M%S}-{h[:6]}", importer=imps[imp_id], supplier=sups[sup_id], invoice_no=inv,
                                currency="USD", incoterms=TERMS[sup_id], fx_rate=fx, total=round(sum(l.aligned.amount for l in lines), 2),
                                received_at=at, lines=lines, flags=flags, source_hash=h, duplicate=False, readers_ok=2,
                                timings_ms={"read": R.randint(5200, 7400), "resolve": R.randint(150, 4200), "total": R.randint(6000, 11000)})
                broker = R.choice(BROKERS)
                out.append((d, ConfirmRequest(broker=broker, decisions=decisions, flags=answers), broker))
    return out


def main() -> int:
    s = load_settings()
    g = make_graph(s)
    h = History(g)
    if "--reset" in sys.argv and hasattr(g, "_run"):
        g._run("MATCH (d:Declaration) WHERE d.seeded = true DETACH DELETE d")
        print("removed previous seeded history")
    items = build()
    h.save_many(items)
    total = sum(sum(l.value_jpy or 0 for l in d.lines) for d, _, _ in items)
    print(f"seeded {len(items)} synthetic declarations, goods value ¥{total:,}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
