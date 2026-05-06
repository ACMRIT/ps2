// ui.js — DOM rendering, canvas, charts, controls

// ── Canvas Grid ───────────────────────────────────────────────────────────────
const CELL = 36;
const PAD  = 8;

function drawGrid(canvas, sim) {
  const ctx = canvas.getContext('2d');
  const size = 10;
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  // background
  ctx.fillStyle = '#0f1320';
  ctx.fillRect(0, 0, canvas.width, canvas.height);

  // grid lines
  ctx.strokeStyle = '#ffffff08';
  ctx.lineWidth = 1;
  for (let i = 0; i <= size; i++) {
    ctx.beginPath();
    ctx.moveTo(PAD + i * CELL, PAD);
    ctx.lineTo(PAD + i * CELL, PAD + size * CELL);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(PAD, PAD + i * CELL);
    ctx.lineTo(PAD + size * CELL, PAD + i * CELL);
    ctx.stroke();
  }

  // cell coords
  ctx.fillStyle = '#ffffff18';
  ctx.font = '8px JetBrains Mono, monospace';
  ctx.textAlign = 'center';
  for (let x = 0; x < size; x++)
    for (let y = 0; y < size; y++) {
      const cx = PAD + x * CELL + CELL / 2;
      const cy = PAD + y * CELL + CELL / 2;
      ctx.fillText(`${x},${y}`, cx, cy + 3);
    }

  if (!sim) return;

  // in-transit paths (faint lines agent→order)
  for (const f of sim.inFlight) {
    const agent = sim.agents.find(a => a.id === f.agentId);
    if (!agent) continue;
    const [ax, ay] = agent.loc;
    const [ox, oy] = f.dest;
    ctx.strokeStyle = '#f9731633';
    ctx.lineWidth = 1.5;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(PAD + ax * CELL + CELL / 2, PAD + ay * CELL + CELL / 2);
    ctx.lineTo(PAD + ox * CELL + CELL / 2, PAD + oy * CELL + CELL / 2);
    ctx.stroke();
    ctx.setLineDash([]);
  }

  // orders
  const priColor = { high: '#ef4444', normal: '#f97316', low: '#22c55e' };
  for (const o of sim.allOrders) {
    if (o.state === 'DELIVERED') continue;
    const cx = PAD + o.x * CELL + CELL / 2;
    const cy = PAD + o.y * CELL + CELL / 2;
    const col = priColor[o.priority];
    // outer glow
    ctx.beginPath();
    ctx.arc(cx, cy, 9, 0, Math.PI * 2);
    ctx.fillStyle = col + '33';
    ctx.fill();
    ctx.beginPath();
    ctx.arc(cx, cy, 5, 0, Math.PI * 2);
    ctx.fillStyle = col;
    ctx.fill();
    if (o.state === 'IN_TRANSIT') {
      ctx.strokeStyle = '#f9731699';
      ctx.lineWidth = 1.5;
      ctx.stroke();
    }
  }

  // agents
  for (const agent of sim.agents) {
    const [ax, ay] = agent.loc;
    const cx = PAD + ax * CELL + CELL / 2;
    const cy = PAD + ay * CELL + CELL / 2;
    const busy = agent.active.length > 0;
    ctx.beginPath();
    ctx.arc(cx - 6, cy - 6, 6, 0, Math.PI * 2);
    ctx.fillStyle = busy ? '#6c63ffcc' : '#6c63ff55';
    ctx.fill();
    ctx.strokeStyle = busy ? '#a78bfa' : '#6c63ff88';
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.fillStyle = '#fff';
    ctx.font = 'bold 7px Inter, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText(agent.id.replace('A', ''), cx - 6, cy - 3);
  }
}

// ── Mini Bar Chart ────────────────────────────────────────────────────────────
function drawBarChart(canvas, labels, values, color = '#6c63ff') {
  const ctx = canvas.getContext('2d');
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = '#0f1320';
  ctx.fillRect(0, 0, W, H);

  if (!values.length) return;
  const max = Math.max(...values, 1);
  const bw = Math.max(2, (W - 20) / values.length - 2);

  values.forEach((v, i) => {
    const bh = ((v / max) * (H - 30));
    const bx = 10 + i * ((W - 20) / values.length);
    const by = H - 20 - bh;
    const grad = ctx.createLinearGradient(0, by, 0, H - 20);
    grad.addColorStop(0, color + 'ee');
    grad.addColorStop(1, color + '33');
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.roundRect(bx, by, bw, bh, 2);
    ctx.fill();
  });
  // x-axis label at start/end
  ctx.fillStyle = '#8b92a8';
  ctx.font = '9px Inter, sans-serif';
  ctx.textAlign = 'left';
  if (labels.length) ctx.fillText(labels[0], 10, H - 5);
  ctx.textAlign = 'right';
  if (labels.length > 1) ctx.fillText(labels[labels.length - 1], W - 10, H - 5);
}

