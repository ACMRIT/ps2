"""
Issue 1, 2, 3, 16: Load and validate CSV data for orders, agents, environment.
"""

import csv
import logging
import os
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

# ─── Data Models ────────────────────────────────────────────────────────────

@dataclass
class Order:
    order_id: str
    timestamp: datetime
    location_x: int
    location_y: int
    prep_time_minutes: float
    priority: str           # "high" | "normal" | "low"
    sla_minutes: float
    state: str = "PENDING"  # PENDING → ASSIGNED → IN_TRANSIT → DELIVERED
    assigned_agent_id: Optional[str] = None
    assigned_at: Optional[datetime] = None
    delivered_at: Optional[datetime] = None
    sla_violated: bool = False

    @property
    def location(self) -> Tuple[int, int]:
        return (self.location_x, self.location_y)


@dataclass
class Agent:
    agent_id: str
    current_x: int
    current_y: int
    rating: float
    active_orders: List[str] = field(default_factory=list)
    cumulative_assignments: int = 0

    @property
    def available(self) -> bool:
        return len(self.active_orders) < 2

    @property
    def current_location(self) -> Tuple[int, int]:
        return (self.current_x, self.current_y)


@dataclass
class Constraints:
    max_active_orders_per_agent: int = 2
    decision_latency_target_seconds: float = 5.0
    default_sla_minutes: float = 50.0
    priority_weight_high: float = 1.5
    priority_weight_normal: float = 1.0
    priority_weight_low: float = 0.8
    # Objective Weights (Issue 8)
    weight_delivery_time: float = 0.35
    weight_sla_risk: float = 0.30
    weight_workload: float = 0.20
    weight_priority: float = 0.10
    weight_rating: float = 0.05


# ─── Validators ─────────────────────────────────────────────────────────────

VALID_PRIORITIES = {"high", "normal", "low"}
VALID_STATES = {"PENDING", "ASSIGNED", "IN_TRANSIT", "DELIVERED"}


def _parse_int(value: str, field_name: str, record_id: str) -> Optional[int]:
    try:
        return int(value)
    except (ValueError, TypeError):
        logger.error("Record %s: field '%s' has invalid integer value '%s'", record_id, field_name, value)
        return None


def _parse_float(value: str, field_name: str, record_id: str) -> Optional[float]:
    try:
        return float(value)
    except (ValueError, TypeError):
        logger.error("Record %s: field '%s' has invalid float value '%s'", record_id, field_name, value)
        return None


def _parse_datetime(value: str, record_id: str) -> Optional[datetime]:
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(value.strip(), fmt)
        except ValueError:
            continue
    logger.error("Record %s: timestamp '%s' could not be parsed", record_id, value)
    return None


# ─── Loaders ─────────────────────────────────────────────────────────────────

