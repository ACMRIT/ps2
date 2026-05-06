"""
Issue 3, 17: Build environment graph, compute shortest paths (Floyd-Warshall for small
graphs, Dijkstra for larger ones), handle disconnected locations.
"""

import heapq
import logging
import math
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

Location = Tuple[int, int]
INF = float("inf")

# Threshold: use Floyd-Warshall below this node count, Dijkstra above
FLOYD_WARSHALL_THRESHOLD = 200


class EnvironmentGraph:
    """Undirected weighted graph over (x, y) grid locations."""

    def __init__(self, edges: List[dict]):
        self._adj: Dict[Location, List[Tuple[Location, float]]] = {}
        self._nodes: set = set()
        self._dist_cache: Dict[Tuple[Location, Location], float] = {}
        self._precomputed: bool = False

        for e in edges:
            src: Location = e["from"]
            dst: Location = e["to"]
            weight: float = e["distance_minutes"] * e["delay_multiplier"]

            self._nodes.add(src)
            self._nodes.add(dst)
            self._adj.setdefault(src, []).append((dst, weight))
            # Bidirectional graph
            self._adj.setdefault(dst, []).append((src, weight))

        logger.info("Graph built: %d nodes, %d directed edges",
                    len(self._nodes), sum(len(v) for v in self._adj.values()))

        if len(self._nodes) <= FLOYD_WARSHALL_THRESHOLD:
            self._precompute_floyd_warshall()
        else:
            logger.info("Graph too large for Floyd-Warshall; will use Dijkstra on demand")

    # ── Shortest path precomputation ─────────────────────────────────────────

    def _precompute_floyd_warshall(self) -> None:
        """Issue 3: Floyd-Warshall for small graphs; O(V³)."""
        nodes = sorted(self._nodes)
        n = len(nodes)
        idx = {node: i for i, node in enumerate(nodes)}

        # Initialize distance matrix
        dist = [[INF] * n for _ in range(n)]
        for i in range(n):
            dist[i][i] = 0.0
        for src, neighbours in self._adj.items():
            for dst, w in neighbours:
                i, j = idx[src], idx[dst]
                dist[i][j] = min(dist[i][j], w)

        # Relax
        for k in range(n):
            for i in range(n):
                if dist[i][k] == INF:
                    continue
                for j in range(n):
                    if dist[i][k] + dist[k][j] < dist[i][j]:
                        dist[i][j] = dist[i][k] + dist[k][j]

        # Store in cache
        for i, src in enumerate(nodes):
            for j, dst in enumerate(nodes):
                self._dist_cache[(src, dst)] = dist[i][j]

        self._precomputed = True
        logger.info("Floyd-Warshall precomputed for %d nodes", n)

    def _dijkstra(self, src: Location, dst: Location) -> float:
        """Dijkstra's algorithm for on-demand queries (large graphs). Issue 17: handles disconnected."""
        if src not in self._nodes:
            return INF
        dist: Dict[Location, float] = {src: 0.0}
        heap = [(0.0, src)]
        while heap:
            d, u = heapq.heappop(heap)
            if u == dst:
                return d
            if d > dist.get(u, INF):
                continue
            for v, w in self._adj.get(u, []):
                nd = d + w
                if nd < dist.get(v, INF):
                    dist[v] = nd
                    heapq.heappush(heap, (nd, v))
        return INF  # disconnected

    # ── Public API ────────────────────────────────────────────────────────────

    def travel_time(self, src: Location, dst: Location) -> float:
        """Return travel time in minutes between two (x, y) locations.
        Returns float('inf') if no path exists (Issue 17).
        """
        if src == dst:
            return 0.0

        # Check in-memory cache (populated by Floyd-Warshall or previous Dijkstra)
        key = (src, dst)
        if key in self._dist_cache:
            return self._dist_cache[key]

        # Lazy Dijkstra for large graphs
        t = self._dijkstra(src, dst)
        self._dist_cache[key] = t
        return t

    def has_path(self, src: Location, dst: Location) -> bool:
        return self.travel_time(src, dst) < INF

    @property
    def nodes(self) -> set:
        return self._nodes

    def validate_location(self, loc: Location) -> bool:
        return loc in self._nodes