// ── Donut Chart ───────────────────────────────────────────────────────────────
function drawDonut(canvas, ok, bad, textEl) {
  const ctx = canvas.getContext('2d');
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);
  const cx = W / 2, cy = H / 2, r = Math.min(cx, cy) - 10, thick = 22;
  const total = ok + bad || 1;
  const okAngle = (ok / total) * Math.PI * 2;

  // track
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.strokeStyle = '#1c2235';
  ctx.lineWidth = thick;
  ctx.stroke();

  // ok
  ctx.beginPath();
  ctx.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + okAngle);
  ctx.strokeStyle = '#22c55e';
  ctx.lineWidth = thick;
  ctx.lineCap = 'round';
  ctx.stroke();

  // bad
  if (bad > 0) {
    ctx.beginPath();
    ctx.arc(cx, cy, r, -Math.PI / 2 + okAngle, -Math.PI / 2 + Math.PI * 2);
    ctx.strokeStyle = '#ef4444';
    ctx.lineWidth = thick;
    ctx.lineCap = 'round';
    ctx.stroke();
  }

  let pct = (ok / total) * 100;
  // Never show 100% when there are violations
  if (bad > 0) pct = Math.min(pct, 99.9);
  if (textEl) textEl.textContent = `${pct.toFixed(1)}%`;
}

// ── Workload Bars ─────────────────────────────────────────────────────────────
function drawWorkload(canvas, agents) {
  const ctx = canvas.getContext('2d');
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);
  ctx.fillStyle = '#0f1320';
  ctx.fillRect(0, 0, W, H);

  const max = Math.max(...agents.map(a => a.assignments), 1);
  const bw = (W - 16) / agents.length - 1;

  agents.forEach((a, i) => {
    const bh = ((a.assignments / max) * (H - 28));
    const bx = 8 + i * ((W - 16) / agents.length);
    const by = H - 22 - bh;
    const busy = a.active.length > 0;
    ctx.fillStyle = busy ? '#6c63ffcc' : '#6c63ff55';
    ctx.beginPath();
    ctx.roundRect(bx, by, bw, bh, 2);
    ctx.fill();
  });

  ctx.fillStyle = '#545c75';
  ctx.font = '8px Inter, sans-serif';
  ctx.textAlign = 'center';
  agents.forEach((a, i) => {
    const bx = 8 + i * ((W - 16) / agents.length) + bw / 2;
    ctx.fillText(a.id.replace('A0', '').replace('A', ''), bx, H - 8);
  });
}

// ── Order Queue List ──────────────────────────────────────────────────────────
let _queueFilter = 'all';
function renderOrderQueue(sim, filter) {
  if (filter) _queueFilter = filter;
  const el = document.getElementById('orderQueue');
  if (!el || !sim) return;
  const orders = sim.allOrders.filter(o => _queueFilter === 'all' || o.state === _queueFilter);
  el.innerHTML = orders.map(o => `
    <div class="order-item order-item--${o.state}">
      <span class="order-id">${o.id}</span>
      <span class="order-badge order-badge--${o.priority}">${o.priority}</span>
      <span class="order-loc">(${o.x},${o.y})</span>
      ${o.agentId ? `<span style="font-size:9px;color:#8b92a8">${o.agentId}</span>` : ''}
      <span class="order-state state--${o.state}">${o.state.replace('_', ' ')}</span>
    </div>
  `).join('');
}

// ── Per-agent log store ───────────────────────────────────────────────────────
const agentLogs = {};  // { agentId: [{tick, type, msg}] }

function trackAgentEvents(sim) {
  // scan new events and bucket by agent id
  const newEvents = sim.events.slice(_lastAgentEventIdx || 0);
  _lastAgentEventIdx = sim.events.length;
  for (const ev of newEvents) {
    // extract agent id from messages like "O001 → A003 …" or "O001 delivered by A003"
    const m = ev.msg.match(/→\s*(A\d+)/) || ev.msg.match(/by\s+(A\d+)/);
    if (m) {
      const aid = m[1];
      if (!agentLogs[aid]) agentLogs[aid] = [];
      agentLogs[aid].push({ tick: ev.tick, type: ev.type, msg: ev.msg });
    }
  }
}
let _lastAgentEventIdx = 0;

