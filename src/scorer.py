"""
Issues 6, 7, 8: Candidate generation and assignment scoring.

Scoring formula (lower = better):
    score = w_time   * normalised_delivery_time
          - w_sla    * sla_margin_ratio           (negative → urgency bonus)
          + w_fair   * agent_load_ratio
          - w_pri    * priority_weight
          - w_rating * normalised_rating
"""

import logging
from dataclasses import dataclass
from typing import List, Optional, Tuple

from src.agent_registry import AgentRegistry
from src.data_loader import Agent, Constraints, Order
from src.graph import EnvironmentGraph

logger = logging.getLogger(__name__)

# Scoring weight defaults (Issue 8: configurable)
DEFAULT_WEIGHTS = {
    "delivery_time":  0.35,
    "sla_risk":       0.30,
    "workload":       0.20,
    "priority":       0.10,
    "rating":         0.05,
}


@dataclass
class Candidate:
    agent: Agent
    order: Order
    travel_time: float        # agent → order location (minutes)
    estimated_delivery: float  # travel + prep_time (minutes)

    @property
    def score(self) -> float:
        return self._score

    def set_score(self, score: float) -> None:
        self._score = score


def generate_candidates(
    order: Order,
    registry: AgentRegistry,
    graph: EnvironmentGraph,
) -> List[Candidate]:
    """Issue 6: Find available agents that have a valid path to the order location."""
    candidates: List[Candidate] = []
    order_loc = order.location

    for agent in registry.available_agents():
        t = graph.travel_time(agent.current_location, order_loc)
        if t == float("inf"):
            logger.debug("Agent %s has no path to order %s, skipping", agent.agent_id, order.order_id)
            continue
        estimated = t + order.prep_time_minutes
        c = Candidate(agent=agent, order=order,
                      travel_time=t, estimated_delivery=estimated)
        c.set_score(float("inf"))  # placeholder until scored
        candidates.append(c)

    logger.debug("Order %s: %d feasible candidates", order.order_id, len(candidates))
    return candidates


def score_candidates(
    candidates: List[Candidate],
    constraints: Constraints,
    registry: AgentRegistry,
    weights: Optional[dict] = None,
    simulation_elapsed_minutes: float = 0.0,
) -> List[Candidate]:
    """Issue 7: Score and rank candidates. Lower score = better match."""
    if not candidates:
        return []

    w = {**DEFAULT_WEIGHTS, **(weights or {})}

    # Pre-compute normalisation bounds
    max_delivery = max(c.estimated_delivery for c in candidates) or 1.0
    max_assignments = max(
        a.cumulative_assignments for a in registry.all_agents()
    ) or 1.0

    priority_weights = {
        "high":   constraints.priority_weight_high,
        "normal": constraints.priority_weight_normal,
        "low":    constraints.priority_weight_low,
    }

    scored: List[Candidate] = []
    for c in candidates:
        order = c.order

        # 1. Delivery time component (lower → better)
        time_component = c.estimated_delivery / max_delivery

        # 2. SLA risk component: how close are we to missing the deadline?
        sla_remaining = order.sla_minutes - (simulation_elapsed_minutes + c.estimated_delivery)
        sla_ratio = sla_remaining / order.sla_minutes  # positive = margin left
        # Clamp to [-1, 1] so extreme cases don't dominate
        sla_component = max(-1.0, min(1.0, sla_ratio))

        # 3. Workload fairness (higher load → penalise)
        load_ratio = c.agent.cumulative_assignments / max_assignments
        workload_component = load_ratio

        # 4. Priority (higher priority → bonus)
        priority_component = priority_weights.get(order.priority, 1.0)

        # 5. Agent rating (higher → bonus)
        rating_component = c.agent.rating / 5.0

        # Composite: minimise score
        score = (
            w["delivery_time"] * time_component
            - w["sla_risk"]    * sla_component     # bigger margin → lower score
            + w["workload"]    * workload_component
            - w["priority"]    * (priority_component / constraints.priority_weight_high)
            - w["rating"]      * rating_component
        )
        c.set_score(score)
        scored.append(c)

    # Sort ascending (best first); tiebreak by agent_id (Issue 17)
    scored.sort(key=lambda c: (round(c.score, 8), c.agent.agent_id))
    return scored


def select_best_candidate(
    order: Order,
    registry: AgentRegistry,
    graph: EnvironmentGraph,
    constraints: Constraints,
    weights: Optional[dict] = None,
    simulation_elapsed_minutes: float = 0.0,
) -> Optional[Candidate]:
    """Issues 6+7+17: Full pipeline — generate, score, return best."""
    candidates = generate_candidates(order, registry, graph)
    if not candidates:
        logger.info("Order %s: no available candidates (Issue 17 — will queue)", order.order_id)
        return None

    scored = score_candidates(candidates, constraints, registry,
                              weights=weights,
                              simulation_elapsed_minutes=simulation_elapsed_minutes)
    best = scored[0]
    logger.debug("Order %s → Agent %s (score=%.4f, travel=%.1fm, delivery=%.1fm)",
                 order.order_id, best.agent.agent_id, best.score,
                 best.travel_time, best.estimated_delivery)
    return best
