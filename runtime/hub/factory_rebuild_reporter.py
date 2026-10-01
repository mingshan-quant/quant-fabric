#!/usr/bin/env python3
"""Generate factory rebuild reports from current cloud-hub facts."""
# LEDGER_READER_MODE: bounded_tail
import json
import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
SCRIPTS = ROOT / "10_scripts"
DAEMON_DIR = LEDGERS / "self_operating_daemon"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def iter_jsonl(path, tail=None):
    if not path.exists():
        return []
    try:
        with path.open("rb") as handle:
            handle.seek(0, 2)
            size = handle.tell()
            start = max(0, size - 32 * 1024 * 1024)
            handle.seek(start)
            payload = handle.read()
        if start:
            first_newline = payload.find(b"\n")
            payload = (
                payload[first_newline + 1:]
                if first_newline >= 0
                else b""
            )
        lines = payload.decode("utf-8", "ignore").splitlines()
    except Exception:
        return []
    if tail:
        lines = lines[-tail:]
    out = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
            if isinstance(obj, dict):
                out.append(obj)
        except Exception:
            continue
    return out


def append_jsonl(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(obj, ensure_ascii=False, sort_keys=True) + "\n")


def sh(cmd, timeout=20):
    try:
        return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=timeout).stdout.strip()
    except Exception as exc:
        return "ERROR: %s" % exc


def exists_table(paths):
    rows = ["| Path | Exists | Size |", "|------|--------|------|"]
    for p in paths:
        rows.append("| `%s` | %s | %s |" % (p, p.exists(), p.stat().st_size if p.exists() and p.is_file() else ""))
    return "\n".join(rows)


def latest_nodes():
    doc = read_json(LEDGERS / "latest_node_state.json", {}) or {}
    workers = doc.get("workers", {}) if isinstance(doc, dict) else {}
    out = {}
    for node_id in ("local-01", "local-02"):
        row = workers.get(node_id, {}) if isinstance(workers, dict) else {}
        out[node_id] = {
            "hostname": row.get("hostname"),
            "status": row.get("status"),
            "worker_version": row.get("worker_version"),
            "timestamp": row.get("timestamp"),
            "current_task": row.get("current_task"),
        }
    return out


def evidence_type_coverage():
    rows = iter_jsonl(LEDGERS / "evidence_index.jsonl", tail=5000)
    eq_rows = iter_jsonl(LEDGERS / "execution_quality_ledger.jsonl", tail=5000)
    e_types = {}
    for row in rows:
        typ = row.get("evidence_type") or row.get("task_type") or row.get("type") or "unknown"
        e_types[typ] = e_types.get(typ, 0) + 1
    eq_text = "\n".join(json.dumps(r, ensure_ascii=False) for r in eq_rows)
    coverage = {}
    for typ, count in sorted(e_types.items()):
        coverage[typ] = {
            "evidence_index_count_tail": count,
            "parser_known": typ not in ("unknown", "generic"),
            "eq_seen_tail": typ in eq_text,
            "hot_cold_required": True,
        }
    return coverage


def model_state():
    return read_json(REPORTS / "model_routing_value_audit_latest.json", {}) or {}


def level_state():
    return read_json(LEDGERS / "level_gate_v2.json", {}) or {}


def factory_state():
    return read_json(LEDGERS / "bnb_factory_stage3_state.json", {}) or read_json(LEDGERS / "bnb_factory_state.json", {}) or {}