// ── Agent Tooltip ──────────────────────────────────────────────────────────────
function showAgentTooltip(agentId, cellEl, sim) {
  // remove existing
  document.querySelectorAll('.agent-tooltip').forEach(t => t.remove());

  const agent = sim ? sim.agents.find(a => a.id === agentId) : null;
  const logs  = agentLogs[agentId] || [];
  const status = agent ? (agent.active.length === 0 ? 'available' : agent.active.length < 2 ? 'busy' : 'full') : 'unknown';
  const statusColor = { available: '#22c55e', busy: '#a78bfa', full: '#ef4444', unknown: '#8b92a8' }[status];

  const tip = document.createElement('div');
  tip.className = 'agent-tooltip';
  tip.innerHTML = `
    <div class="atp-header">
      <span class="atp-id">${agentId}</span>
      <span class="atp-status" style="color:${statusColor}">${status.toUpperCase()}</span>
      <button class="atp-close" onclick="this.closest('.agent-tooltip').remove()">✕</button>
    </div>
    <div class="atp-meta">
      <span>📍 (${agent ? agent.loc.join(',') : '?'})</span>
      <span>⭐ ${agent ? agent.rating : '?'}</span>
      <span>📦 ${agent ? agent.assignments : 0} assigned</span>
      <span>🔄 ${agent ? agent.active.length : 0} active</span>
    </div>
    <div class="atp-log-title">Event History (${logs.length})</div>
    <div class="atp-log">${
      logs.length === 0
        ? '<span class="atp-empty">No events yet</span>'
        : logs.slice(-20).reverse().map(e =>
            `<div class="atp-ev atp-ev--${e.type}">[T${String(e.tick).padStart(3,'0')}] ${e.msg}</div>`
          ).join('')
    }</div>`;

  // position near cell
  const rect = cellEl.getBoundingClientRect();
  const panelRect = document.querySelector('.panel--right').getBoundingClientRect();
  tip.style.top  = `${rect.top + window.scrollY - 4}px`;
  tip.style.left = `${panelRect.left - 280}px`;
  document.body.appendChild(tip);

  // close on outside click
  setTimeout(() => {
    document.addEventListener('click', function outside(e) {
      if (!tip.contains(e.target)) { tip.remove(); document.removeEventListener('click', outside); }
    });
  }, 100);
}

// ── Agent Grid ────────────────────────────────────────────────────────────────
function renderAgentGrid(sim) {
  const el = document.getElementById('agentGrid');
  if (!el || !sim) return;
  const avail = sim.agents.filter(a => a.active.length === 0).length;
  document.getElementById('agentAvailBadge').textContent = `${avail} available`;
  el.innerHTML = sim.agents.map(a => {
    const cls = a.active.length === 0 ? 'available' : a.active.length < 2 ? 'busy' : 'full';
    const hasLog = (agentLogs[a.id] || []).length > 0;
    return `
      <div class="agent-cell agent-cell--${cls}${hasLog?' agent-cell--has-log':''}" data-aid="${a.id}" title="Click for ${a.id} history">
        <div class="agent-cell__id">${a.id}</div>
        <div class="agent-cell__load">${a.assignments}</div>
        <div class="agent-cell__rating">★${a.rating}</div>
        ${hasLog ? '<div class="agent-cell__dot"></div>' : ''}
      </div>`;
  }).join('');

  // wire click handlers
  el.querySelectorAll('.agent-cell').forEach(cell => {
    cell.addEventListener('click', function(e) {
      e.stopPropagation();
      showAgentTooltip(this.dataset.aid, this, sim);
    });
  });
}

// ── Event Log ─────────────────────────────────────────────────────────────────
let _lastLogIdx = 0;
function appendLogs(sim) {
  const el = document.getElementById('eventLog');
  if (!el || !sim) return;
  const newEvents = sim.events.slice(_lastLogIdx);
  _lastLogIdx = sim.events.length;
  for (const ev of newEvents) {
    const div = document.createElement('div');
    div.className = `log-item log-item--${ev.type}`;
    div.textContent = `[T${String(ev.tick).padStart(3,'0')}] ${ev.msg}`;
    el.prepend(div);
  }
  // cap at 200 items
  while (el.children.length > 200) el.removeChild(el.lastChild);
}

