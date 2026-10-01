const state = {
  data: null,
  tick: 0,
  refreshMs: 15000,
  timers: {
    refresh: null,
    clock: null,
    pulse: null
  }
};

const fallbackData = {
  meta: {
    cycleId: "DEMO-CYCLE-LOCAL",
    systemStatus: "自组织运行中",
    subtitle: "Self-Operating Quant Fabric",
    refreshPolicy: { defaultSeconds: 15, runningSeconds: 10, idleSeconds: 30, hiddenSeconds: 60 }
  },
  fiveDimensions: [],
  taskFlow: [],
  workers: [],
  dryRun: { pnlCurve: [], lifecycle: [] },
  selfHealing: { stats: [], timeline: [], score: 4.8 },
  marketResources: { markets: [], resources: [], network: {}, utilization: {} }
};

async function loadData() {
  try {
    const response = await fetch("./mock/dashboard.json", { cache: "no-store" });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    state.data = await response.json();
  } catch (error) {
    console.warn("mock/dashboard.json unavailable; using fallback data", error);
    state.data = fallbackData;
  }
}

function $(selector) {
  return document.querySelector(selector);
}

function formatNumber(value, digits = 0) {
  return Number(value).toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits
  });
}

function scoreColor(key) {
  return {
    profit: "#f4c96a",
    efficiency: "#2edcff",
    stability: "#37f0a3",
    evidence: "#c9e2f0",
    evolution: "#b9a1ff"
  }[key] || "#2edcff";
}