def build_reports():
    timestamp = now_iso()
    daemon = read_json(DAEMON_DIR / "daemon_process_registry.json", {}) or {}
    smoke = read_json(REPORTS / "daemon_post_restart_smoke_latest.json", {}) or {}
    level = level_state()
    factory = factory_state()
    cron = read_json(REPORTS / "cron_stderr_audit_latest.json", {}) or {}
    model = model_state()
    nodes = latest_nodes()
    hot_lane = read_json(LEDGERS / "asset_hot_lane_state.json", {}) or {}
    coverage = evidence_type_coverage()

    map_md = f"""# CODEX Factory Rebuild Engineering Map

Generated: `{timestamp}`

## Roles

- Hub / Hermes / cloud-hub-01: factory master, scheduling, ledgers, evidence absorption, reports.
- L01 / local-01: light BNB worker, dry-run lifecycle and lightweight evidence.
- L02 / local-02: medium-heavy BNB worker, matrix/FreqAI/backtest/risk/trade-summary evidence.
- Codex: cloud-hub reachable engineering knife only.
- MingShan: direction, resources, authorization, capital, live_small/live approval.

## Current Level

- machine: `{level.get('current_level')}`
- full: `{level.get('current_level_full_name_cn')}`
- verified_positive: `{level.get('verified_positive', 0)}`
- forward_candidate: `{level.get('forward_candidate', 0)}`
- live_small: `{level.get('live_small_readiness', 'NOT_READY')}`

## Daemon

- service: `quant-fabric-self-operating-daemon.service`
- pid: `{daemon.get('process', {}).get('pid')}`
- runtime_mismatch: `{daemon.get('runtime_mismatch')}`
- restart_required: `{daemon.get('restart_required')}`
- smoke_ok: `{smoke.get('ok')}`
- registry: `{DAEMON_DIR / 'daemon_process_registry.json'}`

## Three Machines

```json
{json.dumps(nodes, ensure_ascii=False, indent=2, sort_keys=True)}
```

## Key Files

{exists_table([
    ROOT / '00_root_seed',
    REPORTS / 'current_status.md',
    REPORTS / 'daily_report_20260626.md',
    REPORTS / 'STAGE4-BNB-DECONTAMINATION-MANIFEST.md',
    LEDGERS / 'bnb_factory_state.json',
    LEDGERS / 'bnb_factory_stage3_state.json',
    LEDGERS / 'level_gate_v2.json',
    LEDGERS / 'asset_hot_lane_state.json',
    SCRIPTS / 'self_operating_daemon.py',
    SCRIPTS / 'observer_candidate_bridge.py',
    SCRIPTS / 'asset_hot_lane_control.py',
])}

## HOT / COLD Boundary

- HOT asset: `BNB/USDT:USDT`.
- asset_hot_lane_state.active: `{hot_lane.get('active')}`
- reason: `{hot_lane.get('reason')}`
- Old BTC/ETH/SOL assets remain COLD/reference unless Hub explicitly reopens a new single-asset lane.

## Evidence Type Coverage Tail

```json
{json.dumps(coverage, ensure_ascii=False, indent=2, sort_keys=True)[:12000]}
```

## Model Routing

```json
{json.dumps(model, ensure_ascii=False, indent=2, sort_keys=True)}
```
"""

    action_md = f"""# CODEX Factory Rebuild Action Plan

Generated: `{timestamp}`

## P0

1. Daemon lifecycle registry and runtime hash audit.
   - Evidence: `{DAEMON_DIR / 'daemon_process_registry.json'}`
   - Goal: remove disk-code/runtime-process split.
   - Owner: Codex for scripts, Hub/systemd for runtime.

2. Daemon restart + post-restart smoke.
   - Evidence: `{REPORTS / 'daemon_post_restart_smoke_latest.json'}`
   - Goal: make task_generation run from current disk code.

## P1

1. HOT lane single policy loader and reject/cold reason log.
2. Evidence parser/absorber coverage map to close evidence_index-only gaps.
3. Daily report and dashboard consume Level full-name states.

## P2

1. Failure pattern HOT/COLD classifier.
2. Model routing value refresh cadence and stale audit guard.
3. Worker package acceptance policy for pair/market/task-role.

## P3

1. Log rotation and cold artifact compaction.
2. Dashboard/QQ summary simplification around BNB factory.
3. State DB/WAL checkpoint candidate after Hub approval.
"""

    patch_md = f"""# CODEX Factory Rebuild Patch Manifest

Generated: `{timestamp}`

## Added

- `/opt/quant-fabric/10_scripts/daemon_runtime_hash_audit.py`
- `/opt/quant-fabric/10_scripts/daemon_post_restart_smoke.py`
- `/opt/quant-fabric/10_scripts/daemon_restart_commands.sh`
- `/opt/quant-fabric/14_ledgers/self_operating_daemon/daemon_desired_state.json`
- `/opt/quant-fabric/14_ledgers/self_operating_daemon/daemon_process_registry.json`

## Reports

- `/opt/quant-fabric/04_reports/daemon_runtime_hash_audit_latest.json`
- `/opt/quant-fabric/04_reports/daemon_post_restart_smoke_latest.json`
- `/opt/quant-fabric/04_reports/CODEX_FACTORY_REBUILD_ENGINEERING_MAP.md`
- `/opt/quant-fabric/04_reports/CODEX_FACTORY_REBUILD_ACTION_PLAN.md`
- `/opt/quant-fabric/04_reports/CODEX_FACTORY_REBUILD_PATCH_MANIFEST.md`
- `/opt/quant-fabric/04_reports/CODEX_FACTORY_REBUILD_SMOKE_REPORT.md`
- `/opt/quant-fabric/04_reports/CODEX_FACTORY_REBUILD_NEXT_GROWTH.md`

## Boundary

No direct L01/L02 operation, no strategy logic change, no live order, no API key/authorization_scope change.

## Rollback

Scripts are additive. To rollback runtime restart, use:

```bash
systemctl restart quant-fabric-self-operating-daemon.service
```

To remove additive scripts:

```bash
rm -f /opt/quant-fabric/10_scripts/daemon_runtime_hash_audit.py
rm -f /opt/quant-fabric/10_scripts/daemon_post_restart_smoke.py
rm -f /opt/quant-fabric/10_scripts/daemon_restart_commands.sh
```
"""

    smoke_md = f"""# CODEX Factory Rebuild Smoke Report

Generated: `{timestamp}`

## Daemon

```json
{json.dumps(smoke or daemon, ensure_ascii=False, indent=2, sort_keys=True)[:12000]}
```

## Cron / Model

- cron high_risk: `{cron.get('high_risk')}`
- cron status: `{cron.get('status')}`
- model audit timestamp: `{model.get('timestamp')}`
- model pro downgrade candidates: `{model.get('pro_downgrade_candidates')}`

## Factory

```json
{json.dumps({
    "level": factory.get("level_gate", {}).get("current_level") or level.get("current_level"),
    "risk": factory.get("market_snapshot", {}).get("risk_source_status"),
    "verified_positive": factory.get("verified_positive", 0),
    "forward_candidate": factory.get("forward_candidate", 0),
    "live_small": factory.get("live_small_readiness", "NOT_READY"),
}, ensure_ascii=False, indent=2, sort_keys=True)}
```

## Workers

```json
{json.dumps(nodes, ensure_ascii=False, indent=2, sort_keys=True)}
```
"""

    next_md = f"""# CODEX Factory Rebuild Next Growth

Generated: `{timestamp}`

## Highest Evidence Yield / Time Cost

1. Connect daemon task_generation proof to BNB-only HOT lane after restart.
2. Add HOT lane policy loader used by daemon, observer, pool_health, ranking, report.
3. Build evidence_type coverage map into a recurring self-audit so parser gaps become tasks.
4. Refresh model routing audit automatically; stale timestamp currently `{model.get('timestamp')}`.
5. Keep live_small blocked until verified fee-positive BNB futures evidence exists.

## Current Money Boundary

- verified_positive: `{level.get('verified_positive', 0)}`
- forward_candidate: `{level.get('forward_candidate', 0)}`
- live_small: `{level.get('live_small_readiness', 'NOT_READY')}`
"""

    outputs = {
        "map": REPORTS / "CODEX_FACTORY_REBUILD_ENGINEERING_MAP.md",
        "action": REPORTS / "CODEX_FACTORY_REBUILD_ACTION_PLAN.md",
        "patch": REPORTS / "CODEX_FACTORY_REBUILD_PATCH_MANIFEST.md",
        "smoke": REPORTS / "CODEX_FACTORY_REBUILD_SMOKE_REPORT.md",
        "next": REPORTS / "CODEX_FACTORY_REBUILD_NEXT_GROWTH.md",
    }
    texts = {"map": map_md, "action": action_md, "patch": patch_md, "smoke": smoke_md, "next": next_md}
    for key, path in outputs.items():
        path.write_text(texts[key], encoding="utf-8")

    event = {
        "event": "engineering_patch",
        "event_id": "codex_factory_rebuild_stage0_stage1_20260626",
        "timestamp": timestamp,
        "source": "openai_codex",
        "asset": "BNB/USDT:USDT",
        "stage": "factory_rebuild_stage0_stage1",
        "reports": {k: str(v) for k, v in outputs.items()},
        "daemon_runtime_mismatch": daemon.get("runtime_mismatch"),
        "daemon_smoke_ok": smoke.get("ok"),
        "verified_positive": level.get("verified_positive", 0),
        "forward_candidate": level.get("forward_candidate", 0),
        "live_small_readiness": level.get("live_small_readiness", "NOT_READY"),
        "live_forbidden": True,
        "authorization_scope_changed": False,
    }
    append_jsonl(LEDGERS / "engineering_manifest.jsonl", event)
    append_jsonl(LEDGERS / "self_audit_actions.jsonl", {
        **event,
        "event": "self_audit_action",
        "action": "factory_rebuild_stage0_stage1_reports_generated",
        "status": "completed",
        "silent": True,
    })
    return outputs


def main() -> int:
    outputs = build_reports()
    print(json.dumps({k: str(v) for k, v in outputs.items()}, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
