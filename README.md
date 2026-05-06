# Smart Delivery Dispatch System

## Team Information
- **Team Name**: TOP-G
- **Year**: 2026
- **All-Female Team**: No

## Architecture Overview

Our system implements a **greedy multi-objective dispatch pipeline** designed for high-throughput real-time operations. 

- **Dispatch Strategy**: We use a simulation-clock-driven approach that processes order arrivals in 1-minute ticks. Assignments are made using a priority-first greedy selection.
- **Scoring Logic**: Agents are scored for each order based on a weighted linear combination of five factors: **Delivery Time** (distance + prep), **SLA Risk** (urgency based on deadline), **Workload Fairness** (cumulative assignments), **Priority Boost** (weighted multipliers), and **Agent Rating**. The system selects the candidate that minimizes this composite cost.
- **Management**: 
    - **SLA/Priority**: A min-heap keyed by `(priority, timestamp)` ensures strict tiered processing. 
    - **Capacity**: A strict concurrency limit of **2 active orders** per agent is enforced via the Agent Registry.
- **Pipeline**:
    1. **Ingest**: Orders are loaded into a priority heap upon arrival.
    2. **Candidate Generation**: Available agents are filtered by graph connectivity.
    3. **Optimization**: Shortest paths are resolved via **Floyd-Warshall** precomputation for O(1) lookups.
    4. **Execution**: Atomic state updates move orders from `PENDING` to `DELIVERED`.

**Note:** Please do not change the format or spelling of anything in this README. The fields are extracted using a script, so any changes to the structure or formatting may break the extraction process.

## Issue Resolution Summary

| Issue | Resolution Description |
| :--- | :--- |
| **Issue 1** | Implemented `load_orders` in `src/data_loader.py` with full CSV validation and skip-on-error logic. |
| **Issue 2** | Implemented `load_agents` with rating clamping and graph-location referential integrity checks in `main.py`. |
| **Issue 3** | Built `EnvironmentGraph` in `src/graph.py` supporting Floyd-Warshall precomputation and Dijkstra for routing. |
| **Issue 4** | Created `PriorityOrderQueue` using a min-heap keyed by `(priority, timestamp)` for strict tiered dispatch. |
| **Issue 5** | Developed `AgentRegistry` to track location, workload (max 2), and availability state in O(1). |
| **Issue 6** | Implemented `generate_candidates` in `src/scorer.py` to filter agents by path connectivity and capacity. |
| **Issue 7** | Developed a multi-objective `score_candidates` function using weighted normalization of 5 key factors. |
| **Issue 8** | Added support for tuning objective weights via `constraints.csv` and interactive UI sliders. |
| **Issue 9** | Orchestrated atomic state updates between queue and registry within `Dispatcher._attempt_assignments`. |
| **Issue 10** | Implemented `_complete_delivery` to handle flight removal, agent relocation, and SLA verification. |
| **Issue 11** | Designed `Dispatcher` to auto-retry assignments upon every delivery completion to clear backlogs. |
| **Issue 12** | Integrated Welford's algorithm in `src/metrics.py` for numerically stable online mean tracking. |
| **Issue 13** | Implemented SLA violation tracking and average margin calculation reported by priority tier. |
| **Issue 14** | Added calculation of assignment variance and standard deviation to monitor workload fairness. |
| **Issue 15** | Developed `MetricsCollector.to_json()` for structured exports and a human-readable summary method. |
| **Issue 16** | Robust error handling in `data_loader.py` for missing columns, file errors, and malformed numeric fields. |
| **Issue 17** | Handled disconnected graphs, full agents, and stale deadlines with descriptive logging warnings. |
| **Issue 18** | Achieved sub-millisecond query time via $O(1)$ routing lookups and implemented latency monitoring. |
| **Issue 19** | Optimized processing pipeline to exceed 100 orders/min throughput, tracked via wall-clock time. |
| **Issue 20** | Completed comprehensive documentation of the greedy dispatch strategy and project architecture. |
