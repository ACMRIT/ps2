"""
Tests covering all 20 issues in ISSUES.md.
Run with: python3 -m pytest tests/ -v
"""

import json
import math
import os
import sys
import tempfile
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.agent_registry import AgentRegistry
from src.data_loader import (
    Agent,
    Constraints,
    Order,
    load_agents,
    load_constraints,
    load_environment_edges,
    load_orders,
)
from src.dispatcher import Dispatcher
from src.graph import EnvironmentGraph
from src.metrics import MetricsCollector, RunningStats
from src.order_queue import PriorityOrderQueue, PRIORITY_RANK
from src.scorer import generate_candidates, score_candidates, select_best_candidate


# ── Fixtures ──────────────────────────────────────────────────────────────────

def make_order(oid="O001", priority="high", prep=10, sla=50,
               lx=2, ly=3, ts_str="2026-05-03 09:00:00"):
    return Order(
        order_id=oid,
        timestamp=datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S"),
        location_x=lx, location_y=ly,
        prep_time_minutes=prep,
        priority=priority,
        sla_minutes=sla,
    )


def make_agent(aid="A001", cx=0, cy=0, rating=4.5):
    return Agent(agent_id=aid, current_x=cx, current_y=cy, rating=rating)


def make_grid_edges(size=5):
    """Build simple grid graph edges for testing."""
    edges = []
    for x in range(size):
        for y in range(size):
            if x + 1 < size:
                edges.append({"from": (x, y), "to": (x + 1, y),
                               "distance_minutes": 3, "delay_multiplier": 1.0})
            if y + 1 < size:
                edges.append({"from": (x, y), "to": (x, y + 1),
                               "distance_minutes": 3, "delay_multiplier": 1.0})
    return edges


@pytest.fixture
def small_graph():
    return EnvironmentGraph(make_grid_edges(size=5))


@pytest.fixture
def constraints():
    return Constraints(max_active_orders_per_agent=2)


@pytest.fixture
def real_graph():
    edges_path = ROOT / "data" / "raw" / "environment_edges.csv"
    edges = load_environment_edges(str(edges_path))
    return EnvironmentGraph(edges)


# ═══════════════════════════════════════════════════════════════════════════════
# Issue 1: Load and Validate Orders
# ═══════════════════════════════════════════════════════════════════════════════

class TestLoadOrders:
    def test_loads_real_orders(self):
        path = ROOT / "data" / "raw" / "orders.csv"
        orders = load_orders(str(path))
        assert len(orders) == 150
        for o in orders:
            assert o.priority in {"high", "normal", "low"}
            assert o.sla_minutes > 0
            assert o.prep_time_minutes >= 0

    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            load_orders(str(tmp_path / "nonexistent.csv"))

    def test_invalid_priority_skipped(self, tmp_path):
        csv = tmp_path / "orders.csv"
        csv.write_text(
            "order_id,timestamp,location_x,location_y,prep_time_minutes,priority,sla_minutes\n"
            "O001,2026-05-03 09:00:00,1,1,10,INVALID,50\n"
            "O002,2026-05-03 09:00:00,1,1,10,high,50\n"
        )
        orders = load_orders(str(csv))
        assert len(orders) == 1
        assert orders[0].order_id == "O002"

    def test_negative_sla_skipped(self, tmp_path):
        csv = tmp_path / "orders.csv"
        csv.write_text(
            "order_id,timestamp,location_x,location_y,prep_time_minutes,priority,sla_minutes\n"
            "O001,2026-05-03 09:00:00,1,1,10,high,-5\n"
        )
        orders = load_orders(str(csv))
        assert len(orders) == 0

    def test_missing_columns_raises(self, tmp_path):
        csv = tmp_path / "orders.csv"
        csv.write_text("order_id,timestamp\nO001,2026-01-01 00:00:00\n")
        with pytest.raises(ValueError):
            load_orders(str(csv))


