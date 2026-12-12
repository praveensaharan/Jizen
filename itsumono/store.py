"""In-memory order store with an append-only JSONL audit log."""
from __future__ import annotations

import json
import threading
from pathlib import Path

from itsumono.config import ROOT
from itsumono.models import ConfirmResult, OrderResult


class OrderStore:
    def __init__(self, log_path: Path | str | None = None):
        self.log_path = Path(log_path) if log_path else ROOT / "logs" / "orders.jsonl"
        self._orders: dict[str, OrderResult] = {}
        self._confirmed: dict[str, ConfirmResult] = {}
        self._lock = threading.Lock()
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

    def _log(self, event: str, payload) -> None:
        try:
            with self.log_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"event": event, "data": payload.model_dump(mode="json")}, ensure_ascii=False) + "\n")
        except OSError:
            pass  # the log is an audit aid; it must never break an order

    def put(self, order: OrderResult) -> None:
        with self._lock:
            self._orders.pop(order.order_id, None)
            self._orders[order.order_id] = order
            self._log("put", order)

    def get(self, order_id: str) -> OrderResult | None:
        return self._orders.get(order_id)

    def list(self) -> list[OrderResult]:
        with self._lock:
            return list(reversed(self._orders.values()))

    def mark_confirmed(self, order_id: str, result: ConfirmResult) -> None:
        with self._lock:
            self._confirmed[order_id] = result
            self._log("confirmed", result)

    def confirmed(self, order_id: str) -> ConfirmResult | None:
        return self._confirmed.get(order_id)
