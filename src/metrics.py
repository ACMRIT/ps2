"""
Issues 12, 13, 14, 15: Metrics collection and structured output.
Uses Welford's algorithm for online mean/variance (Issue 12).
"""

import json
import logging
import math
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)


# ─── Welford running statistics ──────────────────────────────────────────────

class RunningStats:
    """Online mean and variance via Welford's algorithm (Issue 12)."""

    def __init__(self):
        self.n: int = 0
        self._mean: float = 0.0
        self._M2: float = 0.0

    def update(self, value: float) -> None:
        self.n += 1
        delta = value - self._mean
        self._mean += delta / self.n
        delta2 = value - self._mean
        self._M2 += delta * delta2

    @property
    def mean(self) -> float:
        return self._mean if self.n > 0 else 0.0

    @property
    def variance(self) -> float:
        return self._M2 / self.n if self.n > 0 else 0.0

    @property
    def std(self) -> float:
        return math.sqrt(self.variance)

    def to_dict(self) -> dict:
        return {"count": self.n, "mean": round(self.mean, 3), "std": round(self.std, 3)}


# ─── Metric accumulators ─────────────────────────────────────────────────────

@dataclass
class MetricsCollector:
    # Delivery time (Issue 12)
    delivery_time_overall: RunningStats = field(default_factory=RunningStats)
    delivery_time_by_priority: Dict[str, RunningStats] = field(
        default_factory=lambda: {"high": RunningStats(), "normal": RunningStats(), "low": RunningStats()}
    )

    # SLA compliance (Issue 13)
    total_delivered: int = 0
    sla_violations: int = 0
    sla_margin_sum: float = 0.0           # sum of (deadline - actual)
    violations_by_priority: Dict[str, int] = field(
        default_factory=lambda: {"high": 0, "normal": 0, "low": 0}
    )
    delivered_by_priority: Dict[str, int] = field(
        default_factory=lambda: {"high": 0, "normal": 0, "low": 0}
    )

    # Workload fairness (Issue 14)
    agent_assignments: Dict[str, int] = field(default_factory=dict)

    # Latency tracking (Issue 18)
    decision_latencies_ms: List[float] = field(default_factory=list)
    latency_target_ms: float = 5000.0

    def record_delivery(
        self,
        order_id: str,
        priority: str,
        delivery_time_minutes: float,
        sla_minutes: float,
        sla_violated: bool,
    ) -> None:
        """Record a completed delivery for all metric categories."""
        self.total_delivered += 1
        self.delivery_time_overall.update(delivery_time_minutes)
        self.delivery_time_by_priority[priority].update(delivery_time_minutes)

        self.delivered_by_priority[priority] += 1
        margin = sla_minutes - delivery_time_minutes
        self.sla_margin_sum += margin
        if sla_violated:
            self.sla_violations += 1
            self.violations_by_priority[priority] += 1

    def record_assignment(self, agent_id: str) -> None:
        self.agent_assignments[agent_id] = self.agent_assignments.get(agent_id, 0) + 1

    def record_latency_ms(self, latency_ms: float) -> None:
        self.decision_latencies_ms.append(latency_ms)
        if latency_ms > self.latency_target_ms:
            logger.warning("Decision latency %.1fms exceeds target %.1fms",
                           latency_ms, self.latency_target_ms)

    # ── Derived metrics ───────────────────────────────────────────────────────

    @property
    def sla_compliance_rate(self) -> float:
        if self.total_delivered == 0:
            return 1.0
        return round(1.0 - self.sla_violations / self.total_delivered, 4)

    @property
    def sla_violation_rate(self) -> float:
        if self.total_delivered == 0:
            return 0.0
        return round(self.sla_violations / self.total_delivered, 4)

    @property
    def avg_sla_margin(self) -> float:
        if self.total_delivered == 0:
            return 0.0
        return round(self.sla_margin_sum / self.total_delivered, 3)

    def _fairness_metrics(self) -> dict:
        """Issue 14: load variance, std-dev, min/max."""
        if not self.agent_assignments:
            return {"load_variance": 0.0, "load_std": 0.0, "min_assignments": 0,
                    "max_assignments": 0, "assignment_range": 0}
        vals = list(self.agent_assignments.values())
        mn = min(vals)
        mx = max(vals)
        mean = sum(vals) / len(vals)
        variance = sum((v - mean) ** 2 for v in vals) / len(vals)
        return {
            "load_variance": round(variance, 3),
            "load_std": round(math.sqrt(variance), 3),
            "min_assignments": mn,
            "max_assignments": mx,
            "assignment_range": mx - mn,
            "mean_assignments": round(mean, 3),
        }

    def _latency_metrics(self) -> dict:
        if not self.decision_latencies_ms:
            return {}
        ls = self.decision_latencies_ms
        return {
            "count": len(ls),
            "mean_ms": round(sum(ls) / len(ls), 2),
            "max_ms": round(max(ls), 2),
            "min_ms": round(min(ls), 2),
            "violations": sum(1 for l in ls if l > self.latency_target_ms),
        }

    # ── Issue 15: Structured JSON export ─────────────────────────────────────

    def to_dict(self, dataset_name: str = "orders") -> dict:
        return {
            "metadata": {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "dataset": dataset_name,
                "total_orders_delivered": self.total_delivered,
                "total_sla_violations": self.sla_violations,
            },
            "delivery_time": {
                "overall": self.delivery_time_overall.to_dict(),
                "by_priority": {p: s.to_dict() for p, s in self.delivery_time_by_priority.items()},
            },
            "sla_compliance": {
                "compliance_rate": self.sla_compliance_rate,
                "violation_rate": self.sla_violation_rate,
                "avg_sla_margin_minutes": self.avg_sla_margin,
                "violations_by_priority": self.violations_by_priority,
                "delivered_by_priority": self.delivered_by_priority,
            },
            "workload_fairness": self._fairness_metrics(),
            "decision_latency": self._latency_metrics(),
        }

    def to_json(self, dataset_name: str = "orders", indent: int = 2) -> str:
        return json.dumps(self.to_dict(dataset_name), indent=indent)

    def summary(self) -> str:
        """Issue 15: Human-readable summary."""
        lines = [
            "═" * 55,
            "  SMART DELIVERY DISPATCH — METRICS SUMMARY",
            "═" * 55,
            f"  Orders delivered    : {self.total_delivered}",
            f"  SLA compliance      : {self.sla_compliance_rate * 100:.1f}%",
            f"  SLA violations      : {self.sla_violations}",
            f"  Avg delivery time   : {self.delivery_time_overall.mean:.1f} min  (±{self.delivery_time_overall.std:.1f})",
            f"  Avg SLA margin      : {self.avg_sla_margin:.1f} min",
            "── By priority ──────────────────────────────────────",
        ]
        for p in ("high", "normal", "low"):
            s = self.delivery_time_by_priority[p]
            v = self.violations_by_priority[p]
            d = self.delivered_by_priority[p]
            lines.append(
                f"  {p:6s}  delivered={d:3d}  avg={s.mean:.1f}m  violations={v}"
            )
        fm = self._fairness_metrics()
        lines += [
            "── Workload fairness ────────────────────────────────",
            f"  Assignments  min={fm['min_assignments']}  max={fm['max_assignments']}"
            f"  range={fm['assignment_range']}  std={fm['load_std']:.2f}",
            "═" * 55,
        ]
        return "\n".join(lines)