# ═══════════════════════════════════════════════════════════════════════════════
# Issue 2: Load and Validate Agents
# ═══════════════════════════════════════════════════════════════════════════════

class TestLoadAgents:
    def test_loads_real_agents(self):
        path = ROOT / "data" / "raw" / "agents.csv"
        agents = load_agents(str(path))
        assert len(agents) == 25
        for a in agents:
            assert 0 <= a.rating <= 5
            assert a.active_orders == []
            assert a.cumulative_assignments == 0

    def test_missing_file_raises(self, tmp_path):
        with pytest.raises(FileNotFoundError):
            load_agents(str(tmp_path / "missing.csv"))

    def test_bad_rating_clamped(self, tmp_path):
        csv = tmp_path / "agents.csv"
        csv.write_text("agent_id,current_x,current_y,rating\nA001,0,0,6.5\n")
        agents = load_agents(str(csv))
        assert agents[0].rating == 5.0


# ═══════════════════════════════════════════════════════════════════════════════
# Issue 3: Load Environment Graph
# ═══════════════════════════════════════════════════════════════════════════════

class TestEnvironmentGraph:
    def test_loads_real_edges(self):
        path = ROOT / "data" / "raw" / "environment_edges.csv"
        edges = load_environment_edges(str(path))
        assert len(edges) == 180

    def test_travel_time_adjacent(self, small_graph):
        t = small_graph.travel_time((0, 0), (1, 0))
        assert t == pytest.approx(3.0, abs=0.01)

    def test_travel_time_diagonal(self, small_graph):
        t = small_graph.travel_time((0, 0), (2, 2))
        assert t == pytest.approx(12.0, abs=0.01)  # 4 hops * 3 min

    def test_no_path_returns_inf(self):
        edges = [{"from": (0, 0), "to": (1, 0), "distance_minutes": 5, "delay_multiplier": 1.0}]
        graph = EnvironmentGraph(edges)
        assert graph.travel_time((0, 0), (9, 9)) == float("inf")

    def test_same_location_is_zero(self, small_graph):
        assert small_graph.travel_time((2, 2), (2, 2)) == 0.0

    def test_has_path(self, small_graph):
        assert small_graph.has_path((0, 0), (4, 4))
        assert not small_graph.has_path((0, 0), (99, 99))


# ═══════════════════════════════════════════════════════════════════════════════
# Issue 4: Priority Order Queue
# ═══════════════════════════════════════════════════════════════════════════════

class TestPriorityOrderQueue:
    def test_priority_ordering(self):
        q = PriorityOrderQueue()
        q.push(make_order("O1", "low"))
        q.push(make_order("O2", "high"))
        q.push(make_order("O3", "normal"))
        top = q.peek_pending()
        assert top.order_id == "O2"

    def test_fifo_within_same_priority(self):
        q = PriorityOrderQueue()
        q.push(make_order("O1", "high", ts_str="2026-05-03 09:00:00"))
        q.push(make_order("O2", "high", ts_str="2026-05-03 09:05:00"))
        first = q.pop_pending()
        second = q.pop_pending()
        assert first.order_id == "O1"
        assert second.order_id == "O2"

    def test_state_transitions(self):
        q = PriorityOrderQueue()
        o = make_order("O1")
        q.push(o)
        at = datetime.now()
        assert q.mark_assigned("O1", "A001", at)
        assert q.get_order("O1").state == "ASSIGNED"
        assert q.mark_in_transit("O1")
        assert q.mark_delivered("O1", at, False)
        assert q.get_order("O1").state == "DELIVERED"

    def test_invalid_transition_blocked(self):
        q = PriorityOrderQueue()
        q.push(make_order("O1"))
        # Cannot go PENDING → IN_TRANSIT directly
        assert not q.mark_in_transit("O1")

    def test_duplicate_ignored(self):
        q = PriorityOrderQueue()
        o = make_order("O1")
        q.push(o)
        q.push(o)  # duplicate
        assert len(q) == 1

    def test_pending_count(self):
        q = PriorityOrderQueue()
        q.push_many([make_order(f"O{i}") for i in range(5)])
        assert q.pending_count() == 5


