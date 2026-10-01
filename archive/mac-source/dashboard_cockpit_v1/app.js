const appState = {
  snapshot: null,
  dataRevision: null,
  timer: null,
  visible: !document.hidden,
  scoreValues: new Map(),
  stars: [],
  raf: null
};

const DIMENSIONS = [
  { key: "profit", cn: "赚钱", hint: "持续造血", color: "#f5c86f" },
  { key: "efficiency", cn: "效率", hint: "更快更省", color: "#34ddff" },
  { key: "stability", cn: "稳定", hint: "严丝合缝", color: "#3ff0a1" },
  { key: "evidence", cn: "证据", hint: "真实可追", color: "#d8edf7" },
  { key: "evolution", cn: "进化", hint: "自我生长", color: "#b995ff" }
];

const qs = selector => document.querySelector(selector);

function esc(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function isMissing(value) {
  return value === undefined || value === null || value === "";
}

function text(value, fallback = "N/A") {
  return isMissing(value) ? fallback : String(value);
}

function num(value, digits = 0) {
  if (isMissing(value) || Number.isNaN(Number(value))) return "N/A";
  return Number(value).toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits
  });
}

function money(value) {
  if (isMissing(value) || Number.isNaN(Number(value))) return "N/A";
  const n = Number(value);
  const sign = n > 0 ? "+" : "";
  return `${sign}${n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function shortHash(value) {
  const raw = text(value, "");
  if (!raw) return "N/A";
  if (raw.includes("…")) return raw;
  return raw.length > 14 ? `${raw.slice(0, 8)}…${raw.slice(-4)}` : raw;
}

function dateObj(value) {
  if (!value) return null;
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? null : d;
}

function dateText(value) {
  const d = dateObj(value);
  return d ? d.toLocaleString("zh-CN", { hour12: false, month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit" }) : "N/A";
}

function timeText(value) {
  const d = dateObj(value);
  return d ? d.toLocaleTimeString("zh-CN", { hour12: false }) : "N/A";
}

function ageText(seconds) {
  if (isMissing(seconds) || Number.isNaN(Number(seconds))) return "N/A";
  const s = Math.max(0, Number(seconds));
  if (s < 90) return `${Math.round(s)}s`;
  const m = Math.round(s / 60);
  if (m < 90) return `${m}m`;
  return `${Math.round(m / 60)}h`;
}

function cnStatus(value) {
  const raw = text(value, "");
  const lower = raw.toLowerCase();
  if (!raw) return "N/A";
  if (lower.includes("withdr")) return "已撤回候选";
  if (lower.includes("not_ready")) return "未就绪";
  if (lower.includes("ready")) return "就绪";
  if (lower.includes("running")) return "运行中";
  if (lower.includes("stopped")) return "已停止";
  if (lower.includes("awaiting")) return "等待证据";
  if (lower.includes("negative")) return "负收益";
  if (lower.includes("positive")) return "正收益";
  if (lower.includes("cold")) return "冷归档";
  if (lower.includes("idle") || lower.includes("light")) return "空闲";
  if (lower.includes("busy") || lower.includes("claimed")) return "执行中";
  if (lower.includes("stale")) return "陈旧";
  if (lower.includes("fail") || lower.includes("error")) return "异常";
  if (lower.includes("active") || lower.includes("ok")) return "正常";
  return raw;
}

function severityClass(value) {
  const lower = String(value || "").toLowerCase();
  if (lower.includes("fail") || lower.includes("error") || lower.includes("negative") || lower.includes("open") || lower.includes("not_ready") || lower.includes("withdrawn")) return "bad";
  if (lower.includes("stale") || lower.includes("await") || lower.includes("partial") || lower.includes("cold")) return "hot";
  if (lower.includes("positive") || lower.includes("success") || lower.includes("ok") || lower.includes("active") || lower.includes("running")) return "good";
  return "";
}

function setHTML(selector, html) {
  const el = qs(selector);
  if (el) el.innerHTML = html;
}

function empty(label) {
  return `<div class="empty">${esc(label)}</div>`;
}

function scoreMap(snapshot) {
  const map = new Map();
  (snapshot.five_dimension_scores || []).forEach(item => {
    const key = item.key || item.en?.toLowerCase?.();
    if (key) map.set(key, item);
  });
  (snapshot.five_dimension_details || []).forEach(item => {
    const key = item.key || item.cn;
    if (!key) return;
    const canonical = DIMENSIONS.find(d => d.key === key || d.cn === item.cn)?.key || key;
    map.set(canonical, { ...(map.get(canonical) || {}), ...item });
  });
  return map;
}

function renderHeader(snapshot) {
  qs("#systemStatus").textContent = cnStatus(snapshot.system_status);
  qs("#sourceTs").textContent = dateText(snapshot.data_source_timestamp || snapshot.generated_at);
  qs("#hubHealth").textContent = `${text(snapshot.cloud_hub_status?.cloud_hub_api, "api")} / ${text(snapshot.cloud_hub_status?.hermes_gateway, "hermes")}`;
  qs("#scoreUpdated").textContent = `快照 ${dateText(snapshot.data_source_timestamp || snapshot.generated_at)}`;
  qs("#rankingTime").textContent = dateText(snapshot.strategy_pool_ranking?.generated_at);
}

function renderScores(snapshot) {
  const map = scoreMap(snapshot);
  const cards = DIMENSIONS.map(dim => {
    const item = map.get(dim.key) || {};
    const rawScore = item.score ?? item.current_score ?? item.value;
    const score = Number(rawScore);
    const valid = !Number.isNaN(score);
    const pct = valid ? Math.max(0, Math.min(100, (score / 5) * 100)) : 0;
    const delta = item.delta ?? item.change ?? snapshot.score_delta?.[dim.key];
    const d = Number(delta);
    const deltaClass = Number.isNaN(d) || d === 0 ? "" : d > 0 ? "up" : "down";
    const deltaArrow = Number.isNaN(d) || d === 0 ? "→" : d > 0 ? "↗" : "↘";
    const drag = item.drag || item.bottleneck || item.next_growth_point || "";
    return `
      <article class="score-card" title="${esc(drag || item.source || "来自五维快照")}">
        <div class="score-gauge" style="--score-color:${dim.color}; --score-pct:${pct}">
          <b>${valid ? score.toFixed(1) : "N/A"}</b>
        </div>
        <div class="score-meta">
          <strong>${dim.cn}</strong>
          <span>${esc(item.short_hint || dim.hint)}</span>
          <em class="score-delta ${deltaClass}">${deltaArrow} ${Number.isNaN(d) ? "0.0" : d.toFixed(1)}</em>
        </div>
      </article>
    `;
  }).join("");
  setHTML("#scoreGrid", cards);
}

function workerNodeHTML(worker, label) {
  const stale = worker?.stale || !worker?.heartbeat_ok;
  const cls = stale ? "error" : worker?.current_task ? "warning" : "online";
  return `
    <b>${esc(label)}</b>
    <span>${esc(worker?.role_cn || worker?.hostname || "工蜂节点")}</span>
    <small>v${esc(text(worker?.worker_version))} · ${esc(shortHash(worker?.package_hash_short || worker?.package_hash))}</small>
    <em>${esc(stale ? "需自愈" : cnStatus(worker?.health_label || worker?.mode || worker?.status))}</em>
  `;
}

function renderGalaxy(snapshot) {
  const l01 = snapshot.local_01_status || {};
  const l02 = snapshot.local_02_status || {};
  const dry = snapshot.dry_run_status || {};
  const task = snapshot.task_summary || {};
  const evidence = snapshot.evidence_summary || {};
  const rank = snapshot.strategy_pool_ranking?.top?.[0] || {};

  const nodeData = [
    ["#nodeL01", "node-l01", l01, workerNodeHTML(l01, "local-01")],
    ["#nodeL02", "node-l02", l02, workerNodeHTML(l02, "local-02")],
    ["#nodeDry", "node-dry", { status: dry.status }, `
      <b>dry-run</b>
      <span>${esc(text(dry.strategy, "多线 dry-run"))}</span>
      <small>${esc(text(dry.pair, "N/A"))} · ${esc(text(dry.timeframe, "N/A"))}</small>
      <em>${esc(cnStatus(dry.status))}</em>
    `],
    ["#nodeTask", "node-task", { status: task.running ? "running" : task.pending ? "pending" : "idle" }, `
      <b>任务池</b>
      <span>待处理 ${num(task.pending)} · 运行 ${num(task.running)}</span>
      <small>未闭合 ${num(task.current?.unclosed ?? task.stale ?? 0)}</small>
      <em>${task.pending || task.running ? "流转中" : "低水位"}</em>
    `],
    ["#nodeEvidence", "node-evidence", { status: "active" }, `
      <b>证据账本</b>
      <span>总证据 ${num(evidence.total)}</span>
      <small>${esc(text(evidence.latest?.filename, "等待最新证据"))}</small>
      <em>回流中</em>
    `],
    ["#nodeRanking", "node-ranking", { status: rank.status || rank.verdict }, `
      <b>策略排名</b>
      <span>${esc(text(rank.strategy, "等待策略证据"))}</span>
      <small>score ${num(rank.score, 1)} · ${esc(cnStatus(rank.verdict || rank.status))}</small>
      <em>策略漏斗</em>
    `]
  ];

  nodeData.forEach(([selector, positionClass, source, html]) => {
    const el = qs(selector);
    if (!el) return;
    el.className = `space-node ${positionClass} ${statusNodeClass(source)}`;
    el.innerHTML = html;
  });
}

function statusNodeClass(source) {
  const raw = JSON.stringify(source || {}).toLowerCase();
  if (raw.includes("false") && raw.includes("heartbeat_ok")) return "error";
  if (raw.includes("error") || raw.includes("fail") || raw.includes("negative") || raw.includes("withdrawn")) return "warning";
  if (raw.includes("running") || raw.includes("active") || raw.includes("true")) return "online";
  return "";
}

function renderWorkers(snapshot) {
  const workers = [snapshot.local_01_status, snapshot.local_02_status].filter(Boolean);
  if (!workers.length) return setHTML("#workerGrid", empty("等待 worker heartbeat"));
  setHTML("#workerGrid", workers.map(w => {
    const stale = w.stale || !w.heartbeat_ok;
    const dotClass = stale ? "error" : w.current_task ? "warning" : "";
    return `
      <article class="worker-card">
        <div class="worker-top">
          <div>
            <b>${esc(w.node_id || "worker")}</b>
            <span>${esc(w.role_cn || w.hostname || "工蜂节点")}</span>
          </div>
          <em class="status-dot ${dotClass}">${esc(stale ? "stale" : cnStatus(w.health_label || w.mode || w.status))}</em>
        </div>
        <div class="kv">
          <div><span>主机</span><b>${esc(text(w.hostname))}</b></div>
          <div><span>心跳</span><b>${ageText(w.heartbeat_age_seconds)}</b></div>
          <div><span>版本</span><b>${esc(text(w.worker_version))}</b></div>
          <div><span>hash</span><b>${esc(shortHash(w.package_hash_short || w.package_hash))}</b></div>
          <div><span>任务</span><b>${esc(text(w.current_task, "空闲"))}</b></div>
          <div><span>最近证据</span><b>${esc(text(w.last_evidence?.task_id || w.last_evidence?.filename, "暂无"))}</b></div>
        </div>
      </article>
    `;
  }).join(""));
  qs("#workerPulse").textContent = workers.every(w => w.heartbeat_ok && !w.stale) ? "双节点在线" : "需检查";
}

function renderCommand(snapshot) {
  const root = snapshot.current_root || {};
  qs("#rootOwner").textContent = text(root.owner, "Hub");
  setHTML("#currentRoot", `
    <h3>${esc(text(root.title, "等待下一处自然根"))}</h3>
    <p>${esc(text(root.detail, "中枢继续从账本、证据和五维缺口自问。"))}</p>
    <p class="tag-row"><span class="pill hot">${esc(text(root.source, "snapshot"))}</span><span class="pill ${root.needs_master ? "bad" : "good"}">${root.needs_master ? "需要明山拍板" : "暂无拍板项"}</span></p>
  `);

  const readiness = snapshot.live_small_readiness || {};
  const blockers = Array.isArray(readiness.blockers) ? readiness.blockers.slice(0, 3) : [];
  setHTML("#liveReadiness", `
    <h3>live_small 证据门</h3>
    <p>${esc(cnStatus(readiness.status || readiness.readiness || "N/A"))} · scope ${esc(text(readiness.scope))}</p>
    <div class="blockers">
      ${blockers.length ? blockers.map(b => `<span class="pill bad" title="${esc(typeof b === "string" ? b : JSON.stringify(b))}">${esc(typeof b === "string" ? b : (b.reason || b.metric || JSON.stringify(b)))}</span>`).join("") : `<span class="pill good">等待证据自然推进</span>`}
    </div>
  `);

  const health = snapshot.data_health || [];
  setHTML("#dataHealth", health.length ? health.map(item => `
    <div class="health-item ${item.stale ? "stale" : ""}">
      <b>${esc(item.name)}</b>
      <span>${esc(item.stale ? "stale" : "fresh")} · ${ageText(item.age_seconds)}</span>
    </div>
  `).join("") : empty("暂无数据源健康信息"));
}

function renderStrategies(snapshot) {
  const ranking = snapshot.strategy_pool_ranking || {};
  const rows = ranking.top || ranking.all || [];
  if (!rows.length) return setHTML("#strategySky", empty("等待 strategy_pool_ranking"));
  setHTML("#strategySky", rows.slice(0, 8).map((row, index) => {
    const score = Number(row.score);
    const width = Number.isNaN(score) ? 15 : Math.max(8, Math.min(100, score * 12.5));
    const pnl = row.net_pnl;
    const pnlClass = Number(pnl) > 0 ? "positive" : Number(pnl) < 0 ? "negative" : "warning-text";
    return `
      <article class="strategy-star">
        <h3>${index + 1}. ${esc(text(row.strategy, "未知策略"))}</h3>
        <div class="star-score"><i style="--w:${width}%"></i></div>
        <div class="star-meta">
          <div><span>评分</span><b>${num(row.score, 1)}</b></div>
          <div><span>裁决</span><b>${esc(cnStatus(row.verdict || row.status))}</b></div>
          <div><span>净收益</span><b class="${pnlClass}">${money(pnl)}</b></div>
          <div><span>交易</span><b>${num(row.closed_trades)}</b></div>
          <div><span>交易对</span><b>${esc(text(row.pair))}</b></div>
          <div><span>周期</span><b>${esc(text(row.timeframe))}</b></div>
        </div>
      </article>
    `;
  }).join(""));
}

function renderDryRun(snapshot) {
  const dry = snapshot.dry_run_status || {};
  const lines = dry.lines || [];
  qs("#dryRunMode").textContent = dry.no_live_started ? "dry-run only" : "检查授权";
  setHTML("#dryRunSummary", `
    <div class="summary-tile"><span>状态</span><b>${esc(cnStatus(dry.status))}</b></div>
    <div class="summary-tile"><span>PID</span><b>${esc(text(dry.pid))}</b></div>
    <div class="summary-tile"><span>开仓 / 平仓</span><b>${num(dry.open_trades)} / ${num(dry.closed_trades)}</b></div>
    <div class="summary-tile"><span>PnL</span><b class="${Number(dry.pnl_abs) > 0 ? "positive" : Number(dry.pnl_abs) < 0 ? "negative" : ""}">${money(dry.pnl_abs)}</b></div>
  `);
  setHTML("#dryRunLines", lines.length ? lines.slice(0, 7).map(line => {
    const cls = Number(line.pnl_abs) > 0 ? "positive" : Number(line.pnl_abs) < 0 ? "negative" : "";
    return `
      <article class="line-card ${cls}">
        <div>
          <h3>${esc(line.line_id || line.db_path_summary || "dry-run line")}</h3>
          <p>${esc(text(line.pair))} · ${esc(text(line.timeframe))} · ${esc(text(line.strategy))} · ${num(line.open_trades)} open / ${num(line.closed_trades)} closed</p>
        </div>
        <div class="pnl">${money(line.pnl_abs)}</div>
      </article>
    `;
  }).join("") : empty("等待 dry-run / live snapshot 证据"));
}

function renderQuality(snapshot) {
  const q = snapshot.execution_quality_summary || {};
  qs("#qualityTotal").textContent = `${num(q.total)} 条`;
  setHTML("#qualityStats", `
    <div class="summary-tile"><span>正向</span><b class="positive">${num(q.positive)}</b></div>
    <div class="summary-tile"><span>负向</span><b class="negative">${num(q.negative)}</b></div>
    <div class="summary-tile"><span>等待</span><b class="warning-text">${num(q.awaiting)}</b></div>
  `);
  const recent = q.recent || [];
  setHTML("#qualityFeed", recent.length ? recent.slice(0, 8).map(row => `
    <article class="feed-row">
      <time>${esc(timeText(row.timestamp))}</time>
      <div>
        <h3>${esc(text(row.strategy))} · ${esc(text(row.pair))} · ${esc(text(row.timeframe))}</h3>
        <p>${esc(text(row.evidence_ref, "等待 evidence_ref"))}</p>
      </div>
      <span class="pill ${severityClass(row.verdict)} verdict">${esc(cnStatus(row.verdict))}</span>
    </article>
  `).join("") : empty("等待 execution_quality 回流"));
}

function renderTasks(snapshot) {
  const t = snapshot.task_summary || {};
  const metrics = [
    ["待处理", t.pending],
    ["运行中", t.running],
    ["未闭合", t.current?.unclosed ?? t.stale],
    ["已完成", t.completed],
    ["历史失败", t.failed],
    ["部分完成", t.partial]
  ];
  setHTML("#taskMetrics", metrics.map(([k, v]) => `<div class="task-tile"><span>${esc(k)}</span><b>${num(v)}</b></div>`).join(""));
  const recent = snapshot.recent_tasks || [];
  setHTML("#taskFeed", recent.length ? recent.slice(0, 8).map(row => `
    <article class="feed-row">
      <time>${esc(timeText(row.updated_at || row.created_at || row.timestamp))}</time>
      <div>
        <h3>${esc(text(row.task_id || row.id, "task"))}</h3>
        <p>${esc(text(row.task_type || row.status || "task lifecycle"))}</p>
      </div>
      <span class="pill ${severityClass(row.status)}">${esc(cnStatus(row.status))}</span>
    </article>
  `).join("") : `<article class="feed-row"><time>now</time><div><h3>当前队列清爽</h3><p>${esc(t.display_note || "没有可展示的最近任务。")}</p></div><span class="pill good">低水位</span></article>`);
}

function renderImmunity(snapshot) {
  const f = snapshot.failure_patterns_summary || {};
  const buckets = f.bucket_counts || {};
  qs("#failureCount").textContent = `open ${num(buckets.open ?? f.open_patterns_count)} / total ${num(buckets.total ?? f.total_patterns)}`;
  setHTML("#immunityStats", `
    <div class="immune-tile"><span>未闭合</span><b class="negative">${num(buckets.open ?? f.open_patterns_count)}</b></div>
    <div class="immune-tile"><span>已修复</span><b class="positive">${num(buckets.resolved ?? f.resolved_patterns_count)}</b></div>
    <div class="immune-tile"><span>冷归档</span><b>${num(buckets.archived ?? f.archived_patterns_count)}</b></div>
    <div class="immune-tile"><span>总样本</span><b class="warning-text">${num(buckets.total ?? f.total_patterns)}</b></div>
  `);
  const recent = f.recent || [];
  setHTML("#immunityFeed", recent.length ? recent.slice(0, 8).map(row => `
    <article class="feed-row">
      <time>${esc(timeText(row.timestamp))}</time>
      <div>
        <h3>${esc(text(row.pattern_name || row.pattern_id, "failure_pattern"))}</h3>
        <p title="${esc(row.root_cause || "")}">${esc(text(row.root_cause, "已入 failure_patterns"))}</p>
      </div>
      <span class="pill ${severityClass(row.status)}">${esc(cnStatus(row.status))}</span>
    </article>
  `).join("") : empty("当前没有未闭合异常样本"));
}

function renderOrgans(snapshot) {
  const a = snapshot.self_audit_summary || {};
  qs("#organTotal").textContent = `${num(a.total)} 条`;
  const top = a.top_organs || [];
  setHTML("#organCloud", top.length ? top.slice(0, 8).map(([name, count]) => `
    <div class="organ-pill"><b>${esc(name || "unknown")}</b><span>${num(count)} 次自问</span></div>
  `).join("") : empty("等待 self_audit_actions"));

  const recent = a.recent || [];
  setHTML("#organFeed", recent.length ? recent.slice(0, 7).map(row => `
    <article class="feed-row">
      <time>${esc(timeText(row.timestamp))}</time>
      <div>
        <h3>${esc(text(row.organ || row.action, "self audit"))}</h3>
        <p>${esc(text(row.summary || row.action || row.report_path, "静默入账"))}</p>
      </div>
      <span class="pill ${severityClass(row.status)}">${esc(cnStatus(row.status || "入账"))}</span>
    </article>
  `).join("") : empty("等待自运营器官动作"));
}

function renderRoadmap(snapshot) {
  const rows = snapshot.roadmap || [];
  setHTML("#roadmap", rows.length ? rows.map(row => `
    <article class="road-card">
      <div class="road-top">
        <h3>${esc(text(row.stage, "阶段"))}</h3>
        <span class="pill ${severityClass(row.status)}">${esc(cnStatus(row.status))}</span>
      </div>
      <div class="road-meta">
        <span title="${esc(row.evidence || "")}">证据：${esc(text(row.evidence, "等待证据"))}</span>
        <span title="${esc(row.blocker || "")}">阻塞：${esc(text(row.blocker, "无"))}</span>
        <span title="${esc(row.next || "")}">生长：${esc(text(row.next, "等待自然触发"))}</span>
        <span>口径：证据门驱动</span>
      </div>
    </article>
  `).join("") : empty("等待路线图证据"));
}

function renderAll(snapshot) {
  renderHeader(snapshot);
  renderScores(snapshot);
  renderGalaxy(snapshot);
  renderWorkers(snapshot);
  renderCommand(snapshot);
  renderStrategies(snapshot);
  renderDryRun(snapshot);
  renderQuality(snapshot);
  renderTasks(snapshot);
  renderImmunity(snapshot);
  renderOrgans(snapshot);
  renderRoadmap(snapshot);
}

async function fetchSnapshot(forceRender = false) {
  const started = Date.now();
  try {
    qs("#refreshStatus").textContent = "刷新中";
    const response = await fetch(`/api/dashboard/snapshot?ts=${Date.now()}`, {
      cache: "no-store",
      headers: { "Accept": "application/json" }
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const snapshot = await response.json();
    const revision = snapshot.data_revision || `${snapshot.generated_at}-${snapshot.data_source_timestamp}`;
    const changed = revision !== appState.dataRevision;
    appState.snapshot = snapshot;
    if (changed || forceRender) {
      appState.dataRevision = revision;
      renderAll(snapshot);
      qs("#refreshStatus").textContent = `已更新 ${Math.round((Date.now() - started) / 10) / 100}s`;
    } else {
      qs("#refreshStatus").textContent = "无变化";
    }
  } catch (error) {
    console.error("dashboard snapshot fetch failed", error);
    qs("#refreshStatus").textContent = `stale: ${error.message}`;
  } finally {
    scheduleNext();
  }
}

function scheduleNext() {
  clearTimeout(appState.timer);
  const snapshot = appState.snapshot || {};
  const policy = snapshot.refresh_policy || {};
  const running = String(snapshot.system_status || "").toLowerCase().includes("running");
  const seconds = document.hidden
    ? (policy.hidden_seconds || 60)
    : running
      ? (policy.running_seconds || 10)
      : (policy.idle_seconds || 30);
  appState.timer = setTimeout(() => fetchSnapshot(false), Math.max(5, seconds) * 1000);
}

function tickClock() {
  const el = qs("#clock");
  if (el) el.textContent = new Date().toLocaleTimeString("zh-CN", { hour12: false });
}

function setupVisibility() {
  document.addEventListener("visibilitychange", () => {
    appState.visible = !document.hidden;
    if (appState.visible) fetchSnapshot(false);
    else scheduleNext();
  });
}

function initStars() {
  const canvas = qs("#starfield");
  if (!canvas) return;
  const ctx = canvas.getContext("2d", { alpha: true });
  const resize = () => {
    const ratio = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = Math.floor(window.innerWidth * ratio);
    canvas.height = Math.floor(window.innerHeight * ratio);
    canvas.style.width = `${window.innerWidth}px`;
    canvas.style.height = `${window.innerHeight}px`;
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    const count = Math.min(150, Math.max(70, Math.floor((window.innerWidth * window.innerHeight) / 14500)));
    appState.stars = Array.from({ length: count }, () => ({
      x: Math.random() * window.innerWidth,
      y: Math.random() * window.innerHeight,
      r: Math.random() * 1.4 + 0.25,
      vx: (Math.random() - 0.5) * 0.12,
      vy: Math.random() * 0.05 + 0.02,
      a: Math.random() * 0.6 + 0.2
    }));
  };
  const draw = () => {
    if (!document.hidden) {
      ctx.clearRect(0, 0, window.innerWidth, window.innerHeight);
      const grad = ctx.createRadialGradient(window.innerWidth * .52, window.innerHeight * .42, 0, window.innerWidth * .52, window.innerHeight * .42, Math.max(window.innerWidth, window.innerHeight) * .55);
      grad.addColorStop(0, "rgba(52,221,255,0.07)");
      grad.addColorStop(.42, "rgba(122,91,255,0.035)");
      grad.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, window.innerWidth, window.innerHeight);
      appState.stars.forEach(star => {
        star.x += star.vx;
        star.y += star.vy;
        if (star.y > window.innerHeight + 10) star.y = -10;
        if (star.x < -10) star.x = window.innerWidth + 10;
        if (star.x > window.innerWidth + 10) star.x = -10;
        ctx.beginPath();
        ctx.arc(star.x, star.y, star.r, 0, Math.PI * 2);
        ctx.fillStyle = `rgba(206,244,255,${star.a})`;
        ctx.fill();
      });
    }
    appState.raf = requestAnimationFrame(draw);
  };
  window.addEventListener("resize", resize, { passive: true });
  resize();
  draw();
}

function init() {
  tickClock();
  setInterval(tickClock, 1000);
  setupVisibility();
  initStars();
  fetchSnapshot(true);
}

init();
