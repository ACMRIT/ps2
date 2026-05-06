"""
Issue 20, 15: Main entry point — wires everything together and outputs results.
"""

import json
import logging
import os
import sys
import time
from pathlib import Path

# Ensure project root is on sys.path
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.agent_registry import AgentRegistry
from src.data_loader import load_agents, load_constraints, load_environment_edges, load_orders
from src.dispatcher import Dispatcher
from src.graph import EnvironmentGraph
from src.metrics import MetricsCollector
from src.order_queue import PriorityOrderQueue

# ── Logging setup ─────────────────────────────────────────────────────────────

def _setup_logging(level: str = "INFO") -> None:
    fmt = "%(asctime)s  %(levelname)-8s  %(name)s — %(message)s"
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO),
                        format=fmt, datefmt="%H:%M:%S")


# ── Path configuration ────────────────────────────────────────────────────────

DATA_DIR = ROOT / "data" / "raw"
OUTPUT_DIR = ROOT / "output"

ORDERS_CSV      = DATA_DIR / "orders.csv"
AGENTS_CSV      = DATA_DIR / "agents.csv"
ENV_EDGES_CSV   = DATA_DIR / "environment_edges.csv"
CONSTRAINTS_CSV = DATA_DIR / "constraints.csv"

METRICS_JSON    = OUTPUT_DIR / "metrics.json"
ASSIGNMENTS_LOG = OUTPUT_DIR / "assignments.log"


def main():
    _setup_logging("INFO")
    logger = logging.getLogger("main")

    t_start = time.perf_counter()

    # ── 1. Load data ─────────────────────────────────────────────────────────
    logger.info("Loading data from %s …", DATA_DIR)

    try:
        orders      = load_orders(str(ORDERS_CSV))
        agents      = load_agents(str(AGENTS_CSV))
        edges       = load_environment_edges(str(ENV_EDGES_CSV))
        constraints = load_constraints(str(CONSTRAINTS_CSV))
    except (FileNotFoundError, ValueError) as exc:
        logger.critical("Data loading failed: %s", exc)
        sys.exit(1)

    if not orders:
        logger.critical("No valid orders to process, exiting.")
        sys.exit(1)
    if not agents:
        logger.critical("No valid agents, exiting.")
        sys.exit(1)

    # ── 2. Build graph ───────────────────────────────────────────────────────
    logger.info("Building environment graph …")
    graph = EnvironmentGraph(edges)

    # Validate agent locations against graph (Issue 2)
    for agent in agents:
        if not graph.validate_location(agent.current_location):
            logger.warning("Agent %s location %s not in graph — may be isolated",
                           agent.agent_id, agent.current_location)

    # ── 3. Initialise components ─────────────────────────────────────────────
    queue    = PriorityOrderQueue()
    registry = AgentRegistry(agents, max_active=constraints.max_active_orders_per_agent)
    metrics  = MetricsCollector()
    metrics.latency_target_ms = constraints.decision_latency_target_seconds * 1000

    # Objective weights (Issue 8)
    weights = {
        "delivery_time": constraints.weight_delivery_time,
        "sla_risk":      constraints.weight_sla_risk,
        "workload":      constraints.weight_workload,
        "priority":      constraints.weight_priority,
        "rating":        constraints.weight_rating,
    }

    # ── 4. Run simulation ────────────────────────────────────────────────────
    logger.info("Starting dispatch simulation for %d orders …", len(orders))
    dispatcher = Dispatcher(
        queue=queue,
        registry=registry,
        graph=graph,
        constraints=constraints,
        metrics=metrics,
        scoring_weights=weights,
    )
    dispatcher.run(orders, tick_minutes=1.0)

    # ── 5. Output results ─────────────────────────────────────────────────────
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # JSON metrics (Issue 15)
    metrics_dict = metrics.to_dict(dataset_name="orders")
    with open(METRICS_JSON, "w") as f:
        json.dump(metrics_dict, f, indent=2)
    logger.info("Metrics written to %s", METRICS_JSON)

    # Human-readable summary
    print("\n" + metrics.summary())

    elapsed = time.perf_counter() - t_start
    logger.info("Total wall-clock time: %.2f s", elapsed)


if __name__ == "__main__":
    main()
