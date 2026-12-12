"""Bundled sample invoices, so anyone can try Jizen without printing or a phone."""
from __future__ import annotations

from pathlib import Path

DIR = Path(__file__).resolve().parent / "static" / "samples"

SAMPLES = [
    {"id": "kirari-1207", "importer_id": "kirari",
     "title_ja": "① きらり雑貨: 手書きで1品追加 (新しい品目 → 質問)",
     "title_en": "1. Kirari Zakka: one item added by hand (new item → a question)"},
    {"id": "kirari-1214", "importer_id": "kirari",
     "title_ja": "② きらり雑貨: 次の便、同じ言葉 (①で承認すると緑に)",
     "title_en": "2. Kirari Zakka: next shipment, same words (green once ① is approved)"},
    {"id": "minami-0388", "importer_id": "minami",
     "title_ja": "③ ミナミ電子: インボイス外の金型代 ¥1.8M (84%のケース)",
     "title_en": "3. Minami Denshi: ¥1.8M mould cost paid outside the invoice (the 84% case)"},
    {"id": "set-a", "importer_id": "minami", "truth": "out/jizen_sets/truth/SET-A.json",
     "title_ja": "④ ミナミ電子: FOB条件、運賃・保険料が未加算 + 新しい仕入先の金具",
     "title_en": "4. Minami: FOB invoice, freight and insurance not in the value + new hardware supplier"},
    {"id": "set-b", "importer_id": "minami", "truth": "out/jizen_sets/truth/SET-B.json",
     "title_ja": "⑤ ミナミ電子: 仕入先の税番 8542.31 ≠ 承認済み 8517.62 + 原産地証明なしでEPA希望",
     "title_en": "5. Minami: supplier code 8542.31 vs approved 8517.62 + EPA rate requested without proof of origin"},
    {"id": "set-c", "importer_id": "minami", "truth": "out/jizen_sets/truth/SET-C.json",
     "title_ja": "⑥ ミナミ電子: 計算誤り 8,700 vs 7,800 + 金型 ¥1.8M・無償部品 ¥320k",
     "title_en": "6. Minami: arithmetic error + mould and free parts outside the invoice"},
]


def list_samples() -> list[dict]:
    return [{k: v for k, v in dict(s, thumb=f"/static/samples/{s['id']}.png").items() if k != "truth"}
            for s in SAMPLES if (DIR / f"{s['id']}.png").is_file()]


def load_sample(sample_id: str) -> bytes:
    if sample_id not in {s["id"] for s in SAMPLES}:
        raise KeyError(sample_id)
    return (DIR / f"{sample_id}.png").read_bytes()
