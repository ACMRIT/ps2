"""
Issue 4: Priority Order Queue — processes orders by priority (high > normal > low)
and timestamp (FIFO within the same priority level).
State machine: PENDING → ASSIGNED → IN_TRANSIT → DELIVERED
"""

import heapq
import logging
from datetime import datetime
from typing import Dict, List, Optional

from src.data_loader import Order

logger = logging.getLogger(__name__)

# Priority levels: lower integer = higher dispatch priority
PRIORITY_RANK = {"high": 0, "normal": 1, "low": 2}


class PriorityOrderQueue:
    """Min-heap keyed by (priority_rank, timestamp) for strict ordering."""

    def __init__(self):
        self._heap: list = []            # (rank, timestamp, order_id) tuples
        self._orders: Dict[str, Order] = {}  # all orders by state
        self._by_state: Dict[str, List[str]] = {
            "PENDING": [], "ASSIGNED": [], "IN_TRANSIT": [], "DELIVERED": []
        }

    # ── Ingestion ────────────────────────────────────────────────────────────

    def push(self, order: Order) -> None:
        if order.order_id in self._orders:
            logger.warning("Order %s already in queue, ignoring duplicate", order.order_id)
            return
        rank = PRIORITY_RANK.get(order.priority, 1)
        heapq.heappush(self._heap, (rank, order.timestamp, order.order_id))
        self._orders[order.order_id] = order
        self._by_state["PENDING"].append(order.order_id)
        logger.debug("Queued order %s (priority=%s, ts=%s)", order.order_id, order.priority, order.timestamp)

    def push_many(self, orders: List[Order]) -> None:
        for o in orders:
            self.push(o)

    # ── Retrieval ────────────────────────────────────────────────────────────

    def peek_pending(self) -> Optional[Order]:
        """Return highest-priority pending order without removing from heap."""
        temp = []
        result = None
        while self._heap:
            item = heapq.heappop(self._heap)
            rank, ts, oid = item
            order = self._orders[oid]
            if order.state == "PENDING":
                result = order
                heapq.heappush(self._heap, item)
                break
            temp.append(item)
        for item in temp:
            heapq.heappush(self._heap, item)
        return result

    def pop_pending(self) -> Optional[Order]:
        """Remove and return highest-priority pending order."""
        while self._heap:
            rank, ts, oid = heapq.heappop(self._heap)
            order = self._orders[oid]
            if order.state == "PENDING":
                return order
            # Skip non-pending (stale heap entries)
        return None

    def get_pending(self) -> List[Order]:
        """Return all PENDING orders sorted by priority+timestamp."""
        pending = [self._orders[oid] for oid in self._by_state["PENDING"]]
        return sorted(pending, key=lambda o: (PRIORITY_RANK[o.priority], o.timestamp))

    def get_by_state(self, state: str) -> List[Order]:
        return [self._orders[oid] for oid in self._by_state.get(state, [])]

    # ── State transitions ─────────────────────────────────────────────────────

    def _transition(self, order_id: str, new_state: str) -> bool:
        if order_id not in self._orders:
            logger.error("Order %s not found in queue", order_id)
            return False
        order = self._orders[order_id]
        valid_transitions = {
            "PENDING": "ASSIGNED",
            "ASSIGNED": "IN_TRANSIT",
            "IN_TRANSIT": "DELIVERED",
        }
        if valid_transitions.get(order.state) != new_state:
            logger.error("Invalid transition %s → %s for order %s", order.state, new_state, order_id)
            return False
        self._by_state[order.state].remove(order_id)
        order.state = new_state
        self._by_state[new_state].append(order_id)
        return True

    def mark_assigned(self, order_id: str, agent_id: str, at: datetime) -> bool:
        if not self._transition(order_id, "ASSIGNED"):
            return False
        o = self._orders[order_id]
        o.assigned_agent_id = agent_id
        o.assigned_at = at
        return True

    def mark_in_transit(self, order_id: str) -> bool:
        return self._transition(order_id, "IN_TRANSIT")

    def mark_delivered(self, order_id: str, at: datetime, sla_violated: bool) -> bool:
        if not self._transition(order_id, "DELIVERED"):
            return False
        o = self._orders[order_id]
        o.delivered_at = at
        o.sla_violated = sla_violated
        return True

    # ── Helpers ───────────────────────────────────────────────────────────────

    def get_order(self, order_id: str) -> Optional[Order]:
        return self._orders.get(order_id)

    def pending_count(self) -> int:
        return len(self._by_state["PENDING"])

    def __len__(self) -> int:
        return len(self._orders)