// ── KPI Update ────────────────────────────────────────────────────────────────
function updateKPIs(sim) {
  if (!sim) return;
  const m = sim.metrics;
  const total = sim.allOrders.length;

  setText('kpiDeliveredVal', m.delivered);
  setText('kpiDeliveredSub', `of ${total} orders`);

  let compliance = m.delivered ? ((m.delivered - m.violations) / m.delivered * 100) : null;
  if (compliance !== null && m.violations > 0) compliance = Math.min(compliance, 99.9);
  setText('kpiSLAVal', compliance !== null ? `${compliance.toFixed(1)}%` : '—');
  setText('kpiSLASub', `${m.violations} violations`);

  const avgT = m.delivered ? (m.totalTime / m.delivered).toFixed(1) : '—';
  setText('kpiAvgTimeVal', avgT);

  const vals = sim.agents.map(a => a.assignments);
  const mean = vals.reduce((a, b) => a + b, 0) / vals.length;
  const std  = Math.sqrt(vals.reduce((s, v) => s + (v - mean) ** 2, 0) / vals.length);
  setText('kpiFairnessVal', std.toFixed(2));

  const lats = m.latencies;
  const avgLat = lats.length ? (lats.reduce((a, b) => a + b, 0) / lats.length).toFixed(3) : '—';
  setText('kpiLatencyVal', avgLat === '—' ? '—' : `${avgLat}`);

  // donut
  const ok = m.delivered - m.violations;
  drawDonut(document.getElementById('chartSLA'), ok, m.violations, document.getElementById('ringCentreText'));

  // throughput badge
  const recent = sim.throughput.slice(-60).reduce((s, t) => s + t.count, 0);
  setText('throughputBadge', `~${recent} orders/min`);

  // map tick info
  setText('mapTick', `Tick: ${sim.tick}`);
  setText('mapPending', `Pending: ${sim.allOrders.filter(o => o.state === 'PENDING').length}`);
  setText('mapInFlight', `In-Transit: ${sim.inFlight.length}`);
}

function setText(id, val) {
  const el = document.getElementById(id);
  if (el) el.textContent = val;
}

// ── Throughput Chart ──────────────────────────────────────────────────────────
let _tpHistory = [];
function updateThroughputChart(sim) {
  if (!sim || !sim.throughput.length) return;
  _tpHistory = sim.throughput.slice(-120).map(t => t.count);
  const canvas = document.getElementById('chartThroughput');
  drawBarChart(canvas, [], _tpHistory, '#6c63ff');
}

// ── Delivery Chart ────────────────────────────────────────────────────────────
function updateDeliveryChart(sim) {
  if (!sim) return;
  const canvas = document.getElementById('chartDelivery');
  const ctx = canvas.getContext('2d');
  const W = canvas.width, H = canvas.height;
  ctx.clearRect(0, 0, W, H);

  const priorities = ['high', 'normal', 'low'];
  const colors = ['#ef4444', '#f97316', '#22c55e'];
  const delivered = sim.allOrders.filter(o => o.state === 'DELIVERED');

  const byPri = {};
  for (const p of priorities) {
    const orders = delivered.filter(o => o.priority === p);
    byPri[p] = orders.length;
  }

  const max = Math.max(...Object.values(byPri), 1);
  const bw = (W - 40) / 3;
  ctx.fillStyle = '#0f1320';
  ctx.fillRect(0, 0, W, H);

  priorities.forEach((p, i) => {
    const bh = ((byPri[p] / max) * (H - 40));
    const bx = 20 + i * bw + bw * .15;
    const by = H - 30 - bh;
    const grad = ctx.createLinearGradient(0, by, 0, H - 30);
    grad.addColorStop(0, colors[i] + 'dd');
    grad.addColorStop(1, colors[i] + '22');
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.roundRect(bx, by, bw * .7, bh, 4);
    ctx.fill();
    ctx.fillStyle = colors[i];
    ctx.font = 'bold 12px Inter';
    ctx.textAlign = 'center';
    ctx.fillText(byPri[p], bx + bw * .35, by - 6);
    ctx.fillStyle = '#8b92a8';
    ctx.font = '10px Inter';
    ctx.fillText(p, bx + bw * .35, H - 12);
  });
}

// ── Main Controller ───────────────────────────────────────────────────────────
let sim = null;
let _animId = null;
let _speed = 1;
let _speedModes = [1, 5, 20];
let _speedIdx = 0;

const canvas = document.getElementById('gridCanvas');

function initSim() {
  _lastLogIdx = 0;
  _tpHistory  = [];
  sim = new Simulator(parseOrders(), parseAgents(), buildEdges(), CONSTRAINTS);
  renderOrderQueue(sim);
  renderAgentGrid(sim);
  drawGrid(canvas, sim);
  updateKPIs(sim);
  setStatus('Ready', '');
}

function setStatus(label, cls) {
  const el = document.getElementById('simStatus');
  const lbl = el.querySelector('.sim-status__label');
  el.className = 'sim-status ' + cls;
  lbl.textContent = label;
}

