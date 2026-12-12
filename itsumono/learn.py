"""Confirm: validate, teach the graph, record the order, produce outputs. Idempotent."""
from __future__ import annotations

import re
import threading
from datetime import datetime

from itsumono.data import load_catalog
from itsumono.models import ConfirmResult, Decision, OrderResult
from itsumono.normalize import alias_key, is_usual
from itsumono.outputs import confirmation, to_csv

_LOCK = threading.Lock()


_CODE_RE = re.compile(r"(?i)\b[A-Z]-\d{1,4}\b")
_CODE_KEY = re.compile(r"^[a-z]-\d*$")


def _code_only(raw: str) -> bool:
    """Nothing but a printed code (known or not) -- never a nickname."""
    return not alias_key(_CODE_RE.sub(" ", raw))


def _teachable(raw: str) -> str | None:
    k = alias_key(raw)
    return None if (not k or _CODE_KEY.match(k) or _code_only(raw)) else k


def confirm(order: OrderResult, decisions: list[Decision], clerk: str, deps, now: datetime) -> ConfirmResult:
    with _LOCK:
        done = deps.store.confirmed(order.order_id)
        if done is not None:
            return done.model_copy(update={"already_confirmed": True})
        catalog = load_catalog()
        by_idx = {l.idx: l for l in order.lines}
        seen: set[int] = set()
        for d in decisions:
            if d.idx not in by_idx:
                raise ValueError(f"unknown line idx {d.idx}")
            if d.idx in seen and by_idx[d.idx].basket is None:
                raise ValueError(f"repeated line idx {d.idx}")
            seen.add(d.idx)
            if d.sku not in catalog or deps.graph.sku(d.sku) is None:
                raise ValueError(f"unknown sku {d.sku!r}")
        learned: list[dict] = []
        # A flagged duplicate (same hash already confirmed) must not teach or record again.
        dup = order.source_hash in deps.graph.recent_hashes(order.customer_id, now, 2)
        for d in ([] if dup else decisions):
            line = by_idx[d.idx]
            raw = line.aligned.raw
            key = _teachable(raw)
            top = line.candidates[0] if line.candidates else None
            if line.basket is not None or is_usual(raw) or key is None:
                continue
            if top is not None and top.step == "code" and top.sku == d.sku:
                continue
            n = deps.graph.learn(order.customer_id, key, d.sku, clerk, order.order_id, now)
            top = top.sku if top else None
            if n == 1 or d.sku != top:
                learned.append({"raw": raw, "sku": d.sku, "name_ja": catalog[d.sku].name_ja, "n": n,
                                "taught_by": clerk})
        if not dup:
            deps.graph.record_order(order.customer_id, order.order_id, now, order.channel, order.source_hash,
                                    [(d.sku, d.qty, by_idx[d.idx].aligned.raw) for d in decisions])
        result = ConfirmResult(order_id=order.order_id, learned=learned, csv=to_csv(order, decisions, catalog),
                               confirmation_ja=confirmation(order, decisions, catalog, "ja"),
                               confirmation_en=confirmation(order, decisions, catalog, "en"),
                               already_confirmed=dup)
        deps.store.mark_confirmed(order.order_id, result)
        return result
