"""
Issues 9, 10, 11, 17, 18, 19: Core dispatcher — orchestrates the full
assignment + delivery simulation pipeline.
"""

import logging
import time
from datetime import datetime, timedelta
from typing import List, Optional

from src.agent_registry import AgentRegistry
from src.data_loader import Constraints, Order
from src.graph import EnvironmentGraph
from src.metrics import MetricsCollector
from src.order_queue import PriorityOrderQueue
from src.scorer import select_best_candidate

logger = logging.getLogger(__name__)


class Dispatcher:
    """
    Simulation clock-driven dispatcher.

    Each 'tick' advances the simulation by `tick_minutes`. On each tick:
      1. Accept newly arrived orders (by timestamp).
      2. Try to assign pending orders to available agents.
      3. Advance in-flight deliveries toward completion.
      4. Record metrics.
    """

    def __init__(
        self,
        queue: PriorityOrderQueue,
        registry: AgentRegistry,
        graph: EnvironmentGraph,
        constraints: Constraints,
        metrics: MetricsCollector,
        scoring_weights: Optional[dict] = None,
    ):
        self._queue = queue
        self._registry = registry
        self._graph = graph
        self._constraints = constraints
        self._metrics = metrics
        self._weights = scoring_weights
        self._in_flight: List[dict] = []  # [{order_id, agent_id, remaining_minutes}]
        self._sim_time: Optional[datetime] = None
        self._elapsed_minutes: float = 0.0
        self._orders_per_minute: float = 0.0
        self._tick_count: int = 0

    # ── Main simulation entry point ─────────────────────────────────────────

    def run(self, all_orders: List[Order], tick_minutes: float = 1.0) -> None:
        """
        Issue 19: Process all orders in chronological simulation.
        tick_minutes: simulated time per step.
        """
        if not all_orders:
            logger.warning("No orders to simulate")
            return

        wall_start = time.perf_counter()

        # Initialise simulation clock to first order timestamp
        sorted_orders = sorted(all_orders, key=lambda o: o.timestamp)
        self._sim_time = sorted_orders[0].timestamp
        pending_arrivals = list(sorted_orders)

        total_orders = len(all_orders)
        logger.info("Simulation start: %s | %d orders | tick=%.1f min",
                    self._sim_time.isoformat(), total_orders, tick_minutes)

        while pending_arrivals or self._queue.pending_count() > 0 or self._in_flight:
            # 1. Ingest arrivals up to current sim_time
            while pending_arrivals and pending_arrivals[0].timestamp <= self._sim_time:
                self._queue.push(pending_arrivals.pop(0))

            # 2. Attempt assignments for all pending orders (Issue 11)
            self._attempt_assignments()

            # 3. Advance in-flight deliveries
            self._advance_deliveries(tick_minutes)

            # 4. Tick forward
            self._sim_time += timedelta(minutes=tick_minutes)
            self._elapsed_minutes += tick_minutes
            self._tick_count += 1

        # Issue 19: throughput is a processing-performance metric, so track it
        # against wall-clock runtime rather than simulated business time.
        wall_elapsed_seconds = max(time.perf_counter() - wall_start, 1e-9)
        throughput_per_minute = (total_orders / wall_elapsed_seconds) * 60
        logger.info(
            "Simulation complete: %.1f simulated min elapsed, %.1f orders/min processing throughput",
            self._elapsed_minutes,
            throughput_per_minute,
        )
        if throughput_per_minute < 100:
            logger.warning(
                "Throughput %.1f orders/min below target 100/min (Issue 19)",
                throughput_per_minute,
            )

    # ── Assignment ────────────────────────────────────────────────────────────

    def _attempt_assignments(self) -> None:
        """Issue 9, 11: Assign highest-priority pending orders to available agents."""
        while True:
            order = self._queue.peek_pending()
            if order is None:
                break
            if not self._registry.available_agents():
                logger.debug("No available agents; %d orders remain pending", self._queue.pending_count())
                break  # Issue 11: keep in queue

            # Check if SLA already violated before assignment (Issue 17)
            time_since_order = (self._sim_time - order.timestamp).total_seconds() / 60.0
            if time_since_order > order.sla_minutes:
                logger.warning("Order %s: SLA deadline already passed (%.1f min late), assigning anyway",
                               order.order_id, time_since_order - order.sla_minutes)

            t0 = time.perf_counter()
            best = select_best_candidate(
                order, self._registry, self._graph, self._constraints,
                weights=self._weights,
                simulation_elapsed_minutes=self._elapsed_minutes,
            )
            latency_ms = (time.perf_counter() - t0) * 1000
            self._metrics.record_latency_ms(latency_ms)  # Issue 18

            if best is None:
                # No valid path exists for this order (Issue 17: empty candidate list)
                logger.warning("Order %s: no feasible agent found, will retry next tick", order.order_id)
                break

            # Issue 9: Atomic state update
            popped = self._queue.pop_pending()
            if popped is None or popped.order_id != order.order_id:
                logger.error("Queue race condition for order %s", order.order_id)
                break

            ok_q = self._queue.mark_assigned(order.order_id, best.agent.agent_id, self._sim_time)
            ok_a = self._registry.assign_order(best.agent.agent_id, order.order_id)

            if not (ok_q and ok_a):
                logger.error("Assignment failed atomically for order %s / agent %s",
                             order.order_id, best.agent.agent_id)
                continue

            self._metrics.record_assignment(best.agent.agent_id)

            # Schedule delivery completion
            self._in_flight.append({
                "order_id": order.order_id,
                "agent_id": best.agent.agent_id,
                "remaining_minutes": best.estimated_delivery,
                "delivery_location": order.location,
                "sla_minutes": order.sla_minutes,
                "priority": order.priority,
                "order_timestamp": order.timestamp,
            })
            self._queue.mark_in_transit(order.order_id)

            logger.info("✓ Order %-5s → Agent %-5s  travel=%.1fm  delivery=%.1fm  priority=%s",
                        order.order_id, best.agent.agent_id,
                        best.travel_time, best.estimated_delivery, order.priority)

    # ── Delivery simulation ───────────────────────────────────────────────────

    def _advance_deliveries(self, tick_minutes: float) -> None:
        """Issue 10: Decrement remaining time; deliver completed orders."""
        still_flying = []
        for flight in self._in_flight:
            flight["remaining_minutes"] -= tick_minutes
            if flight["remaining_minutes"] <= 0:
                self._complete_delivery(flight)
            else:
                still_flying.append(flight)
        self._in_flight = still_flying

    def _complete_delivery(self, flight: dict) -> None:
        """Issue 10, 13: Finalise delivery and check SLA."""
        oid = flight["order_id"]
        aid = flight["agent_id"]

        # Actual delivery time in minutes from order timestamp
        actual_elapsed = (self._sim_time - flight["order_timestamp"]).total_seconds() / 60.0
        sla_violated = actual_elapsed > flight["sla_minutes"]

        self._queue.mark_delivered(oid, self._sim_time, sla_violated)
        self._registry.complete_order(aid, oid, new_location=flight["delivery_location"])

        self._metrics.record_delivery(
            order_id=oid,
            priority=flight["priority"],
            delivery_time_minutes=actual_elapsed,
            sla_minutes=flight["sla_minutes"],
            sla_violated=sla_violated,
        )

        status = "⚠ SLA VIOLATED" if sla_violated else "✓ on time"
        logger.info("Delivered %-5s by Agent %-5s  %.1f min  [%s]",
                    oid, aid, actual_elapsed, status)

        # Issue 11: After delivery, try to assign queued orders
        self._attempt_assignments()