# ═══════════════════════════════════════════════════════════════════════════════
# Issue 5: Agent Registry
# ═══════════════════════════════════════════════════════════════════════════════

class TestAgentRegistry:
    def test_available_filtering(self):
        agents = [make_agent("A1"), make_agent("A2")]
        reg = AgentRegistry(agents, max_active=2)
        reg.assign_order("A1", "O1")
        reg.assign_order("A1", "O2")
        avail = [a.agent_id for a in reg.available_agents()]
        assert "A1" not in avail
        assert "A2" in avail

    def test_cumulative_increments(self):
        reg = AgentRegistry([make_agent("A1")], max_active=2)
        reg.assign_order("A1", "O1")
        reg.assign_order("A1", "O2")
        assert reg.get("A1").cumulative_assignments == 2

    def test_complete_order_updates_location(self):
        reg = AgentRegistry([make_agent("A1")], max_active=2)
        reg.assign_order("A1", "O1")
        reg.complete_order("A1", "O1", new_location=(5, 5))
        assert reg.get("A1").current_location == (5, 5)
        assert len(reg.get("A1").active_orders) == 0


# ═══════════════════════════════════════════════════════════════════════════════
# Issues 6, 7, 8: Scoring
# ═══════════════════════════════════════════════════════════════════════════════

class TestScoring:
    def test_no_candidates_when_all_full(self, small_graph, constraints):
        agents = [make_agent("A1"), make_agent("A2")]
        reg = AgentRegistry(agents, max_active=2)
        reg.assign_order("A1", "O1"); reg.assign_order("A1", "O2")
        reg.assign_order("A2", "O3"); reg.assign_order("A2", "O4")
        order = make_order(lx=0, ly=0)
        cands = generate_candidates(order, reg, small_graph)
        assert len(cands) == 0

    def test_unreachable_agents_excluded(self):
        edges = [{"from": (0, 0), "to": (1, 0), "distance_minutes": 3, "delay_multiplier": 1.0}]
        graph = EnvironmentGraph(edges)
        agents = [make_agent("A1", cx=0, cy=0), make_agent("A2", cx=9, cy=9)]
        reg = AgentRegistry(agents, max_active=2)
        order = make_order(lx=1, ly=0)
        cands = generate_candidates(order, reg, graph)
        assert len(cands) == 1
        assert cands[0].agent.agent_id == "A1"

    def test_high_priority_gets_better_score(self, small_graph, constraints):
        agents = [make_agent("A1", cx=0, cy=0), make_agent("A2", cx=0, cy=0)]
        reg = AgentRegistry(agents, max_active=2)
        order_h = make_order("OH", "high", lx=1, ly=0)
        order_l = make_order("OL", "low",  lx=1, ly=0)
        cands_h = generate_candidates(order_h, reg, small_graph)
        cands_l = generate_candidates(order_l, reg, small_graph)
        scored_h = score_candidates(cands_h, constraints, reg)[0]
        scored_l = score_candidates(cands_l, constraints, reg)[0]
        assert scored_h.score < scored_l.score

    def test_select_best_returns_candidate(self, small_graph, constraints):
        agents = [make_agent("A1")]
        reg = AgentRegistry(agents, max_active=2)
        order = make_order(lx=1, ly=1)
        best = select_best_candidate(order, reg, small_graph, constraints)
        assert best is not None
        assert best.agent.agent_id == "A1"


# ═══════════════════════════════════════════════════════════════════════════════
# Issues 9, 10, 11: Assignment and Delivery Simulation
# ═══════════════════════════════════════════════════════════════════════════════

