"""CSV and bilingual confirmation text for a confirmed order."""
from __future__ import annotations

import csv
import io
from typing import Literal

from itsumono.data import JST, load_customers
from itsumono.models import Decision, OrderResult

HEADER = ["order_id", "received_at", "customer_code", "sku", "name_ja", "qty", "order_unit", "next_day"]


def _q(q: float) -> str:
    return str(int(q)) if float(q).is_integer() else str(q)


def _customer(order: OrderResult):
    return load_customers().get(order.customer_id)


def to_csv(order: OrderResult, decisions: list[Decision], catalog) -> str:
    cust = _customer(order)
    code = cust.code if cust else order.customer_id
    when = order.received_at.astimezone(JST).isoformat()
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(HEADER)
    for d in decisions:
        s = catalog[d.sku]
        w.writerow([order.order_id, when, code, d.sku, s.name_ja, _q(d.qty), s.order_unit,
                    "true" if order.next_day else "false"])
    return buf.getvalue()


def confirmation(order: OrderResult, decisions: list[Decision], catalog, lang: Literal["ja", "en"]) -> str:
    cust = _customer(order)
    name = cust.name if cust else order.customer_id
    if lang == "ja":
        head = [f"「受注確認」{name} 様", f"受注番号: {order.order_id}"]
        body = [f"・{catalog[d.sku].name_ja} × {_q(d.qty)} {catalog[d.sku].order_unit}" for d in decisions]
        tail = ["翌日配送です。" if order.next_day else "本日配送です。"]
    else:
        head = [f"Order confirmation for {name}", f"Order no.: {order.order_id}"]
        body = [f"- {catalog[d.sku].name_en} x {_q(d.qty)} {catalog[d.sku].order_unit}" for d in decisions]
        tail = ["Next-day delivery." if order.next_day else "Same-day delivery."]
    return "\n".join(head + body + tail)
