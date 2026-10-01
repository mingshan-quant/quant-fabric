#!/usr/bin/env python3
import datetime
import json
import pathlib
import shutil

ROOT = pathlib.Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def main():
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d")
    backup = ROOT / "08_backups" / (
        "v5_dashboard_report_update_" + datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    )
    backup.mkdir(parents=True, exist_ok=True)
    protected = [
        REPORTS / "dashboard_public_snapshot.json",
        REPORTS / "current_status.md",
        REPORTS / "next_actions.md",
        REPORTS / ("daily_report_" + today + ".md"),
    ]
    for path in protected:
        if path.exists():
            shutil.copy2(str(path), str(backup / path.name))

    status = read_json(REPORTS / "v5_runtime_status_latest.json", {})
    validation = read_json(REPORTS / "v5_runtime_validation_20260621.json", {})
    hot = status.get("hot_lane", {})

    risk_rows = []
    risk_path = LEDGERS / "futures_risk_ledger.jsonl"
    if risk_path.exists():
        with risk_path.open(encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if rec.get("event") == "futures_risk_validation_corrected_v2":
                    risk_rows.append(rec)
    risk_latest = risk_rows[-2:]

    dashboard = REPORTS / "dashboard_public_snapshot.json"
    d = read_json(dashboard, {})
    d["root_version"] = "V5.0"
    d["root_package_version"] = "V5.0"
    d["v5_runtime"] = {
        "status": validation.get("status"),
        "primary_asset": "BNB/USDT:USDT",
        "market_type": "Binance USDT-M Futures perpetual",
        "live_forbidden": True,
        "deploy_forbidden": True,
        "validation_report": validation.get("report_path"),
        "status_report": status.get("report_path"),
        "last_updated": now,
        "gates": validation.get("gates"),
    }
    d["asset_hot_lane"] = {
        "active": hot.get("active"),
        "asset": hot.get("asset"),
        "campaign_id": hot.get("campaign_id"),
        "expires_at": hot.get("expires_at"),
        "claim_policy": hot.get("claim_policy"),
        "observer_throttle": hot.get("observer_throttle"),
        "daemon_task_generation_throttle": hot.get("daemon_task_generation_throttle"),
        "pool_health_policy": hot.get("pool_health_policy"),
    }
    d["single_coin_transparency"] = {
        "asset": "BNB/USDT:USDT",
        "market_type": "futures",
        "baseline_status": "frozen_v1_dynamic_open",
        "verified_positive": 0,
        "hot_lane_policy": "asset_hot_lane_priority_first",
        "latest_validation_tasks": status.get("bnb_task_status"),
        "latest_futures_risk_verdicts": [
            {
                "task_id": x.get("task_id"),
                "trades": x.get("total_trades"),
                "pnl": x.get("profit_total_abs"),
                "pf": x.get("profit_factor"),
                "leverage": x.get("requested_leverage"),
                "liquidation_distance": x.get("liquidation_distance_pct_estimate"),
                "verdict": x.get("verdict"),
            }
            for x in risk_latest
        ],
        "next_root": "leverage native effectiveness + exit_reason unknown parser cleanup; L01 dry-run snapshot is stopped",
    }
    d["current_strategy_bottleneck"] = (
        "BNB/USDT:USDT FreqAI futures remains net negative; "
        "exit_reason parser unknown-heavy; leverage_native_confirmed=false."
    )
    d["capital_scale_candidate"] = (
        "none: live_small not ready; authorization_scope unchanged; verified fee-after net positive count = 0"
    )
    d["generated_at"] = now
    dashboard.write_text(json.dumps(d, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    section = (
        "\n\n## V5.0 BNB 单币透明体真实部署校准（Codex，{now}）\n"
        "- 当前唯一 HOT asset: BNB/USDT:USDT, Binance USDT-M Futures perpetual。\n"
        "- V5 runtime validation: {status}；gates={gates}。\n"
        "- asset_hot_lane: active={active} expires_at={expires}；claim={claim}。\n"
        "- L01 BNB-light: config/list-strategies completed；dry-run lifecycle snapshot partial: stopped，需 Hub/L01 自证，不由 Codex 直接操作本机。\n"
        "- L02 BNB-heavy: 5x 与 futures risk validation completed；仍为 net negative，verified fee-after net positive count=0。\n"
        "- live_small: not ready；authorization_scope 未改；无实盘动作。\n"
    ).format(
        now=now,
        status=validation.get("status"),
        gates=validation.get("gates"),
        active=hot.get("active"),
        expires=hot.get("expires_at"),
        claim=hot.get("claim_policy"),
    )
    for name in ["current_status.md", "daily_report_" + today + ".md"]:
        path = REPORTS / name
        old = path.read_text(encoding="utf-8", errors="ignore") if path.exists() else ""
        marker = "## V5.0 BNB 单币透明体真实部署校准"
        if marker in old:
            old = old.split(marker)[0].rstrip() + "\n" + section
        else:
            old = old.rstrip() + "\n" + section
        path.write_text(old, encoding="utf-8")

    next_section = (
        "\n\n## V5.0 下一处自然生长点（Codex，{now}）\n"
        "1. BNB/USDT:USDT: 不做 full rescan，继续 affected-slice 增量；优先修 leverage_native_confirmed=false 与 exit_reason unknown-heavy。\n"
        "2. L01: dry-run lifecycle snapshot stopped，交 Hub/L01 通过任务系统自证恢复，不由 Codex 直碰本机。\n"
        "3. L02: 继续 BNB futures research-only，不触发 live/deploy；5x 与风险验证均为负样本。\n"
        "4. Ranking/dashboard: 使用 ranking_post_gate 与 futures_risk_ledger corrected_v2；旧 BTC/ETH/SOL/spot 不进入 HOT。\n"
    ).format(now=now)
    next_actions = REPORTS / "next_actions.md"
    old = next_actions.read_text(encoding="utf-8", errors="ignore") if next_actions.exists() else ""
    marker = "## V5.0 下一处自然生长点"
    if marker in old:
        old = old.split(marker)[0].rstrip() + "\n" + next_section
    else:
        old = old.rstrip() + "\n" + next_section
    next_actions.write_text(old, encoding="utf-8")

    manifest = {
        "event": "v5_dashboard_report_update",
        "timestamp": now,
        "backup_path": str(backup),
        "files": [str(x) for x in protected],
        "live_forbidden": True,
        "authorization_scope_unchanged": True,
    }
    report = REPORTS / "v5_dashboard_report_update_20260621.json"
    report.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for name in ["self_audit_actions.jsonl", "engineering_manifest.jsonl"]:
        row = dict(manifest)
        row["ledger_event"] = "codex_v5_dashboard_report_update"
        row["report_path"] = str(report)
        with (LEDGERS / name).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    print(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
