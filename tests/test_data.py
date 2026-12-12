import re
from datetime import datetime

from itsumono.data import (JST, load_aliases, load_catalog, load_customers,
                           load_history, load_text_orders)


def test_catalog_shape():
    cat = load_catalog()
    assert len(cat) >= 250 and all(re.fullmatch(r"[BSVFMZGDC]-\d{3}", c) for c in cat)
    assert {s.order_unit for s in cat.values()} <= {"case", "bottle", "keg", "kg", "piece", "bunch", "bag"}
    for p in ("白菜", "大根", "生ビール樽10L"):
        assert sum(1 for s in cat.values() if s.name_ja.startswith(p)) == 1
    assert all(20 <= s.stock <= 200 for s in cat.values() if s.active)
    assert all(s.allow_fraction == (s.order_unit == "kg") for s in cat.values())


def test_demo_aliases():
    a = load_aliases(); cat = load_catalog()
    def means(cust, alias):
        return [cat[x["sku_code"]].name_ja for x in a
                if x["customer_id"] == cust and x["alias"] == alias and x["confirmed"]]
    assert any("白菜" in n for n in means("torimasa", "白いの"))
    assert any("大根" in n for n in means("isshin", "白いの"))
    assert means("sakura", "白いの") == []
    assert any("玉ねぎ" in n for n in means("spiceroute", "pyaaz"))
    for c in load_customers():
        assert sum(1 for x in a if x["customer_id"] == c and x["confirmed"]) >= 5


def test_every_reference_resolves():
    cat = load_catalog()
    assert all(x["sku_code"] in cat for x in load_aliases())
    assert all(l["sku"] in cat for o in load_history() for l in o["lines"])
    assert all(t["sku"] in cat for o in load_text_orders() for t in o["truth"])


def test_text_orders_resolvable():
    cat = load_catalog(); a = load_aliases()
    ok = {}
    for x in a:
        if x["confirmed"]:
            ok.setdefault(x["customer_id"], set()).add(x["sku_code"])
    orders = load_text_orders()
    assert len(orders) == 6
    assert sum(o["customer_id"] == "spiceroute" and o["channel"] == "whatsapp" for o in orders) >= 2
    assert any(o["customer_id"] == "komorebi" and o["channel"] == "email" for o in orders)
    for o in orders:
        for t in o["truth"]:
            assert t["sku"] in ok[o["customer_id"]] or cat[t["sku"]].name_ja in o["text"]


def test_sakura_saturday_usual_is_stable():
    sat = [o for o in load_history()
           if o["customer_id"] == "sakura" and datetime.fromisoformat(o["at"]).weekday() == 5]
    recent = [o for o in sat if datetime.fromisoformat(o["at"]) >= datetime(2026, 10, 13, tzinfo=JST)]
    assert len(recent) >= 4 and all(len(o["lines"]) >= 9 for o in recent)
    sets = [set(l["sku"] for l in o["lines"]) for o in sorted(recent, key=lambda o: o["at"])]
    assert all(len(x & y) / len(x | y) >= 0.7 for x, y in zip(sets, sets[1:]))


def test_history_covers_weekdays():
    cust = load_customers()
    h = load_history()
    for cid, c in cust.items():
        days = {datetime.fromisoformat(o["at"]).weekday() for o in h if o["customer_id"] == cid}
        assert days == set(c.weekdays), cid
        assert all(o["at"].endswith("+09:00") for o in h)


def test_text_order_lines_resolve_by_alias_key():
    from itsumono.normalize import alias_key, norm_text, parse_qty_unit
    cat = load_catalog(); al = load_aliases()
    for o in load_text_orders():
        keys = {}
        for line in o["text"].splitlines():
            q, _ = parse_qty_unit(line)
            keys.setdefault(alias_key(line), []).append(q)
        for t in o["truth"]:
            ok = {alias_key(a["alias"]) for a in al
                  if a["customer_id"] == o["customer_id"] and a["confirmed"] and a["sku_code"] == t["sku"]}
            ok.add(norm_text(cat[t["sku"]].name_ja))
            assert any(k in ok and t["qty"] in qs for k, qs in keys.items()), (o["id"], t)
