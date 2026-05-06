// simulation.js — pure data engine (no DOM)

const PRIORITY_RANK = { high: 0, normal: 1, low: 2 };
const INF = Infinity;

// ── Graph ────────────────────────────────────────────────────────────────────
class Graph {
  constructor(edges) {
    this.nodes = new Set();
    this.adj = {};
    this.dist = {};
    for (const e of edges) {
      const w = e.dist * e.delay;
      this._addEdge(e.from, e.to, w);
      this._addEdge(e.to, e.from, w);
    }
    this._floydWarshall();
  }
  _key(loc) { return `${loc[0]},${loc[1]}`; }
  _addEdge(a, b, w) {
    const ka = this._key(a), kb = this._key(b);
    this.nodes.add(ka);
    this.nodes.add(kb);
    if (!this.adj[ka]) this.adj[ka] = [];
    this.adj[ka].push({ to: kb, w });
  }
  _floydWarshall() {
    const nodes = [...this.nodes];
    const n = nodes.length;
    const idx = {};
    nodes.forEach((k, i) => idx[k] = i);
    const d = Array.from({ length: n }, () => Array(n).fill(INF));
    for (let i = 0; i < n; i++) d[i][i] = 0;
    for (const [src, nbrs] of Object.entries(this.adj))
      for (const { to, w } of nbrs)
        if (w < d[idx[src]][idx[to]]) d[idx[src]][idx[to]] = w;
    for (let k = 0; k < n; k++)
      for (let i = 0; i < n; i++)
        for (let j = 0; j < n; j++)
          if (d[i][k] + d[k][j] < d[i][j]) d[i][j] = d[i][k] + d[k][j];
    for (let i = 0; i < n; i++)
      for (let j = 0; j < n; j++)
        this.dist[`${nodes[i]}|${nodes[j]}`] = d[i][j];
  }
  travel(a, b) {
    if (a[0] === b[0] && a[1] === b[1]) return 0;
    return this.dist[`${this._key(a)}|${this._key(b)}`] ?? INF;
  }
}

// ── Scoring ──────────────────────────────────────────────────────────────────
function scoreCandidate(agent, order, travelTime, agents, constraints, weights, elapsed) {
  const delivery = travelTime + order.prep;
  const maxDelivery = 30;
  const maxAssign = Math.max(...agents.map(a => a.assignments), 1);
  const pw = { high: constraints.priHigh, normal: constraints.priNormal, low: constraints.priLow };
  const slaRemain = order.sla - (elapsed + delivery);
  const slaRatio = Math.max(-1, Math.min(1, slaRemain / order.sla));
  return (
    weights.time    * (delivery / maxDelivery) -
    weights.sla     * slaRatio +
    weights.load    * (agent.assignments / maxAssign) -
    weights.priority * (pw[order.priority] / constraints.priHigh) -
    weights.rating  * (agent.rating / 5)
  );
}

// ── Simulator ────────────────────────────────────────────────────────────────
class Simulator {
  constructor(orders, agents, edges, constraints) {
    this.allOrders  = orders.map(o => ({ ...o, state: 'PENDING', agentId: null }));
    this.agents     = agents.map(a => ({ ...a, active: [], assignments: 0 }));
    this.graph      = new Graph(edges);
    this.constraints = constraints;
    this.weights    = { time: .35, sla: .30, load: .20, priority: .10, rating: .05 };
    this.inFlight   = [];
    this.tick       = 0;
    this.elapsed    = 0;
    this.events     = [];
    this.metrics    = { delivered: 0, violations: 0, totalTime: 0, totalSLA: 0, latencies: [] };
    this.throughput = [];   // [{tick, count}]
    this._tickDelivered = 0;

    const sorted = [...this.allOrders].sort((a, b) => new Date(a.ts) - new Date(b.ts));
    this._arrivals = sorted;
    this._startTs  = new Date(sorted[0].ts).getTime();
    this._pendingArrivals = [...sorted];
  }

  setWeights(w) { this.weights = { ...this.weights, ...w }; }