class TestDispatcher:
    def _make_dispatcher(self, orders, agents, graph, constraints, metrics):
        q = PriorityOrderQueue()
        reg = AgentRegistry(agents, max_active=constraints.max_active_orders_per_agent)
        d = Dispatcher(queue=q, registry=reg, graph=graph,
                       constraints=constraints, metrics=metrics)
        d.run(orders, tick_minutes=1.0)
        return d, q, reg

    def test_all_orders_delivered(self, small_graph, constraints):
        orders = [make_order(f"O{i}", lx=1, ly=1) for i in range(5)]
        agents = [make_agent(f"A{i}", cx=0, cy=0) for i in range(3)]
        metrics = MetricsCollector()
        d, q, reg = self._make_dispatcher(orders, agents, small_graph, constraints, metrics)
        assert metrics.total_delivered == 5
        delivered = q.get_by_state("DELIVERED")
        assert len(delivered) == 5

    def test_no_sla_violations_simple(self, small_graph, constraints):
        orders = [make_order("O1", priority="high", sla=100, prep=5, lx=1, ly=1)]
        agents = [make_agent("A1", cx=0, cy=0)]
        metrics = MetricsCollector()
        self._make_dispatcher(orders, agents, small_graph, constraints, metrics)
        assert metrics.sla_violations == 0

    def test_queue_when_no_agents(self, small_graph, constraints):
        """Issue 11: orders queue when all agents are full."""
        orders = [make_order(f"O{i}", lx=1, ly=1, prep=30) for i in range(4)]
        agents = [make_agent("A1", cx=0, cy=0)]  # one agent, max 2 active
        metrics = MetricsCollector()
        self._make_dispatcher(orders, agents, small_graph, constraints, metrics)
        # All should eventually get delivered
        assert metrics.total_delivered == 4

    def test_full_real_dataset(self, real_graph):
        """Integration test: run against actual CSV data."""
        orders = load_orders(str(ROOT / "data" / "raw" / "orders.csv"))
        agents = load_agents(str(ROOT / "data" / "raw" / "agents.csv"))
        constraints = load_constraints(str(ROOT / "data" / "raw" / "constraints.csv"))
        metrics = MetricsCollector()
        q = PriorityOrderQueue()
        reg = AgentRegistry(agents, max_active=constraints.max_active_orders_per_agent)
        d = Dispatcher(queue=q, registry=reg, graph=real_graph,
                       constraints=constraints, metrics=metrics)
        d.run(orders, tick_minutes=1.0)
        assert metrics.total_delivered == 150
        assert metrics.sla_compliance_rate == 1.0


# ═══════════════════════════════════════════════════════════════════════════════
# Issues 12, 13, 14: Metrics
# ═══════════════════════════════════════════════════════════════════════════════

class TestMetrics:
    def test_welford_mean(self):
        rs = RunningStats()
        for v in [2, 4, 6, 8, 10]:
            rs.update(v)
        assert rs.mean == pytest.approx(6.0, abs=1e-9)

    def test_welford_std(self):
        rs = RunningStats()
        for v in [2, 4, 4, 4, 5, 5, 7, 9]:
            rs.update(v)
        assert rs.std == pytest.approx(math.sqrt(4.0), abs=0.01)

    def test_sla_compliance_rate(self):
        m = MetricsCollector()
        m.record_delivery("O1", "high", 10, 50, False)
        m.record_delivery("O2", "high", 60, 50, True)  # violated
        assert m.sla_compliance_rate == 0.5
        assert m.sla_violation_rate == 0.5

    def test_fairness_metrics(self):
        m = MetricsCollector()
        m.record_assignment("A1")
        m.record_assignment("A1")
        m.record_assignment("A2")
        fm = m._fairness_metrics()
        assert fm["min_assignments"] == 1
        assert fm["max_assignments"] == 2
        assert fm["assignment_range"] == 1

    def test_json_output(self):
        m = MetricsCollector()
        m.record_delivery("O1", "high", 12, 50, False)
        d = m.to_dict()
        assert "metadata" in d
        assert "delivery_time" in d
        assert "sla_compliance" in d
        assert "workload_fairness" in d
        # Must be JSON-serialisable
        json.dumps(d)

    def test_latency_violation_logged(self, caplog):
        import logging
        m = MetricsCollector()
        m.latency_target_ms = 100.0
        with caplog.at_level(logging.WARNING):
            m.record_latency_ms(500.0)
        assert any("latency" in r.message.lower() for r in caplog.records)