function buildPolyline(values, width, height, padding = 16) {
  if (!values.length) return "";
  const min = Math.min(...values);
  const max = Math.max(...values);
  const range = max - min || 1;
  return values.map((value, index) => {
    const x = padding + (index / Math.max(1, values.length - 1)) * (width - padding * 2);
    const y = height - padding - ((value - min) / range) * (height - padding * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
}

function pathFromValues(values, width, height, padding = 16) {
  const points = buildPolyline(values, width, height, padding).split(" ").filter(Boolean);
  if (!points.length) return "";
  return `M ${points.join(" L ")}`;
}

function areaFromValues(values, width, height, padding = 16) {
  const points = buildPolyline(values, width, height, padding).split(" ").filter(Boolean);
  if (!points.length) return "";
  return `M ${points.join(" L ")} L ${width - padding},${height - padding} L ${padding},${height - padding} Z`;
}

function renderHeader() {
  const { meta } = state.data;
  $("#systemStatus").textContent = meta.statusTone === "warning" ? "关注" : "良好";
}

function renderScores(animated = false) {
  const scoreRow = $("#scoreRow");
  scoreRow.innerHTML = state.data.fiveDimensions.map((item) => {
    const jitter = animated ? Math.sin(state.tick / 6 + item.score) * 0.04 : 0;
    const score = Math.max(0, Math.min(5, item.score + jitter));
    const circumference = 2 * Math.PI * 38;
    const dash = (score / 5) * circumference;
    const color = scoreColor(item.key);
    const trendSymbol = item.trend > 0 ? "↗" : item.trend < 0 ? "↘" : "→";
    return `
      <article class="score-card">
        <div class="score-title">${item.cn}<small>${item.en}</small></div>
        <div class="score-gauge">
          <svg viewBox="0 0 96 96" aria-hidden="true">
            <circle cx="48" cy="48" r="38" fill="none" stroke="rgba(255,255,255,.08)" stroke-width="8"></circle>
            <circle cx="48" cy="48" r="38" fill="none" stroke="${color}" stroke-width="8" stroke-linecap="round"
              transform="rotate(-90 48 48)" stroke-dasharray="${dash.toFixed(1)} ${circumference.toFixed(1)}"></circle>
          </svg>
          <div class="score-number">${score.toFixed(1)}<span>${item.unit}</span></div>
        </div>
        <div class="score-trend">${trendSymbol} ${item.signal}</div>
      </article>
    `;
  }).join("");
  renderRadar();
}

function renderRadar() {
  const svg = $("#radarChart");
  const width = 260;
  const height = 188;
  const cx = 112;
  const cy = 94;
  const radius = 72;
  const dimensions = state.data.fiveDimensions;
  const angles = dimensions.map((_, index) => -Math.PI / 2 + index * (Math.PI * 2 / dimensions.length));

  const polygon = (scale) => angles.map((angle) => {
    const x = cx + Math.cos(angle) * radius * scale;
    const y = cy + Math.sin(angle) * radius * scale;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");

  const shape = dimensions.map((item, index) => {
    const scale = Math.max(0, Math.min(1, (item.score + Math.sin(state.tick / 5 + index) * 0.04) / 5));
    const angle = angles[index];
    const x = cx + Math.cos(angle) * radius * scale;
    const y = cy + Math.sin(angle) * radius * scale;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");

  svg.innerHTML = `
    ${[0.25, 0.5, 0.75, 1].map(scale => `<polygon class="radar-grid" points="${polygon(scale)}"></polygon>`).join("")}
    ${angles.map(angle => `<line class="radar-axis" x1="${cx}" y1="${cy}" x2="${cx + Math.cos(angle) * radius}" y2="${cy + Math.sin(angle) * radius}"></line>`).join("")}
    <polygon class="radar-shape" points="${shape}"></polygon>
    ${shape.split(" ").map(point => {
      const [x, y] = point.split(",");
      return `<circle class="radar-point" cx="${x}" cy="${y}" r="3.8"></circle>`;
    }).join("")}
    ${dimensions.map((item, index) => {
      const angle = angles[index];
      const x = cx + Math.cos(angle) * (radius + 28);
      const y = cy + Math.sin(angle) * (radius + 20);
      return `<text class="radar-label" x="${x.toFixed(1)}" y="${y.toFixed(1)}" text-anchor="middle">${item.cn}</text>`;
    }).join("")}
  `;
}

function renderTaskFlow() {
  const cards = $("#taskCards");
  cards.innerHTML = state.data.taskFlow.map(task => `
    <article class="task-flow-card ${task.status}">
      <div class="cn">${task.cn}</div>
      <div class="en">${task.en}</div>
      <div class="count">${formatNumber(task.count)}</div>
      <ul>${task.items.map(item => `<li>· ${item}</li>`).join("")}</ul>
    </article>
  `).join("");
  const total = state.data.taskFlow.reduce((sum, item) => sum + item.count, 0);
  $("#totalTasks").textContent = formatNumber(total);
}

function renderDryRun(animated = false) {
  const dryRun = state.data.dryRun;
  const pnl = dryRun.pnlPct + (animated ? Math.sin(state.tick / 3) * 0.08 : 0);
  $("#btcPnl").textContent = `${pnl >= 0 ? "+" : ""}${pnl.toFixed(2)}%`;
  $("#curvePnl").textContent = `${pnl + 5 >= 0 ? "+" : ""}${(pnl + 5).toFixed(2)}%`;
  $("#strategyName").textContent = dryRun.strategy;
  $("#timeframe").textContent = dryRun.timeframe;
  $("#tradeCount").textContent = `${dryRun.openTrades + (state.tick % 2)} / ${dryRun.closedTrades + (state.tick % 3)}`;
  $("#btcTrades").textContent = formatNumber(1248 + state.tick * 3);
  renderPnlChart(dryRun.pnlCurve.map((value, index) => value + Math.sin(state.tick / 5 + index / 2) * 0.18));
}

function renderPnlChart(values) {
  const svg = $("#pnlChart");
  const width = 420;
  const height = 230;
  const grid = [];
  for (let i = 1; i < 5; i += 1) {
    const y = 24 + i * 38;
    grid.push(`<line class="chart-grid" x1="24" x2="${width - 20}" y1="${y}" y2="${y}"></line>`);
  }
  for (let i = 1; i < 6; i += 1) {
    const x = 24 + i * 62;
    grid.push(`<line class="chart-grid" x1="${x}" x2="${x}" y1="18" y2="${height - 36}"></line>`);
  }
  const line = pathFromValues(values, width, height, 24);
  const area = areaFromValues(values, width, height, 24);
  const last = buildPolyline(values, width, height, 24).split(" ").pop().split(",");
  svg.innerHTML = `
    ${grid.join("")}
    <path class="pnl-area" d="${area}"></path>
    <path class="pnl-line" d="${line}"></path>
    <circle class="pnl-dot" cx="${last[0]}" cy="${last[1]}" r="4.5"></circle>
    <text x="24" y="30" fill="rgba(201,226,240,.7)" font-size="11">6%</text>
    <text x="24" y="114" fill="rgba(201,226,240,.7)" font-size="11">0%</text>
    <text x="24" y="198" fill="rgba(201,226,240,.7)" font-size="11">-6%</text>
  `;
}

function renderHealing() {
  const healing = state.data.selfHealing;
  $("#healingStats").innerHTML = healing.stats.map((item, index) => `
    <article class="healing-stat">
      <div class="healing-icon">${["◇", "◎", "▤", "⬡"][index] || "◇"}</div>
      <div>
        <span>${item.label}</span>
        <b>${item.value}</b>
        <span>${item.hint}</span>
      </div>
    </article>
  `).join("");

  $("#healingTimeline").innerHTML = healing.timeline.map(row => `
    <div class="timeline-row">
      <span>${row.time}</span>
      <i class="timeline-dot ${row.status}"></i>
      <strong>${row.label}</strong>
      <em>${row.status === "partial" ? "待补" : "已恢复"}</em>
    </div>
  `).join("");
}

function renderMarket() {
  const market = state.data.marketResources;
  $("#marketList").innerHTML = market.markets.map((item, index) => {
    const icon = index === 0 ? "₿" : index === 1 ? "◇" : "◈";
    const price = item.unit ? `${item.price.toFixed(2)}${item.unit}` : formatNumber(item.price, 2);
    const points = buildPolyline(item.spark.map((v, i) => v + Math.sin(state.tick / 4 + i) * 0.12), 72, 34, 4);
    return `
      <article class="market-card">
        <div class="coin-icon">${icon}</div>
        <div>
          <strong>${item.pair}</strong>
          <b>${price}</b>
          <small>+${item.change.toFixed(2)}%</small>
        </div>
        <svg class="market-spark" viewBox="0 0 72 34">
          <polyline class="market-line" points="${points}"></polyline>
        </svg>
      </article>
    `;
  }).join("");

  $("#resourceRings").innerHTML = market.resources.map((item) => {
    const circumference = 2 * Math.PI * 26;
    const dash = item.value / 100 * circumference;
    return `
      <div class="resource-ring">
        <svg viewBox="0 0 70 70">
          <circle cx="35" cy="35" r="26" fill="none" stroke="rgba(255,255,255,.08)" stroke-width="7"></circle>
          <circle cx="35" cy="35" r="26" fill="none" stroke="${item.label === "RAM" ? "#f4c96a" : "#2edcff"}" stroke-width="7" stroke-linecap="round" transform="rotate(-90 35 35)" stroke-dasharray="${dash} ${circumference}"></circle>
        </svg>
        <b>${item.value}%</b>
        <span>${item.label}<br>${item.sub}</span>
      </div>
    `;
  }).join("");

  $("#networkGrid").innerHTML = [
    ["网络带宽", `↑ ${market.network.up} Mbps<br>↓ ${market.network.down} Mbps`],
    ["延迟", `${market.network.latency} ms<br>优秀`],
    ["节点健康", `${market.network.nodesHealthy}<br>在线`],
    ["市场状态", `${market.regime}`]
  ].map(([label, value]) => `<div class="network-cell">${label}<b>${value}</b></div>`).join("");

  $("#utilRow").innerHTML = [
    ["Worker 总数", market.utilization.workers],
    ["运行中", market.utilization.running],
    ["空闲中", market.utilization.idle],
    ["离线", market.utilization.offline]
  ].map(([label, value]) => `<div class="util-card"><span>${label}</span><b>${value}</b></div>`).join("");
}

function renderWorkers() {
  const workers = state.data.workers;
  const centerWave = `
    <svg class="wave-signal" viewBox="0 0 96 58" aria-hidden="true">
      <polyline class="market-line" points="0,30 8,18 14,40 20,14 28,38 36,20 44,42 52,12 60,40 68,18 76,34 84,10 92,36"></polyline>
    </svg>
  `;
  $("#workerStrip").innerHTML = `
    ${workers.map((worker, index) => `
      ${index === 1 ? centerWave : ""}
      <article class="worker-card">
        <div class="worker-icon">▣</div>
        <div class="worker-main">
          <strong>${worker.id}</strong>
          <small><span class="online-dot"></span>${worker.health}</small>
        </div>
        <div class="worker-metric">状态<b>${worker.status}</b></div>
        <div class="worker-metric">空闲 / 总数<b>${worker.idleTotal}</b></div>
        <div class="worker-metric">Heartbeat<b>${worker.heartbeat}</b></div>
        <div class="worker-metric">版本<b>${worker.version}</b></div>
      </article>
    `).join("")}
  `;
}

function renderAll(animated = false) {
  renderHeader();
  renderScores(animated);
  renderTaskFlow();
  renderDryRun(animated);
  renderHealing();
  renderMarket();
  renderWorkers();
}

function updateClock() {
  const now = new Date();
  $("#clock").textContent = now.toLocaleString("zh-CN", {
    hour12: false,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit"
  });
}

function emitToast() {
  const messages = [
    ["任务自生长", "local-02 idle_ratio 上升，生成 growth_task 候选。"],
    ["自愈成功", "worker_self_update 已按 target_version / package_hash 去重。"],
    ["证据入账", "dry-run collect_evidence 写入 result / evidence ledger。"],
    ["外部限制归因", "Binance API 451 记录为 external_limit，切换 Vision 数据源。"]
  ];
  const [title, copy] = messages[state.tick % messages.length];
  const node = document.createElement("div");
  node.className = "toast";
  node.innerHTML = `<strong>${title}</strong><span>${copy}</span>`;
  $("#toastStack").appendChild(node);
  setTimeout(() => node.remove(), 5900);
}

function scheduleRefresh() {
  const policy = state.data.meta.refreshPolicy;
  if (document.hidden) {
    state.refreshMs = policy.hiddenSeconds * 1000;
  } else if (state.data.dryRun.status === "RUNNING") {
    state.refreshMs = policy.runningSeconds * 1000;
  } else {
    state.refreshMs = policy.defaultSeconds * 1000;
  }
  clearInterval(state.timers.refresh);
  state.timers.refresh = setInterval(() => {
    state.tick += 1;
    renderAll(true);
    if (state.tick % 2 === 0) emitToast();
  }, state.refreshMs);
}

function initOceanCanvas() {
  const canvas = $("#oceanCanvas");
  const ctx = canvas.getContext("2d");
  let width = 0;
  let height = 0;
  const particles = Array.from({ length: 86 }, (_, i) => ({
    x: Math.random(),
    y: Math.random(),
    speed: 0.08 + Math.random() * 0.18,
    size: 0.8 + Math.random() * 1.9,
    hue: i % 6 === 0 ? 42 : 190 + Math.random() * 24,
    alpha: 0.14 + Math.random() * 0.34
  }));
  const waveLines = Array.from({ length: 18 }, (_, i) => ({
    y: Math.random(),
    phase: Math.random() * Math.PI * 2,
    speed: 0.18 + Math.random() * 0.38,
    hue: i % 5 === 0 ? 42 : 198
  }));

  function resize() {
    const ratio = window.devicePixelRatio || 1;
    width = window.innerWidth;
    height = window.innerHeight;
    canvas.width = width * ratio;
    canvas.height = height * ratio;
    canvas.style.width = `${width}px`;
    canvas.style.height = `${height}px`;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
  }

  function frame(time) {
    ctx.clearRect(0, 0, width, height);

    waveLines.forEach((line, index) => {
      const y = line.y * height;
      const offset = (time * 0.018 * line.speed + index * 120) % (width + 220) - 160;
      ctx.beginPath();
      for (let x = -80; x <= width + 100; x += 22) {
        const px = x + offset;
        const py = y + Math.sin(x * 0.012 + line.phase + time * 0.0012) * 16;
        if (x === -80) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.strokeStyle = `hsla(${line.hue}, 90%, 62%, ${index % 5 === 0 ? 0.25 : 0.13})`;
      ctx.lineWidth = index % 5 === 0 ? 1.4 : 0.7;
      ctx.shadowBlur = 10;
      ctx.shadowColor = `hsla(${line.hue}, 90%, 62%, 0.5)`;
      ctx.stroke();
      ctx.shadowBlur = 0;
    });

    particles.forEach((particle) => {
      particle.x += particle.speed * 0.00075;
      particle.y += Math.sin(time * 0.0004 + particle.x * 8) * 0.00008;
      if (particle.x > 1.08) particle.x = -0.08;
      const x = particle.x * width;
      const y = particle.y * height;
      ctx.beginPath();
      ctx.arc(x, y, particle.size, 0, Math.PI * 2);
      ctx.fillStyle = `hsla(${particle.hue}, 95%, 66%, ${particle.alpha})`;
      ctx.shadowBlur = 10;
      ctx.shadowColor = `hsla(${particle.hue}, 95%, 66%, 0.55)`;
      ctx.fill();
      ctx.shadowBlur = 0;
    });

    requestAnimationFrame(frame);
  }

  resize();
  window.addEventListener("resize", resize);
  requestAnimationFrame(frame);
}

async function boot() {
  await loadData();
  renderAll(false);
  updateClock();
  initOceanCanvas();
  emitToast();
  state.timers.clock = setInterval(updateClock, 1000);
  state.timers.pulse = setInterval(() => {
    state.tick += 1;
    renderAll(true);
  }, 2200);
  scheduleRefresh();
  document.addEventListener("visibilitychange", scheduleRefresh);
}

boot();