  step() {
    this.tick++;
    this.elapsed++;
    this._tickDelivered = 0;

    // Ingest arrivals
    const simMs = this._startTs + this.elapsed * 60000;
    while (this._pendingArrivals.length && new Date(this._pendingArrivals[0].ts).getTime() <= simMs) {
      const o = this._pendingArrivals.shift();
      const found = this.allOrders.find(x => x.id === o.id);
      if (found) found.state = 'PENDING';
    }

    // Assign
    this._assign();

    // Advance flights
    for (const f of [...this.inFlight]) {
      f.remaining -= 1;
      if (f.remaining <= 0) this._complete(f);
    }
    this.inFlight = this.inFlight.filter(f => f.remaining > 0);

    this.throughput.push({ tick: this.tick, count: this._tickDelivered });
    return this._isDone();
  }

  _pendingOrders() {
    return this.allOrders.filter(o => o.state === 'PENDING')
      .sort((a, b) => PRIORITY_RANK[a.priority] - PRIORITY_RANK[b.priority] || new Date(a.ts) - new Date(b.ts));
  }

  _availAgents() { return this.agents.filter(a => a.active.length < this.constraints.maxActive); }

  _assign() {
    for (const order of this._pendingOrders()) {
      const avail = this._availAgents();
      if (!avail.length) break;

      const t0 = performance.now();
      let best = null, bestScore = INF;
      for (const agent of avail) {
        const t = this.graph.travel(agent.loc, [order.x, order.y]);
        if (t === INF) continue;
        const s = scoreCandidate(agent, order, t, this.agents, this.constraints, this.weights, this.elapsed);
        if (s < bestScore || (s === bestScore && agent.id < (best?.agent.id ?? ''))) {
          bestScore = s; best = { agent, t };
        }
      }
      const latMs = performance.now() - t0;
      this.metrics.latencies.push(latMs);

      if (!best) { this._log('warn', `${order.id}: no path — queued`); continue; }

      order.state = 'ASSIGNED'; order.agentId = best.agent.id;
      best.agent.active.push(order.id); best.agent.assignments++;
      const delivery = Math.ceil(best.t + order.prep);
      this.inFlight.push({ orderId: order.id, agentId: best.agent.id, remaining: delivery, dest: [order.x, order.y], sla: order.sla, priority: order.priority, startElapsed: this.elapsed });
      order.state = 'IN_TRANSIT';
      this._log('assign', `${order.id} → ${best.agent.id} (${best.t.toFixed(1)}m travel, ${order.priority})`);
    }
  }

  _complete(f) {
    const order = this.allOrders.find(o => o.id === f.orderId);
    const agent  = this.agents.find(a => a.id === f.agentId);
    const actual = this.elapsed - f.startElapsed;
    const violated = actual > f.sla;
    if (order) order.state = 'DELIVERED';
    if (agent) { agent.active = agent.active.filter(id => id !== f.orderId); agent.loc = f.dest; }
    this.metrics.delivered++;
    this.metrics.totalTime += actual;
    this.metrics.totalSLA  += f.sla;
    if (violated) { this.metrics.violations++; this._log('warn', `${f.orderId}: SLA violated (${actual}m > ${f.sla}m)`); }
    else this._log('deliver', `${f.orderId} delivered in ${actual}m ✓`);
    this._tickDelivered++;
  }

  _log(type, msg) { this.events.push({ type, msg, tick: this.tick }); }

  _isDone() {
    return this._pendingArrivals.length === 0 && this.allOrders.every(o => o.state === 'DELIVERED');
  }

  exportMetrics() {
    const lats = this.metrics.latencies;
    const avgLat = lats.length ? lats.reduce((a, b) => a + b, 0) / lats.length : 0;
    const assignments = {};
    this.agents.forEach(a => assignments[a.id] = a.assignments);
    const vals = Object.values(assignments);
    const mean = vals.reduce((a, b) => a + b, 0) / vals.length;
    const variance = vals.reduce((s, v) => s + (v - mean) ** 2, 0) / vals.length;
    return {
      metadata: { timestamp: new Date().toISOString(), total_delivered: this.metrics.delivered, total_violations: this.metrics.violations },
      delivery_time: { overall_mean: +(this.metrics.totalTime / (this.metrics.delivered || 1)).toFixed(2) },
      sla_compliance: { rate: +(1 - this.metrics.violations / (this.metrics.delivered || 1)).toFixed(4), violations: this.metrics.violations },
      workload_fairness: { load_variance: +variance.toFixed(3), load_std: +Math.sqrt(variance).toFixed(3), min: Math.min(...vals), max: Math.max(...vals) },
      decision_latency: { mean_ms: +avgLat.toFixed(3), count: lats.length }
    };
  }
}
