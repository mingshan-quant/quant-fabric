const state = {
  snapshot: null,
  lastRevision: null,
  refreshTimer: null,
  tick: 0,
  scoreDisplay: {},
  scoreAnimations: {}
};

const DIMENSIONS = [
  { key: "profit", cn: "赚钱", hint: "持续造血" },
  { key: "efficiency", cn: "效率", hint: "更快更省" },
  { key: "stability", cn: "稳定", hint: "严丝合缝" },
  { key: "evidence", cn: "证据", hint: "真实可追" },
  { key: "evolution", cn: "进化", hint: "自我生长" }
];

const $ = selector => document.querySelector(selector);

function valueOrNA(value, fallback = "N/A") {
  return value === undefined || value === null || value === "" ? fallback : value;
}

function numberText(value, digits = 0) {
  if (value === undefined || value === null || value === "" || Number.isNaN(Number(value))) return "N/A";
  return Number(value).toLocaleString("en-US", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function numericOrNull(value) {
  if (value === undefined || value === null || value === "" || Number.isNaN(Number(value))) return null;
  return Number(value);
}

function compactNumber(value, digits = 0) {
  const text = numberText(value, digits);
  return text === "N/A" ? text : text;
}

function priceText(value) {
  if (value === undefined || value === null || Number.isNaN(Number(value))) return "N/A";
  return Number(value).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function parseTime(value) {
  if (!value) return null;
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? null : parsed;
}

function shortTime(value) {
  const parsed = parseTime(value);
  return parsed ? parsed.toLocaleTimeString("zh-CN", { hour12: false }) : "N/A";
}

function sourceTime(value) {
  const parsed = parseTime(value);
  if (!parsed) return "N/A";
  return parsed.toLocaleString("zh-CN", { hour12: false, month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

function ageLabel(value) {
  const parsed = parseTime(value);
  if (!parsed) return "N/A";
  const seconds = Math.max(0, Math.round((Date.now() - parsed.getTime()) / 1000));
  if (seconds < 90) return `${seconds}s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 90) return `${minutes}m`;
  return `${Math.round(minutes / 60)}h`;
}

function secondsLabel(value) {
  if (value === undefined || value === null || Number.isNaN(Number(value))) return "N/A";
  const seconds = Math.max(0, Number(value));
  if (seconds < 90) return `${Math.round(seconds)}s`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 90) return `${minutes}m`;
  return `${Math.round(minutes / 60)}h`;
}

function cnStatus(value) {
  const text = String(value || "").toLowerCase();
  if (!text || text === "n/a") return "N/A";
  if (text.includes("not_ready")) return "未就绪";
  if (text.includes("ready")) return "就绪";
  if (text.includes("running")) return "运行中";
  if (text.includes("stopped")) return "已停止";
  if (text.includes("medium") || text.includes("light") || text.includes("idle")) return "空闲";
  if (text.includes("cooldown")) return "冷却";
  if (text.includes("degraded")) return "降级";
  if (text.includes("need_worker_upgrade")) return "需升级";
  if (text.includes("stale_claim")) return "陈旧领取";
  if (text.includes("failed") || text.includes("error")) return "异常";
  if (text.includes("partial")) return "部分完成";
  if (text.includes("success") || text.includes("ok") || text.includes("active")) return "正常";
  return value;
}

function scoreColor(key) {
  return {
    profit: "#f4c96a",
    efficiency: "#2edcff",
    stability: "#37f0a3",
    evidence: "#c9e2f0",
    evolution: "#b996ff"
  }[key] || "#2edcff";
}

function statusClass(value) {
  const text = String(value || "").toLowerCase();
  if (text.includes("fail") || text.includes("error") || text.includes("blocked")) return "error";
  if (text.includes("partial") || text.includes("stale") || text.includes("warning") || text.includes("degraded")) return "warning";
  if (text.includes("running") || text.includes("busy") || text.includes("claimed")) return "busy";
  if (text.includes("idle") || text.includes("medium") || text.includes("light") || text.includes("active") || text.includes("success")) return "online";
  return "idle";
}

function buildPolyline(values, width, height, padding = 12) {
  const nums = values.filter(v => v !== null && v !== undefined && !Number.isNaN(Number(v))).map(Number);
  if (!nums.length) return "";
  const min = Math.min(...nums);
  const max = Math.max(...nums);
  const range = max - min || 1;
  return nums.map((value, index) => {
    const x = padding + index / Math.max(1, nums.length - 1) * (width - padding * 2);
    const y = height - padding - (value - min) / range * (height - padding * 2);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(" ");
}

function pathFromValues(values, width, height, padding = 12) {
  const points = buildPolyline(values, width, height, padding).split(" ").filter(Boolean);
  return points.length ? `M ${points.join(" L ")}` : "";
}

function areaFromValues(values, width, height, padding = 12) {
  const points = buildPolyline(values, width, height, padding).split(" ").filter(Boolean);
  return points.length ? `M ${points.join(" L ")} L ${width - padding},${height - padding} L ${padding},${height - padding} Z` : "";
}

async function loadSnapshot() {
  const response = await fetch(`/api/dashboard/snapshot?_=${Date.now()}`, { cache: "no-store" });
  if (!response.ok) throw new Error(`snapshot HTTP ${response.status}`);
  state.snapshot = await response.json();
  return state.snapshot;
}

async function refresh() {
  $("#refreshStatus").textContent = "刷新中";
  try {
    await loadSnapshot();
    const revision = state.snapshot?.data_revision || state.snapshot?.generated_at || "";
    if (revision && revision === state.lastRevision) {
      renderHeader(state.snapshot);
      $("#refreshStatus").textContent = "未变化";
    } else {
      renderAll();
      state.lastRevision = revision;
    }
  } catch (error) {
    $("#refreshStatus").textContent = "异常";
    console.warn(error);
  } finally {
    scheduleRefresh();
  }
}

function scheduleRefresh() {
  clearTimeout(state.refreshTimer);
  const data = state.snapshot || {};
  const policy = data.refresh_policy || {};
  const running = String(data.system_status || "").toLowerCase().includes("running");
  let seconds = running ? (policy.running_seconds || 10) : (policy.idle_seconds || 30);
  if (document.hidden) seconds = policy.hidden_seconds || 60;
  $("#refreshStatus").textContent = `${seconds}s`;
  state.refreshTimer = setTimeout(refresh, seconds * 1000);
}

function renderAll() {
  const data = state.snapshot || {};
  renderHeader(data);
  renderScores(data);
  renderWorkers(data);
  renderTasks(data);
  renderDryRun(data);
  renderMarket(data);
  renderHealing(data);
  renderTopology(data);
  renderReadiness(data);
  renderDetails(data);
}

function renderHeader(data) {
  const status = valueOrNA(data.system_status, "等待中");
  $("#systemStatus").textContent = status === "running" ? "运行中" : status;
  $("#cycleId").textContent = valueOrNA(data.cycle_id);
  const staleSources = Array.isArray(data.data_health) ? data.data_health.filter(item => item.stale) : [];
  const sourceAge = data.data_source_timestamp || data.generated_at;
  $("#sourceTs").textContent = `${sourceTime(sourceAge)}${staleSources.length ? " / stale" : ""}`;
  $("#sourceTs").parentElement.title = `data_source=${valueOrNA(data.source_files?.dashboard_public_snapshot || data.report_paths?.dashboard_public_snapshot)} age=${ageLabel(sourceAge)}`;
  $("#scoreUpdated").textContent = `更新 ${shortTime(data.generated_at)}`;
  $("#hubHealth").textContent = `API ${valueOrNA(data.cloud_hub_status?.cloud_hub_api)} / Hermes ${valueOrNA(data.cloud_hub_status?.hermes_gateway)}`;
  const pill = $("#statusPill");
  pill.classList.toggle("degraded", status !== "running" || staleSources.length > 0);
}

function normalizedScores(data) {
  const scoreRows = Array.isArray(data.five_dimension_scores) ? data.five_dimension_scores : [];
  const scoreMap = data.five_dimension_scores && !Array.isArray(data.five_dimension_scores) && typeof data.five_dimension_scores === "object"
    ? data.five_dimension_scores
    : {};
  const legacyMap = data.five_dim && typeof data.five_dim === "object" ? data.five_dim : {};
  const previousMap = data.previous_scores && typeof data.previous_scores === "object" ? data.previous_scores : {};
  const deltaMap = (data.score_delta && typeof data.score_delta === "object" ? data.score_delta : {})
    || (data.five_dimension_score_delta && typeof data.five_dimension_score_delta === "object" ? data.five_dimension_score_delta : {});
  const fiveDeltaMap = data.five_dimension_score_delta && typeof data.five_dimension_score_delta === "object" ? data.five_dimension_score_delta : {};
  return DIMENSIONS.map(item => {
    const found = scoreRows.find(score => score.key === item.key) || {};
    const score = found.score ?? scoreMap[item.key] ?? legacyMap[item.key] ?? null;
    const previous = found.previous ?? previousMap[item.key] ?? null;
    let delta = found.delta ?? deltaMap[item.key] ?? fiveDeltaMap[item.key] ?? null;
    const scoreNum = numericOrNull(score);
    const previousNum = numericOrNull(previous);
    if (delta === null && scoreNum !== null && previousNum !== null) {
      delta = Number((scoreNum - previousNum).toFixed(2));
    }
    if (delta === null && scoreNum !== null) delta = 0;
    return {
      ...item,
      score,
      previous,
      delta,
      source: found.source || "dashboard_public_snapshot.json"
    };
  });
}

function scoreTrend(delta) {
  const num = Number(delta);
  const trendClass = Number.isFinite(num) && num > 0 ? "up" : Number.isFinite(num) && num < 0 ? "down" : "flat";
  return {
    trendClass,
    arrow: trendClass === "up" ? "↗" : trendClass === "down" ? "↘" : "→"
  };
}

function setScoreVisual(card, value, delta, item) {
  const score = numericOrNull(value);
  const displayScore = score === null ? 0 : Math.max(0, Math.min(5, score));
  const circumference = 2 * Math.PI * 29;
  const dash = displayScore / 5 * circumference;
  const progress = card.querySelector(".score-progress");
  const number = card.querySelector(".score-num");
  const trend = card.querySelector(".score-trend");
  if (progress) progress.setAttribute("stroke-dasharray", `${dash.toFixed(1)} ${circumference.toFixed(1)}`);
  if (number) number.textContent = score === null ? "N/A" : displayScore.toFixed(1);
  const deltaNum = Number(delta);
  const trendState = scoreTrend(deltaNum);
  if (trend) {
    trend.classList.remove("up", "down", "flat");
    trend.classList.add(trendState.trendClass);
    trend.innerHTML = `${trendState.arrow}<br>${Number.isFinite(deltaNum) ? deltaNum.toFixed(1) : "N/A"}`;
  }
  card.title = `${item.cn} 当前 ${score === null ? "N/A" : displayScore.toFixed(1)} / 上轮 ${numericOrNull(item.previous) === null ? "N/A" : Number(item.previous).toFixed(1)} / 变化 ${Number.isFinite(deltaNum) ? deltaNum.toFixed(1) : "N/A"} / 来源 ${item.source || "snapshot"}`;
}

function animateScoreCard(card, item) {
  const target = numericOrNull(item.score);
  const targetDelta = Number(item.delta);
  const key = item.key;
  const current = state.scoreDisplay[key] || {};
  const previousScore = numericOrNull(current.score);
  const previousDelta = numericOrNull(current.delta);
  const startScore = previousScore !== null ? previousScore : (numericOrNull(item.previous) !== null ? Number(item.previous) : target);
  const startDelta = previousDelta !== null ? previousDelta : (Number.isFinite(targetDelta) ? targetDelta : 0);
  const endScore = target;
  const endDelta = Number.isFinite(targetDelta) ? targetDelta : null;

  if (state.scoreAnimations[key]) cancelAnimationFrame(state.scoreAnimations[key]);
  if (endScore === null) {
    setScoreVisual(card, null, endDelta, item);
    state.scoreDisplay[key] = { score: null, delta: endDelta };
    return;
  }
  const duration = 720;
  const startedAt = performance.now();
  const tick = nowMs => {
    const t = Math.min(1, (nowMs - startedAt) / duration);
    const eased = 1 - Math.pow(1 - t, 3);
    const scoreValue = startScore === null ? endScore : startScore + (endScore - startScore) * eased;
    const deltaValue = endDelta === null ? null : startDelta + (endDelta - startDelta) * eased;
    setScoreVisual(card, scoreValue, deltaValue, item);
    if (t < 1) {
      state.scoreAnimations[key] = requestAnimationFrame(tick);
    } else {
      state.scoreDisplay[key] = { score: endScore, delta: endDelta };
      state.scoreAnimations[key] = null;
      setScoreVisual(card, endScore, endDelta, item);
    }
  };
  state.scoreAnimations[key] = requestAnimationFrame(tick);
}

function renderScores(data) {
  const scores = normalizedScores(data);
  const row = $("#scoreRow");
  row.innerHTML = scores.map(item => {
    const circumference = 2 * Math.PI * 29;
    const delta = Number(item.delta);
    const trendState = scoreTrend(delta);
    return `
      <article class="score-card" data-score-key="${item.key}">
        <div class="score-gauge">
          <svg viewBox="0 0 78 78" aria-hidden="true">
            <circle cx="39" cy="39" r="29" fill="none" stroke="rgba(255,255,255,.08)" stroke-width="7"></circle>
            <circle class="score-progress" cx="39" cy="39" r="29" fill="none" stroke="${scoreColor(item.key)}" stroke-width="7" stroke-linecap="round"
              transform="rotate(-90 39 39)" stroke-dasharray="0 ${circumference.toFixed(1)}"></circle>
          </svg>
          <div class="score-num">N/A</div>
        </div>
        <div class="score-name">
          <strong>${item.cn}</strong>
          <small>${item.hint}</small>
        </div>
        <div class="score-trend ${trendState.trendClass}">${trendState.arrow}<br>${Number.isFinite(delta) ? delta.toFixed(1) : "N/A"}</div>
      </article>
    `;
  }).join("");
  scores.forEach(item => {
    const card = row.querySelector(`[data-score-key="${item.key}"]`);
    if (card) animateScoreCard(card, item);
  });
}

function renderWorkers(data) {
  const workers = [data.local_01_status || {}, data.local_02_status || {}];
  $("#workerList").innerHTML = workers.map(worker => {
    const currentTask = valueOrNA(worker.current_task, "空闲");
    const mode = cnStatus(valueOrNA(worker.health_label || worker.mode || worker.status, "等待"));
    const heartbeat = worker.heartbeat_age_seconds !== undefined && worker.heartbeat_age_seconds !== null ? secondsLabel(worker.heartbeat_age_seconds) : ageLabel(worker.last_heartbeat);
    const stale = Boolean(worker.stale) || (worker.heartbeat_age_seconds !== undefined && worker.heartbeat_age_seconds !== null && Number(worker.heartbeat_age_seconds) > 300);
    const evidence = worker.last_evidence?.filename || worker.last_evidence?.task_id || "暂无";
    const hostname = worker.hostname || "hostname N/A";
    return `
      <article class="worker-card ${stale ? "stale" : ""}">
        <div class="worker-icon">
          <svg viewBox="0 0 64 64" aria-hidden="true">
            <rect x="12" y="14" width="40" height="28" rx="4" fill="none" stroke="currentColor" stroke-width="3"/>
            <path d="M24 50h16M32 42v8" stroke="currentColor" stroke-width="3" stroke-linecap="round"/>
          </svg>
        </div>
        <div class="worker-main">
          <strong>${valueOrNA(worker.node_id)}</strong>
          <span title="${hostname}">${valueOrNA(worker.role_cn, "工蜂节点")} · ${hostname}</span>
          <span title="${currentTask}">任务：${currentTask}</span>
          <span title="${valueOrNA(worker.package_hash)}">版本：${valueOrNA(worker.worker_version)} · ${valueOrNA(worker.package_hash_short)}</span>
          <span title="${evidence}">证据：${evidence}</span>
        </div>
        <div class="worker-status">${mode}<b>${heartbeat}</b></div>
      </article>
    `;
  }).join("");
}

function renderTasks(data) {
  const summary = data.task_summary || {};
  const current = summary.current || {};
  const history = summary.history || {};
  const tiles = [
    ["pending", "待处理", current.pending ?? summary.pending ?? 0],
    ["running", "运行中", current.running ?? summary.running ?? 0],
    ["unclosed", "未闭合", current.unclosed ?? 0],
    ["completed", "已完成", history.completed ?? summary.completed ?? 0],
    ["history-problem", "历史失败", (history.failed ?? summary.failed ?? 0) + (history.partial ?? summary.partial ?? 0)]
  ];
  $("#taskCards").innerHTML = tiles.map(([key, label, value]) => `
    <article class="task-tile ${key}">
      <span>${label}</span>
      <b>${numberText(value)}</b>
    </article>
  `).join("");

  const running = current.running ?? summary.running ?? 0;
  const pending = current.pending ?? summary.pending ?? 0;
  const unclosed = current.unclosed ?? 0;
  const note = unclosed > 0
    ? `当前未闭合 ${numberText(unclosed)} 条，历史 task_id 已移入第二屏审计`
    : running > 0
      ? `正在执行 ${numberText(running)} 条，待处理 ${numberText(pending)} 条`
      : `当前队列清爽，待处理 ${numberText(pending)} 条`;
  $("#recentTaskList").innerHTML = `<div class="task-flow-note"><strong>${note}</strong><span>task → claim → result → evidence → ledger</span></div>`;
}

function renderDryRun(data) {
  const dry = data.dry_run_status || {};
  const status = valueOrNA(dry.status, "N/A");
  $("#dryStatus").textContent = `${cnStatus(status)} · dry-run`;
  $("#dryPair").textContent = valueOrNA(dry.pair, "多线");
  $("#dryStrategy").textContent = `${valueOrNA(dry.strategy, "暂无策略")} · ${dry.no_live_started ? "非实盘" : "需核验"}`;
  $("#dryTimeframe").textContent = valueOrNA(dry.timeframe, "多周期");
  $("#dryTrades").textContent = `${numberText(dry.open_trades)} / ${numberText(dry.closed_trades)}`;
  $("#pnlAbs").textContent = numberText(dry.pnl_abs, 2);
  const event = dry.last_lifecycle_event || {};
  $("#dryLastEvent").textContent = event.action || event.status ? `${valueOrNA(event.action)} / ${cnStatus(valueOrNA(event.status))}` : `${valueOrNA(dry.source, "N/A")} ${sourceTime(dry.source_generated_at)}`;
  renderPnlChart(Array.isArray(dry.pnl_curve) ? dry.pnl_curve : []);
}

function renderPnlChart(values) {
  const svg = $("#pnlChart");
  const width = 420;
  const height = 112;
  const grid = [];
  for (let i = 1; i <= 3; i += 1) {
    const y = 16 + i * 22;
    grid.push(`<line class="chart-grid" x1="12" x2="${width - 12}" y1="${y}" y2="${y}"></line>`);
  }
  const usable = values.filter(v => v !== null && v !== undefined && !Number.isNaN(Number(v)));
  if (!usable.length) {
    svg.innerHTML = `${grid.join("")}<text x="210" y="62" text-anchor="middle" fill="rgba(201,226,240,.66)" font-size="13">暂无 PnL 曲线</text>`;
    return;
  }
  const line = pathFromValues(usable, width, height, 14);
  const area = areaFromValues(usable, width, height, 14);
  const last = buildPolyline(usable, width, height, 14).split(" ").pop().split(",");
  svg.innerHTML = `
    ${grid.join("")}
    <path class="pnl-area" d="${area}"></path>
    <path class="pnl-line" d="${line}"></path>
    <circle class="pnl-dot" cx="${last[0]}" cy="${last[1]}" r="4"></circle>
  `;
}

function renderMarket(data) {
  const market = data.market_snapshot || {};
  $("#marketSource").textContent = market.status === "ok" ? "官方 ticker" : "行情 N/A";
  const rows = [
    ["BTC/USDT", market["BTC/USDT"], "₿"],
    ["ETH/USDT", market["ETH/USDT"], "◇"]
  ];
  $("#marketList").innerHTML = rows.map(row => `
    <article class="market-item">
      <div class="coin-icon">${row[2]}</div>
      <div class="market-main">
        <strong>${row[0]}</strong>
        <small>${market.endpoint ? market.source || "官方 ticker" : "暂无真实行情"}</small>
      </div>
      <div class="market-price">${row[0] === "Market" ? valueOrNA(row[1]) : priceText(row[1])}</div>
    </article>
  `).join("");
}

function renderHealing(data) {
  const summary = data.failure_patterns_summary || {};
  const buckets = summary.bucket_counts || {};
  const items = [
    ["open", "未闭合"],
    ["resolved", "已吸收"],
    ["archived", "历史样本"],
    ["total", "总样本"]
  ];
  $("#healingStats").innerHTML = items.map(([key, label]) => `
    <div class="heal-stat ${key}"><span>${label}</span><b>${numberText(buckets[key] ?? summary[`${key}_patterns_count`] ?? 0)}</b></div>
  `).join("");
  const recent = Array.isArray(summary.recent) ? summary.recent.slice(0, 4) : [];
  $("#healingTimeline").innerHTML = recent.length ? recent.map(row => {
    const immune = row.status === "已吸收";
    const open = row.status === "未闭合";
    return `
      <div class="heal-line ${immune ? "immune" : ""} ${open ? "open" : ""}">
        <span>${shortTime(row.timestamp)}</span>
        <i></i>
        <strong title="${valueOrNA(row.root_cause)}">${translatePattern(row.pattern_name, row.status)}</strong>
        <b>${valueOrNA(row.status)}</b>
      </div>
    `;
  }).join("") : `<div class="empty">暂无异常记录</div>`;
  $("#failureTotal").textContent = `未闭合 ${numberText(buckets.open || 0)}`;
}

function renderReadiness(data) {
  const live = data.live_small_readiness || {};
  const readiness = valueOrNA(live.status || live.readiness, "N/A");
  $("#readinessStatus").textContent = cnStatus(readiness);
  $("#liveScope").textContent = `授权域：${valueOrNA(live.scope || data.authorization_scope_status?.scope_id)}`;
  $("#liveNextStep").textContent = `${live.stale ? "readiness 可能陈旧 · " : ""}${summarizeNextStep(live.next_step)}`;
  const root = data.current_root || {};
  $("#currentRootTitle").textContent = valueOrNA(root.title, "等待中");
  $("#currentRootOwner").textContent = `归口：${valueOrNA(root.owner, "N/A")}`;
  $("#currentRootCard").title = `${valueOrNA(root.detail)}\nsource=${valueOrNA(root.source)}`;
  const blockers = Array.isArray(live.blockers) ? live.blockers.slice(0, 0) : [];
  const matrix = data.strategy_pool_summary || {};
  const dry = data.dry_run_status || {};
  const proofText = `矩阵 ${numberText((matrix.matrix || []).length)} 条 · dry PnL ${signedText(dry.pnl_abs, 2)} · 最强 ${valueOrNA(matrix.best_line, "N/A")}`;
  const proofLine = `
    <div class="money-proof">
      <b>赚钱证据</b>
      <span title="${proofText}">${proofText}</span>
    </div>
  `;
  const blockerLines = blockers.length ? blockers.map(item => `
    <div class="blocker-line ${String(blockerField(item, "severity") || "").toLowerCase()}">
      <b title="${valueOrNA(blockerField(item, "id"))}">${translateBlockerId(blockerField(item, "id"))}</b>
      <span title="${valueOrNA(blockerField(item, "detail"))}">${valueOrNA(blockerField(item, "detail"), "暂无详情")}</span>
    </div>
  `).join("") : "";
  $("#blockerList").innerHTML = proofLine + blockerLines;

  const health = Array.isArray(data.data_health) ? data.data_health.slice(0, 4) : [];
  $("#sourceHealth").innerHTML = health.map(item => `
    <span class="${item.stale ? "stale" : "fresh"}" title="${valueOrNA(item.timestamp)}">${sourceLabel(item.name)} · ${item.age_seconds === null || item.age_seconds === undefined ? "N/A" : secondsLabel(item.age_seconds)}</span>
  `).join("");
}

function blockerField(item, key) {
  if (item && typeof item === "object") return item[key];
  if (key === "id" || key === "detail") return item;
  return "";
}

function translateBlockerId(id) {
  const text = String(id || "");
  const map = {
    PNL_DEEP_NEGATIVE: "收益为负",
    LIVE_CONFIG_ZERO_TRADES: "实盘配置无交易",
    INSUFFICIENT_RUNTIME: "运行时长不足",
    RUNTIME_INSUFFICIENT: "运行时长不足",
    SAMPLE_SIZE_INSUFFICIENT: "样本不足",
    FUTURES_MATRIX_INCOMPLETE: "期货矩阵未完",
    WORKER_V1123_HEARTBEAT_PENDING: "工蜂版本心跳待确认",
    ENGINEERING_ORGANS_MISSING: "工程器官缺口"
  };
  return map[text] || text || "阻塞门";
}

function summarizeNextStep(text) {
  const raw = String(text || "");
  if (!raw) return "等待证据阀门继续累积";
  if (raw.includes("Deploy Codex V1.1.22")) return "继续累积 dry-run PnL 与 futures 证据";
  return raw;
}

function sourceLabel(name) {
  const text = String(name || "");
  if (text === "dashboard_public_snapshot") return "驾驶舱快照";
  if (text === "live_snapshot") return "运行快照";
  if (text === "local-01_heartbeat") return "L01 心跳";
  if (text === "local-02_heartbeat") return "L02 心跳";
  return text.replace(/_/g, " ");
}

function translatePattern(name, status = "") {
  const text = String(name || "");
  const open = status === "未闭合";
  if (text.includes("self_update")) return open ? "自更新链路未闭合" : "自更新链路已吸收";
  if (text.includes("dry_run")) return "dry-run 状态异常";
  if (text.includes("freqtrade_min_backtest")) return "最小回测失败";
  if (text.includes("freqtrade_install")) return "安装链路异常";
  if (text.includes("state_reset")) return "状态重置异常";
  if (text.includes("outbox")) return "上传重试异常";
  return text || "异常模式";
}

function renderTopology(data) {
  const local01 = data.local_01_status || {};
  const local02 = data.local_02_status || {};
  const dry = data.dry_run_status || {};
  setNode("#nodeLocal01", statusClass(local01.current_task ? "busy" : local01.mode || local01.status));
  setNode("#nodeLocal02", statusClass(local02.current_task ? "busy" : local02.mode || local02.status));
  setNode("#nodeDryRun", statusClass(dry.status));
  setNode("#nodeTaskPool", (data.task_summary?.pending || data.task_summary?.running) ? "busy" : "online");
  setNode("#nodeEvidence", (data.evidence_summary?.total || 0) > 0 ? "online" : "idle");
  setNode("#nodeDashboard", "online");
  setNode("#nodeImmunity", (data.failure_patterns_summary?.counts?.self_update || 0) > 0 ? "warning" : "online");
}

function setNode(selector, cls) {
  const node = $(selector);
  if (!node) return;
  node.classList.remove("online", "busy", "idle", "warning", "error");
  node.classList.add(cls);
}

function renderDetails(data) {
  $("#schemaVersion").textContent = valueOrNA(data.schema_version);
  $("#dataRevision").textContent = data.data_revision ? `${data.data_revision.slice(0, 8)}…` : "N/A";
  renderDimensionDetails(data);
  renderStrategyMatrix(data);
  renderDryRunLines(data);
  renderTaskDetails(data);
  renderFailureDetails(data);
  renderRoadmap(data);
  renderDataHealth(data);
  renderEvidence(data);
}

function renderDimensionDetails(data) {
  const details = Array.isArray(data.five_dimension_details) ? data.five_dimension_details : [];
  $("#dimensionDetails").innerHTML = details.length ? details.map(item => {
    const delta = Number(item.delta);
    const trend = Number.isFinite(delta) && delta > 0 ? "up" : Number.isFinite(delta) && delta < 0 ? "down" : "flat";
    return `
      <article class="dimension-detail-card ${trend}">
        <div class="dimension-title">
          <strong>${valueOrNA(item.cn)}</strong>
          <b>${item.score === null || item.score === undefined ? "N/A" : Number(item.score).toFixed(1)}</b>
          <span>${Number.isFinite(delta) ? (delta > 0 ? "+" : "") + delta.toFixed(1) : "N/A"}</span>
        </div>
        <p><em>支撑</em>${valueOrNA(item.support, "暂无支撑证据")}</p>
        <p><em>拖累</em>${valueOrNA(item.drag, "暂无拖累项")}</p>
        <p><em>下一步</em>${valueOrNA(item.next, "等待下一轮")}</p>
        <small title="${valueOrNA(item.evidence)}">${valueOrNA(item.evidence, "证据路径 N/A")}</small>
      </article>
    `;
  }).join("") : `<div class="empty">暂无五维细项</div>`;
}

function renderStrategyMatrix(data) {
  const strategy = data.strategy_pool_summary || {};
  const rows = Array.isArray(strategy.matrix) ? strategy.matrix : [];
  $("#matrixDecision").textContent = decisionCn(strategy.matrix_decision || strategy.latest_status || "观察");
  $("#strategyMatrix").innerHTML = rows.length ? `
    <div class="matrix-header">
      <span>周期线</span><span>交易</span><span>WR</span><span>PnL</span><span>PF</span><span>裁决</span>
    </div>
    ${rows.map(row => `
      <div class="matrix-row ${Number(row.pnl) >= 0 ? "positive" : "negative"}">
        <b title="${valueOrNA(row.line_id)}">${lineName(row.line_id)}</b>
        <span>${numberText(row.trades)}</span>
        <span>${percentText(row.winrate)}</span>
        <span>${signedText(row.pnl, 2)}</span>
        <span>${valueOrNA(row.pf, "N/A")}</span>
        <span>${decisionCn(row.decision)}</span>
      </div>
    `).join("")}
    <div class="matrix-note">
      <b>最强证据线：</b>${valueOrNA(strategy.best_line, "N/A")} · ${valueOrNA(strategy.matrix_trend, "等待矩阵继续回证")}
    </div>
  ` : `<div class="empty">暂无 strategy_pool 矩阵</div>`;
}

function renderDryRunLines(data) {
  const dry = data.dry_run_status || {};
  const lines = Array.isArray(dry.lines) ? dry.lines : [];
  $("#dryRunLines").innerHTML = lines.length ? lines.map(line => `
    <article class="dry-line-card ${line.running ? "running" : "stopped"}">
      <div>
        <strong>${valueOrNA(line.line_id)}</strong>
        <span>${valueOrNA(line.market_type)} · ${valueOrNA(line.pair)} · ${valueOrNA(line.mode)}</span>
      </div>
      <b>${line.running ? "运行中" : "停止/无进程"}</b>
      <span>订单 ${numberText(line.open_trades)} / ${numberText(line.closed_trades)}</span>
      <span class="${Number(line.pnl_abs) >= 0 ? "positive" : "negative"}">PnL ${signedText(line.pnl_abs, 2)}</span>
      <small title="${valueOrNA(line.db_path_summary)}">DB ${valueOrNA(line.db_path_summary)} · PID ${valueOrNA(line.pid, "N/A")}</small>
    </article>
  `).join("") : `<div class="empty">暂无 dry-run 证据线</div>`;
}

function renderTaskDetails(data) {
  const summary = data.task_summary || {};
  const current = summary.current || {};
  const history = summary.history || {};
  const recent = Array.isArray(data.recent_tasks) ? data.recent_tasks.slice(0, 8) : [];
  const summaryHtml = `
    <div class="task-closure-summary">
      <span>待处理 <b>${numberText(current.pending ?? summary.pending)}</b></span>
      <span>进行中 <b>${numberText(current.running ?? summary.running)}</b></span>
      <span>未闭合 <b>${numberText(current.unclosed)}</b></span>
      <span>已完成 <b>${numberText(history.completed ?? summary.completed)}</b></span>
      <span>历史失败/部分 <b>${numberText((history.failed ?? summary.failed ?? 0) + (history.partial ?? summary.partial ?? 0))}</b></span>
    </div>
  `;
  const list = recent.length ? recent.map(task => `
    <article class="task-detail-card ${statusClass(task.status || task.result_status)}">
      <strong title="${valueOrNA(task.task_id)}">${valueOrNA(task.task_id)}</strong>
      <span>${valueOrNA(task.target_node, "hub")} · ${valueOrNA(task.task_type, "task")}</span>
      <b>${cnStatus(valueOrNA(task.status || task.result_status))}</b>
      <small>归口 ${taskOwner(task)}</small>
    </article>
  `).join("") : `<div class="empty">暂无近期任务</div>`;
  $("#taskDetailList").innerHTML = summaryHtml + list;
}

function renderFailureDetails(data) {
  const summary = data.failure_patterns_summary || {};
  const buckets = summary.bucket_counts || {};
  const recent = Array.isArray(summary.recent) ? summary.recent.slice(0, 8) : [];
  const bucketHtml = `
    <div class="failure-buckets">
      <span class="open">open 当前未闭合 <b>${numberText(buckets.open)}</b></span>
      <span class="resolved">absorbed 已吸收机制 <b>${numberText(buckets.resolved)}</b></span>
      <span class="history">history 历史样本 <b>${numberText(buckets.archived)}</b></span>
      <span>total 总样本 <b>${numberText(buckets.total)}</b></span>
    </div>
  `;
  const list = recent.length ? recent.map(item => `
    <article class="failure-card ${item.status === "未闭合" ? "open" : item.status === "已吸收" ? "resolved" : "history"}">
      <strong title="${valueOrNA(item.pattern_name)}">${translatePattern(item.pattern_name, item.status)}</strong>
      <span>${valueOrNA(item.status)} · 归口 ${ownerForPattern(item.pattern_name)}</span>
      <small title="${valueOrNA(item.root_cause)}">${valueOrNA(item.root_cause, "已进入 failure_patterns")}</small>
    </article>
  `).join("") : `<div class="empty">暂无异常归口</div>`;
  $("#failureDetailList").innerHTML = bucketHtml + list;
}

function renderRoadmap(data) {
  const rows = Array.isArray(data.roadmap) ? data.roadmap : [];
  $("#roadmapList").innerHTML = rows.length ? rows.map(row => `
    <article class="roadmap-card ${statusClass(row.status)}">
      <div>
        <strong>${valueOrNA(row.stage)}</strong>
        <span>${cnStatus(valueOrNA(row.status))}</span>
      </div>
      <p><em>证据</em><span title="${valueOrNA(row.evidence)}">${valueOrNA(row.evidence)}</span></p>
      <p><em>阻塞</em><span title="${valueOrNA(row.blocker, "无")}">${valueOrNA(row.blocker, "无")}</span></p>
      <p><em>生长点</em><span title="${valueOrNA(row.next, "等待下一轮")}">${valueOrNA(row.next, "等待下一轮")}</span></p>
    </article>
  `).join("") : `<div class="empty">暂无路线图</div>`;
}

function renderDataHealth(data) {
  const health = Array.isArray(data.data_health) ? data.data_health : [];
  $("#dataHealthList").innerHTML = health.length ? health.map(item => `
    <article class="data-health-card ${item.stale ? "stale" : "fresh"}">
      <strong>${sourceLabel(item.name)}</strong>
      <span>${item.stale ? "stale / 需核验" : "fresh / 正常"}</span>
      <small>age ${item.age_seconds === null || item.age_seconds === undefined ? "N/A" : secondsLabel(item.age_seconds)} · ${sourceTime(item.timestamp)}</small>
    </article>
  `).join("") : `<div class="empty">暂无数据源健康信息</div>`;
}

function renderEvidence(data) {
  const evidence = data.evidence_summary || {};
  const latest = evidence.latest || {};
  $("#evidenceLatest").textContent = latest.timestamp ? `最新 ${sourceTime(latest.timestamp)}` : "N/A";
  const byNode = evidence.by_node || {};
  $("#evidenceBody").innerHTML = `
    <div class="evidence-total">
      <strong>${numberText(evidence.total)}</strong>
      <span>总 evidence</span>
    </div>
    <div class="evidence-node-grid">
      ${Object.entries(byNode).map(([node, count]) => `<span>${node}<b>${numberText(count)}</b></span>`).join("") || "<span>暂无节点证据<b>N/A</b></span>"}
    </div>
    <div class="evidence-latest">
      <b>${valueOrNA(latest.node_id, "N/A")}</b>
      <span title="${valueOrNA(latest.filename || latest.task_id)}">${valueOrNA(latest.filename || latest.task_id, "暂无最新证据")}</span>
    </div>
  `;
}

function percentText(value) {
  if (value === undefined || value === null || value === "" || Number.isNaN(Number(value))) return "N/A";
  const num = Number(value);
  return `${(Math.abs(num) <= 1 ? num * 100 : num).toFixed(1)}%`;
}

function signedText(value, digits = 2) {
  if (value === undefined || value === null || value === "" || Number.isNaN(Number(value))) return "N/A";
  const num = Number(value);
  return `${num > 0 ? "+" : ""}${num.toFixed(digits)}`;
}

function lineName(value) {
  const text = String(value || "");
  return text.replace(/_/g, " ").replace("spot", "spot").replace("futures", "futures");
}

function decisionCn(value) {
  const text = String(value || "").toLowerCase();
  if (!text) return "观察";
  if (text.includes("promote")) return "晋级候选";
  if (text.includes("demote")) return "降权";
  if (text.includes("eliminate")) return "淘汰";
  if (text.includes("retain") || text.includes("observe") || text.includes("keep")) return "保留观察";
  if (text.includes("need")) return "补证";
  return value;
}

function taskOwner(task) {
  const node = String(task.target_node || "");
  if (node.includes("local-01")) return "local-01";
  if (node.includes("local-02")) return "local-02";
  if (String(task.task_type || "").includes("dashboard")) return "Hub";
  return "Hub / Codex";
}

function ownerForPattern(pattern) {
  const text = String(pattern || "").toLowerCase();
  if (text.includes("self_update") || text.includes("handler") || text.includes("ps1")) return "Codex";
  if (text.includes("state_reset") || text.includes("stale")) return "Hub / worker";
  if (text.includes("api") || text.includes("vision")) return "Hub";
  return "observation";
}

function tickClock() {
  $("#clock").textContent = new Date().toLocaleString("zh-CN", { hour12: false });
}

function initCanvas() {
  const canvas = $("#oceanCanvas");
  const ctx = canvas.getContext("2d");
  const particles = [];

  function resize() {
    canvas.width = window.innerWidth * window.devicePixelRatio;
    canvas.height = window.innerHeight * window.devicePixelRatio;
    canvas.style.width = `${window.innerWidth}px`;
    canvas.style.height = `${window.innerHeight}px`;
    ctx.setTransform(window.devicePixelRatio, 0, 0, window.devicePixelRatio, 0, 0);
  }

  function seed() {
    particles.length = 0;
    const count = Math.min(105, Math.max(58, Math.round(window.innerWidth / 18)));
    for (let i = 0; i < count; i += 1) {
      particles.push({
        x: Math.random() * window.innerWidth,
        y: Math.random() * window.innerHeight,
        r: Math.random() * 1.5 + .35,
        vx: Math.random() * .22 + .04,
        vy: Math.sin(i) * .05,
        a: Math.random() * .35 + .1
      });
    }
  }

  function draw() {
    ctx.clearRect(0, 0, window.innerWidth, window.innerHeight);
    const time = Date.now() * 0.00035;
    ctx.save();
    ctx.globalCompositeOperation = "lighter";
    for (const p of particles) {
      p.x += p.vx;
      p.y += p.vy + Math.sin(time + p.x * .008) * .07;
      if (p.x > window.innerWidth + 8) p.x = -8;
      if (p.y > window.innerHeight + 8) p.y = -8;
      if (p.y < -8) p.y = window.innerHeight + 8;
      ctx.beginPath();
      ctx.fillStyle = `rgba(66, 220, 255, ${p.a})`;
      ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2);
      ctx.fill();
    }
    for (let row = 0; row < 5; row += 1) {
      ctx.beginPath();
      const baseY = window.innerHeight - 132 + row * 18;
      for (let x = 0; x <= window.innerWidth; x += 16) {
        const y = baseY + Math.sin(x * .012 + time * 2 + row) * 9;
        if (x === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = row % 2 ? "rgba(244,201,106,.12)" : "rgba(46,220,255,.16)";
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    ctx.restore();
    requestAnimationFrame(draw);
  }

  resize();
  seed();
  window.addEventListener("resize", () => {
    resize();
    seed();
  });
  draw();
}

document.addEventListener("visibilitychange", scheduleRefresh);

async function init() {
  tickClock();
  setInterval(tickClock, 1000);
  initCanvas();
  await refresh();
}

init();
