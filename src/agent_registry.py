"""
Issue 5: Agent Registry — maintains agent state and provides fast lookups.
"""

import logging
from typing import Dict, List, Optional

from src.data_loader import Agent

logger = logging.getLogger(__name__)


class AgentRegistry:
    def __init__(self, agents: List[Agent], max_active: int = 2):
        self._agents: Dict[str, Agent] = {a.agent_id: a for a in agents}
        self._max_active = max_active
        logger.info("Agent registry initialized with %d agents", len(agents))

    # ── Lookups ───────────────────────────────────────────────────────────────

    def get(self, agent_id: str) -> Optional[Agent]:
        return self._agents.get(agent_id)

    def all_agents(self) -> List[Agent]:
        return list(self._agents.values())

    def available_agents(self) -> List[Agent]:
        """Issue 5: agents with active_orders < max_active."""
        return [a for a in self._agents.values() if len(a.active_orders) < self._max_active]

    # ── Mutations ─────────────────────────────────────────────────────────────

    def assign_order(self, agent_id: str, order_id: str) -> bool:
        agent = self._agents.get(agent_id)
        if agent is None:
            logger.error("assign_order: agent %s not found", agent_id)
            return False
        if len(agent.active_orders) >= self._max_active:
            logger.warning("Agent %s at max capacity (%d)", agent_id, self._max_active)
            return False
        agent.active_orders.append(order_id)
        agent.cumulative_assignments += 1
        logger.debug("Agent %s assigned order %s (active=%d)", agent_id, order_id, len(agent.active_orders))
        return True

    def complete_order(self, agent_id: str, order_id: str, new_location=None) -> bool:
        """Issue 10: Remove order from agent, optionally update location."""
        agent = self._agents.get(agent_id)
        if agent is None:
            logger.error("complete_order: agent %s not found", agent_id)
            return False
        if order_id in agent.active_orders:
            agent.active_orders.remove(order_id)
        else:
            logger.warning("complete_order: order %s not in agent %s active_orders", order_id, agent_id)
        if new_location is not None:
            agent.current_x, agent.current_y = new_location
        logger.debug("Agent %s completed order %s, now at %s (active=%d)",
                     agent_id, order_id, agent.current_location, len(agent.active_orders))
        return True

    def snapshot(self) -> Dict:
        return {
            aid: {
                "location": a.current_location,
                "rating": a.rating,
                "active_orders": list(a.active_orders),
                "cumulative_assignments": a.cumulative_assignments,
                "available": a.available,
            }
            for aid, a in self._agents.items()
        }
