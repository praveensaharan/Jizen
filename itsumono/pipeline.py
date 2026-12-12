"""Photo/text in, green/amber/red lines out."""
from __future__ import annotations

import hashlib
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from itsumono.align import align, align_text
from itsumono.checks import after_cutoff, check_line
from itsumono.config import Settings
from itsumono.data import load_customers
from itsumono.graph import GraphStore
from itsumono.images import normalize_image
from itsumono.llm import LLM
from itsumono.models import AlignedLine, Customer, LineResult, OrderResult, Reading
from itsumono.normalize import alias_key
from itsumono.reader import read_image, read_text
from itsumono.resolver import resolve, usual_info
from itsumono.status import decide
from itsumono.store import OrderStore


@dataclass
class Deps:
    graph: GraphStore
    llm: LLM
    settings: Settings
    store: OrderStore


class CustomerNeeded(Exception):
    def __init__(self, customers: list[Customer] | None = None):
        self.customers = customers if customers is not None else list(load_customers().values())
        super().__init__("customer needed / 顧客を選択してください")


def _ms(t0: float) -> int:
    return int((time.perf_counter() - t0) * 1000)


def _is_duplicate(customer_id: str, source_hash: str, now: datetime, deps: Deps) -> bool:
    if source_hash in deps.graph.recent_hashes(customer_id, now, 2):
        return True
    since = now - timedelta(hours=2)
    return any(o.customer_id == customer_id and o.source_hash == source_hash and since <= o.received_at <= now
               for o in deps.store.list() if deps.store.confirmed(o.order_id) is None)


def _build(aligned: list[AlignedLine], customer_id: str, channel: str, source_hash: str, now: datetime,
           deps: Deps, readers_ok: int, t0: float, t_read: int) -> OrderResult:
    order_id = f"{customer_id}-{now:%Y%m%d%H%M%S}-{source_hash[:6]}"
    existing = deps.store.get(order_id)
    if existing is not None:  # same-second double tap: hand back the stored order
        return existing
    t1 = time.perf_counter()
    info = None  # usual_info is fetched once per order, only if a line needs it
    lines: list[LineResult] = []
    for i, al in enumerate(aligned):
        cands, basket = resolve(al, customer_id, deps.graph, deps.llm, deps.settings, now)
        check = None
        if cands:
            sku = deps.graph.sku(cands[0].sku)
            check = check_line(al.qty, al.unit, sku) if sku is not None else None
        binfo = None
        if basket is not None:
            if info is None:
                _, n_orders, stability = usual_info(deps.graph, customer_id, now)
                info = (n_orders, stability)
            binfo = info
        status, question = decide(al, cands, check, binfo)
        lines.append(LineResult(idx=i, aligned=al, candidates=cands, status=status, question=question,
                                checks=check, basket=basket))
    order = OrderResult(
        order_id=order_id, customer_id=customer_id,
        channel=channel, received_at=now, lines=lines, source_hash=source_hash,
        duplicate=_is_duplicate(customer_id, source_hash, now, deps),
        next_day=after_cutoff(now, deps.settings.cutoff),
        timings_ms={"read": t_read, "resolve": _ms(t1), "total": _ms(t0)}, readers_ok=readers_ok)
    deps.store.put(order)
    return order


def process_image(img: bytes, content_type: str, customer_id: str | None, now: datetime, deps: Deps) -> OrderResult:
    t0 = time.perf_counter()
    jpeg = normalize_image(img, content_type)
    source_hash = hashlib.sha256(jpeg).hexdigest()
    a, b = read_image(jpeg, deps.llm, deps.settings)
    t_read = _ms(t0)
    if customer_id:
        cust = deps.graph.customer(customer_id)
    else:
        codes = {r.customer_code for r in (a, b) if r is not None and r.customer_code}
        cust = deps.graph.customer_by_code(next(iter(codes))) if len(codes) == 1 else None
    if cust is None:
        raise CustomerNeeded()
    return _build(align(a, b), cust.id, "fax", source_hash, now, deps,
                  sum(r is not None for r in (a, b)), t0, t_read)


def process_text(text: str, customer_id: str, channel: Literal["whatsapp", "email"], now: datetime,
                 deps: Deps) -> OrderResult:
    t0 = time.perf_counter()
    cust = deps.graph.customer(customer_id)
    if cust is None:
        raise CustomerNeeded()
    source_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
    reading: Reading = read_text(text, deps.llm, deps.settings)
    t_read = _ms(t0)
    aligned = align_text(reading, text)
    # The customer's own words are ground truth: a model "correction" is never word-agreed.
    source_keys = {alias_key(s) for s in text.splitlines() if s.strip()}
    aligned = [al if alias_key(al.raw) in source_keys else al.model_copy(update={"word_agree": False})
               for al in aligned]
    return _build(aligned, cust.id, channel, source_hash, now, deps, 1, t0, t_read)
