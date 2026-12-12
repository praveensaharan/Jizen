"""Generate data/history.jsonl: 8 weeks of past orders ending 2026-12-11 (deterministic)."""
import csv
import json
import random
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

DATA = Path(__file__).resolve().parent.parent / "data"
JST = ZoneInfo("Asia/Tokyo")
END = datetime(2026, 12, 11, tzinfo=JST)
START = END - timedelta(days=55)  # 8 weeks inclusive

# customer -> weekday -> [(name_ja, base_qty)]
SAKURA_SAT = [("生ビール樽10L ラガー", 3), ("瓶ビール中瓶", 4), ("ハイボール原液 1.8L", 2), ("レモン(箱)", 2),
              ("キャベツ", 6), ("長ねぎ", 3), ("玉ねぎ", 5), ("冷凍唐揚げ", 4), ("鶏もも", 8), ("大根", 4),
              ("麦焼酎 1.8L", 2), ("日本酒 上撰 1.8L", 2)]
SAKURA_TUE = [("生ビール樽10L ラガー", 2), ("瓶ビール中瓶", 2), ("キャベツ", 4), ("長ねぎ", 2), ("鶏もも", 5),
              ("冷凍フライドポテト", 2), ("冷凍枝豆", 2), ("ウーロン茶 缶", 1)]
SAKURA_THU = [("生ビール樽10L ラガー", 2), ("ハイボール原液 1.8L", 1), ("レモン(箱)", 1), ("玉ねぎ", 3),
              ("冷凍唐揚げ", 3), ("大根", 3), ("たまご Mサイズ", 1), ("豚バラ", 4)]
PLANS = {
    "sakura": {1: SAKURA_TUE, 3: SAKURA_THU, 5: SAKURA_SAT},
    "torimasa": {
        0: [("鶏もも", 12), ("鶏皮", 3), ("鶏レバー", 2), ("砂肝", 2), ("つくね 生", 3), ("手羽先", 4), ("長ねぎ", 5), ("白菜", 3), ("瓶ビール中瓶", 2)],
        2: [("鶏もも", 10), ("ぼんじり", 2), ("ハツ", 2), ("手羽先", 3), ("長ねぎ", 4), ("白菜", 2), ("生ビール樽10L ラガー", 1), ("レモン(箱)", 1)],
        4: [("鶏もも", 15), ("鶏皮", 4), ("鶏レバー", 3), ("砂肝", 3), ("つくね 生", 4), ("長ねぎ", 6), ("白菜", 4), ("生ビール樽10L ラガー", 2), ("瓶ビール中瓶", 3), ("ししとう", 3)],
    },
    "barlucky": {
        2: [("ジン 700ml", 1), ("トニックウォーター 瓶", 2), ("ソーダ 瓶", 1), ("ライム(箱)", 1), ("レモン(箱)", 1), ("氷 ロック", 4), ("ウイスキー 角 700ml", 1), ("コースター 紙", 1)],
        4: [("ジン 700ml", 1), ("ウォッカ 700ml", 1), ("トニックウォーター 瓶", 3), ("ソーダ 瓶", 2), ("ライム(箱)", 2), ("レモン(箱)", 1), ("氷 ロック", 6), ("オレンジジュース 1L", 1), ("コーラ 瓶", 1)],
    },
    "isshin": {
        0: [("中華麺 生 5食", 6), ("ラーメンスープ 濃縮 1.8L", 2), ("豚骨 げんこつ", 20), ("長ねぎ", 4), ("もやし", 30), ("たまご Mサイズ", 2), ("メンマ 1kg", 2), ("チャーシュー 1kg", 3)],
        3: [("中華麺 生 5食", 5), ("豚骨 げんこつ", 15), ("長ねぎ", 3), ("大根", 4), ("もやし", 25), ("焼海苔 全形100枚", 1), ("白ごま 1kg", 1)],
        5: [("中華麺 生 5食", 8), ("ラーメンスープ 濃縮 1.8L", 3), ("豚骨 げんこつ", 25), ("長ねぎ", 5), ("大根", 5), ("もやし", 40), ("たまご Mサイズ", 3), ("メンマ 1kg", 2), ("チャーシュー 1kg", 4)],
    },
    "spiceroute": {
        1: [("玉ねぎ", 15), ("ヨーグルト(業務用)", 2), ("トマト", 2), ("鶏もも", 8), ("パニール 1kg", 2), ("生姜", 2), ("にんにく", 2), ("パクチー", 6), ("ギー 1kg", 1)],
        4: [("玉ねぎ", 20), ("ヨーグルト(業務用)", 3), ("トマト", 2), ("鶏もも", 10), ("パニール 1kg", 3), ("バスマティライス 5kg", 2), ("クミン 500g", 1), ("ターメリック 500g", 1), ("冷凍ナン", 2), ("生クリーム 1L", 1)],
    },
    "komorebi": {
        0: [("牛乳 1L", 2), ("生クリーム 1L", 1), ("バター 食塩不使用 450g", 2), ("たまご Mサイズ", 1), ("いちご", 1), ("バナナ", 3)],
        2: [("牛乳 1L", 2), ("ヨーグルト(業務用)", 1), ("小麦粉 薄力粉 25kg", 1), ("砂糖 上白糖 1kg", 1), ("アイスコーヒー 無糖 1L", 2), ("レモン 国産 (箱)", 1)],
        4: [("牛乳 1L", 3), ("生クリーム 1L", 2), ("バター 食塩不使用 450g", 2), ("たまご Mサイズ", 1), ("いちご", 1), ("バナナ", 2), ("アイスコーヒー 無糖 1L", 2)],
    },
}


def main() -> None:
    rng = random.Random(12)
    with open(DATA / "catalog.csv", encoding="utf-8", newline="") as f:
        cat = {r["name_ja"]: r for r in csv.DictReader(f)}
    with open(DATA / "customers.json", encoding="utf-8") as f:
        customers = {c["id"]: c for c in json.load(f)}
    out = []
    day = START
    n = 0
    while day <= END:
        for cid, plan in PLANS.items():
            basket = plan.get(day.weekday())
            if not basket:
                continue
            items = list(basket)
            # one occasional omission keeps consecutive baskets similar but not identical
            if len(items) > 6 and rng.random() < 0.5:
                items.pop(rng.randrange(len(items)))
            lines = []
            for name, base in items:
                step = max(1, base // 6)
                qty = max(1, base + rng.choice([-1, 0, 0, 0, 1]) * step)
                lines.append({"sku": cat[name]["code"], "qty": qty})
            at = day.replace(hour=rng.randint(14, 17), minute=rng.randrange(0, 60), second=0)
            n += 1
            out.append({"order_id": f"H{n:04d}", "customer_id": cid, "at": at.isoformat(),
                        "channel": customers[cid]["channel"], "lines": lines})
        day += timedelta(days=1)
    with open(DATA / "history.jsonl", "w", encoding="utf-8") as f:
        for o in out:
            f.write(json.dumps(o, ensure_ascii=False) + "\n")
    print(f"wrote {len(out)} orders")


if __name__ == "__main__":
    main()