function fmtTime(ticks) {
  const h = String(Math.floor(ticks / 60)).padStart(2, '0');
  const m = String(ticks % 60).padStart(2, '0');
  return `T+${h}:${m}`;
}

function tick() {
  if (!sim) return;
  let steps = _speed;
  let done = false;
  for (let i = 0; i < steps; i++) {
    done = sim.step();
    if (done) break;
  }
  document.getElementById('simTimeDisplay').textContent = fmtTime(sim.elapsed);
  drawGrid(canvas, sim);
  renderOrderQueue(sim);
  renderAgentGrid(sim);
  updateKPIs(sim);
  updateThroughputChart(sim);
  updateDeliveryChart(sim);
  drawWorkload(document.getElementById('chartWorkload'), sim.agents);
  appendLogs(sim);
  trackAgentEvents(sim);

  if (done) {
    setStatus('Complete', 'done');
    document.getElementById('btnRun').disabled = true;
    return;
  }
  _animId = requestAnimationFrame(tick);
}

function startSim() {
  if (_animId) cancelAnimationFrame(_animId);
  setStatus('Running', 'running');
  document.getElementById('btnRun').disabled = true;
  _animId = requestAnimationFrame(tick);
}

// ── Controls ──────────────────────────────────────────────────────────────────
document.getElementById('btnRun').addEventListener('click', startSim);

document.getElementById('btnReset').addEventListener('click', () => {
  if (_animId) cancelAnimationFrame(_animId);
  _animId = null;
  document.getElementById('btnRun').disabled = false;
  document.getElementById('eventLog').innerHTML = '';
  Object.keys(agentLogs).forEach(k => delete agentLogs[k]);
  _lastAgentEventIdx = 0;
  document.querySelectorAll('.agent-tooltip').forEach(t => t.remove());
  initSim();
});

document.getElementById('btnSpeed').addEventListener('click', function () {
  _speedIdx = (_speedIdx + 1) % _speedModes.length;
  _speed = _speedModes[_speedIdx];
  this.textContent = `${_speed}×`;
});

document.getElementById('btnClearLog').addEventListener('click', () => {
  document.getElementById('eventLog').innerHTML = '';
});

// Theme toggle
document.getElementById('btnTheme').addEventListener('click', () => {
  const root = document.documentElement;
  const theme = root.getAttribute('data-theme') === 'light' ? 'dark' : 'light';
  root.setAttribute('data-theme', theme);
  localStorage.setItem('dispatch-theme', theme);
});
const savedTheme = localStorage.getItem('dispatch-theme');
if (savedTheme) document.documentElement.setAttribute('data-theme', savedTheme);

// Queue filters
document.querySelectorAll('.filter-btn').forEach(btn => {
  btn.addEventListener('click', function () {
    document.querySelectorAll('.filter-btn').forEach(b => b.classList.remove('active'));
    this.classList.add('active');
    renderOrderQueue(sim, this.dataset.filter);
  });
});

// Weight sliders
['Time','SLA','Load','Pri','Rating'].forEach(key => {
  const input = document.getElementById(`w${key}`);
  const label = document.getElementById(`w${key}Val`);
  if (input && label) {
    input.addEventListener('input', () => { label.textContent = `${input.value}%`; });
  }
});
document.getElementById('btnApplyWeights').addEventListener('click', () => {
  if (!sim) return;
  const get = id => parseInt(document.getElementById(id).value) / 100;
  sim.setWeights({ time: get('wTime'), sla: get('wSLA'), load: get('wLoad'), priority: get('wPri'), rating: get('wRating') });
  addLog('info', 'Scoring weights updated');
});
function addLog(type, msg) {
  if (!sim) return;
  sim._log(type, msg);
  appendLogs(sim);
}

// Export modal
document.getElementById('btnExport').addEventListener('click', () => {
  const modal = document.getElementById('exportModal');
  modal.classList.add('open');
  const data = sim ? sim.exportMetrics() : {};
  document.getElementById('exportJSON').textContent = JSON.stringify(data, null, 2);
});
['btnCloseModal','btnCloseModal2'].forEach(id => {
  document.getElementById(id).addEventListener('click', () => {
    document.getElementById('exportModal').classList.remove('open');
  });
});
document.getElementById('btnDownloadJSON').addEventListener('click', () => {
  const data = sim ? sim.exportMetrics() : {};
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const url  = URL.createObjectURL(blob);
  const a = document.createElement('a'); a.href = url; a.download = 'metrics.json'; a.click();
  URL.revokeObjectURL(url);
});

// ── Boot ──────────────────────────────────────────────────────────────────────
window.addEventListener('load', initSim);