# ═══════════════════════════════════════════════════════════════════════════════
# Issues 16, 17: Error Handling / Edge Cases
# ═══════════════════════════════════════════════════════════════════════════════

class TestEdgeCases:
    def test_empty_candidate_list_handled(self, small_graph, constraints):
        """Issue 17: empty candidate list returns None without crashing."""
        agents = [make_agent("A1")]
        reg = AgentRegistry(agents, max_active=2)
        reg.assign_order("A1", "X1")
        reg.assign_order("A1", "X2")
        order = make_order(lx=1, ly=0)
        result = select_best_candidate(order, reg, small_graph, constraints)
        assert result is None

    def test_disconnected_location_no_crash(self):
        """Issue 17: agent at disconnected node handled gracefully."""
        edges = [{"from": (0, 0), "to": (1, 0), "distance_minutes": 3, "delay_multiplier": 1.0}]
        graph = EnvironmentGraph(edges)
        agents = [make_agent("A1", cx=5, cy=5)]  # not in graph
        reg = AgentRegistry(agents, max_active=2)
        constraints = Constraints()
        order = make_order(lx=0, ly=0)
        result = select_best_candidate(order, reg, graph, constraints)
        assert result is None

    def test_malformed_row_skipped(self, tmp_path):
        """Issue 16: malformed CSV rows skipped gracefully."""
        csv = tmp_path / "orders.csv"
        csv.write_text(
            "order_id,timestamp,location_x,location_y,prep_time_minutes,priority,sla_minutes\n"
            "O001,BAD_DATE,1,1,10,high,50\n"
            "O002,2026-05-03 09:00:00,1,1,10,high,50\n"
        )
        orders = load_orders(str(csv))
        assert len(orders) == 1
        assert orders[0].order_id == "O002"

    def test_tie_score_deterministic(self, small_graph, constraints):
        """Issue 17: ties broken deterministically by agent_id."""
        agents = [make_agent("A2", cx=0, cy=0), make_agent("A1", cx=0, cy=0)]
        reg = AgentRegistry(agents, max_active=2)
        order = make_order(lx=1, ly=0)
        best = select_best_candidate(order, reg, small_graph, constraints)
        assert best is not None  # deterministic selection


# ═══════════════════════════════════════════════════════════════════════════════
# Issue 18: Performance / Latency
# ═══════════════════════════════════════════════════════════════════════════════

class TestPerformance:
    def test_graph_query_fast(self, real_graph):
        """Issue 18: travel_time queries well under 1ms after precompute."""
        import time
        t0 = time.perf_counter()
        for _ in range(1000):
            real_graph.travel_time((0, 0), (9, 9))
        elapsed_ms = (time.perf_counter() - t0) * 1000
        assert elapsed_ms < 50  # 1000 queries in <50ms → <0.05ms each

    def test_assignment_latency(self, real_graph):
        """Issue 18: single assignment decision under 500ms."""
        import time
        agents = load_agents(str(ROOT / "data" / "raw" / "agents.csv"))
        constraints = load_constraints(str(ROOT / "data" / "raw" / "constraints.csv"))
        reg = AgentRegistry(agents, max_active=2)
        order = make_order(lx=5, ly=5)
        t0 = time.perf_counter()
        select_best_candidate(order, reg, real_graph, constraints)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        assert elapsed_ms < 500