def load_orders(filepath: str) -> List[Order]:
    """Issue 1: Load and validate orders CSV."""
    if not os.path.isfile(filepath):
        raise FileNotFoundError(f"Orders CSV not found: {filepath}")

    required_fields = {"order_id", "timestamp", "location_x", "location_y",
                       "prep_time_minutes", "priority", "sla_minutes"}
    orders: List[Order] = []
    skipped = 0

    with open(filepath, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if not required_fields.issubset(set(reader.fieldnames or [])):
            missing = required_fields - set(reader.fieldnames or [])
            raise ValueError(f"Orders CSV missing required columns: {missing}")

        for row in reader:
            oid = row.get("order_id", "UNKNOWN").strip()
            if not oid:
                logger.warning("Skipping row with empty order_id")
                skipped += 1
                continue

            ts = _parse_datetime(row.get("timestamp", ""), oid)
            lx = _parse_int(row.get("location_x", ""), "location_x", oid)
            ly = _parse_int(row.get("location_y", ""), "location_y", oid)
            pt = _parse_float(row.get("prep_time_minutes", ""), "prep_time_minutes", oid)
            pr = row.get("priority", "").strip().lower()
            sl = _parse_float(row.get("sla_minutes", ""), "sla_minutes", oid)

            if any(v is None for v in [ts, lx, ly, pt, sl]):
                logger.error("Skipping order %s due to invalid numeric fields", oid)
                skipped += 1
                continue
            if pr not in VALID_PRIORITIES:
                logger.error("Skipping order %s: invalid priority '%s'", oid, pr)
                skipped += 1
                continue
            if pt < 0:
                logger.warning("Order %s: negative prep_time_minutes (%s), clamping to 0", oid, pt)
                pt = 0.0
            if sl <= 0:
                logger.error("Skipping order %s: sla_minutes must be positive (%s)", oid, sl)
                skipped += 1
                continue

            orders.append(Order(
                order_id=oid,
                timestamp=ts,
                location_x=lx,
                location_y=ly,
                prep_time_minutes=pt,
                priority=pr,
                sla_minutes=sl,
            ))

    logger.info("Loaded %d orders (%d skipped)", len(orders), skipped)
    return orders


def load_agents(filepath: str) -> List[Agent]:
    """Issue 2: Load and validate agents CSV."""
    if not os.path.isfile(filepath):
        raise FileNotFoundError(f"Agents CSV not found: {filepath}")

    required_fields = {"agent_id", "current_x", "current_y", "rating"}
    agents: List[Agent] = []
    skipped = 0

    with open(filepath, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if not required_fields.issubset(set(reader.fieldnames or [])):
            missing = required_fields - set(reader.fieldnames or [])
            raise ValueError(f"Agents CSV missing required columns: {missing}")

        for row in reader:
            aid = row.get("agent_id", "UNKNOWN").strip()
            if not aid:
                logger.warning("Skipping row with empty agent_id")
                skipped += 1
                continue

            cx = _parse_int(row.get("current_x", ""), "current_x", aid)
            cy = _parse_int(row.get("current_y", ""), "current_y", aid)
            rt = _parse_float(row.get("rating", ""), "rating", aid)

            if any(v is None for v in [cx, cy, rt]):
                logger.error("Skipping agent %s due to invalid fields", aid)
                skipped += 1
                continue
            if not (0.0 <= rt <= 5.0):
                logger.warning("Agent %s: rating %.2f out of [0,5] range, clamping", aid, rt)
                rt = max(0.0, min(5.0, rt))

            agents.append(Agent(
                agent_id=aid,
                current_x=cx,
                current_y=cy,
                rating=rt,
            ))

    logger.info("Loaded %d agents (%d skipped)", len(agents), skipped)
    return agents


def load_environment_edges(filepath: str) -> List[dict]:
    """Issue 3: Load environment graph edges CSV."""
    if not os.path.isfile(filepath):
        raise FileNotFoundError(f"Environment edges CSV not found: {filepath}")

    required_fields = {"from_x", "from_y", "to_x", "to_y", "distance_minutes", "delay_multiplier"}
    edges: List[dict] = []
    skipped = 0

    with open(filepath, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        if not required_fields.issubset(set(reader.fieldnames or [])):
            missing = required_fields - set(reader.fieldnames or [])
            raise ValueError(f"Environment CSV missing required columns: {missing}")

        for i, row in enumerate(reader, start=2):
            fx = _parse_int(row.get("from_x", ""), "from_x", f"row{i}")
            fy = _parse_int(row.get("from_y", ""), "from_y", f"row{i}")
            tx = _parse_int(row.get("to_x", ""), "to_x", f"row{i}")
            ty = _parse_int(row.get("to_y", ""), "to_y", f"row{i}")
            dist = _parse_float(row.get("distance_minutes", ""), "distance_minutes", f"row{i}")
            delay = _parse_float(row.get("delay_multiplier", ""), "delay_multiplier", f"row{i}")

            if any(v is None for v in [fx, fy, tx, ty, dist, delay]):
                skipped += 1
                continue
            if dist < 0:
                logger.warning("Row %d: negative distance, skipping", i)
                skipped += 1
                continue

            edges.append({
                "from": (fx, fy), "to": (tx, ty),
                "distance_minutes": dist, "delay_multiplier": delay,
            })

    logger.info("Loaded %d environment edges (%d skipped)", len(edges), skipped)
    return edges


def load_constraints(filepath: str) -> Constraints:
    """Load system constraints from CSV."""
    if not os.path.isfile(filepath):
        logger.warning("Constraints CSV not found at %s, using defaults", filepath)
        return Constraints()

    c = Constraints()
    with open(filepath, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for row in reader:
            key = row.get("constraint", "").strip()
            val = row.get("value", "").strip()
            if not key or not val:
                continue
            try:
                if key == "max_active_orders_per_agent":
                    c.max_active_orders_per_agent = int(val)
                elif key == "decision_latency_target_seconds":
                    c.decision_latency_target_seconds = float(val)
                elif key == "default_sla_minutes":
                    c.default_sla_minutes = float(val)
                elif key == "priority_weight_high":
                    c.priority_weight_high = float(val)
                elif key == "priority_weight_normal":
                    c.priority_weight_normal = float(val)
                elif key == "priority_weight_low":
                    c.priority_weight_low = float(val)
                elif key == "weight_delivery_time":
                    c.weight_delivery_time = float(val)
                elif key == "weight_sla_risk":
                    c.weight_sla_risk = float(val)
                elif key == "weight_workload":
                    c.weight_workload = float(val)
                elif key == "weight_priority":
                    c.weight_priority = float(val)
                elif key == "weight_rating":
                    c.weight_rating = float(val)
            except ValueError:
                logger.warning("Constraint '%s': invalid value '%s', using default", key, val)

    logger.info("Loaded constraints: %s", c)
    return c
