#!/usr/bin/env python3
import datetime
import hashlib
import json
import pathlib

ROOT = pathlib.Path("/opt/quant-fabric")
REPORTS = ROOT / "04_reports"
LEDGERS = ROOT / "14_ledgers"
INBOX = ROOT / "03_evidence" / "inbox"


def read_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def iter_jsonl(path):
    if not path.exists():
        return
    with path.open(encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                yield json.loads(line)
            except Exception:
                continue


def main():
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    status = read_json(REPORTS / "v5_runtime_status_latest.json", {})
    validation = read_json(REPORTS / "v5_runtime_validation_20260621.json", {})
    dashboard = read_json(REPORTS / "dashboard_public_snapshot.json", {})
    baseline = read_json(LEDGERS / "bnb_usdt_usdt_historical_baseline.json", {})
    hot = read_json(LEDGERS / "asset_hot_lane_state.json", {})

    task_ids = [
        "codex-v5-bnb-futures-freqai-risk-5x-20260621",
        "codex-v5-bnb-futures-risk-ledger-validation-20260621",
        "codex-v5-bnb-light-config-doctor-20260621",
        "codex-v5-bnb-light-list-strategies-20260621",
        "codex-v5-bnb-light-dryrun-evidence-20260621",
    ]
    latest_results = {}
    for rec in iter_jsonl(LEDGERS / "results.jsonl") or []:
        if rec.get("task_id") in task_ids:
            latest_results[rec.get("task_id")] = rec

    latest_evidence = []
    for rec in iter_jsonl(LEDGERS / "evidence_index.jsonl") or []:
        if rec.get("task_id") in task_ids or rec.get("evidence_type") in ["v5_runtime_status", "v5_runtime_validation"]:
            latest_evidence.append(rec)

    risk_rows = [
        rec
        for rec in (iter_jsonl(LEDGERS / "futures_risk_ledger.jsonl") or [])
        if rec.get("event") == "futures_risk_validation_corrected_v2"
    ]

    report = REPORTS / "Codex_V5_P0_P2_real_deploy_20260621.md"
    lines = [
        "# Codex V5.0 P0-P2 真实部署回证",
        "",
        f"- generated_at: {now}",
        "- scope: cloud-hub-01 / Hermes 工程层；未直接操作 L01/L02 Windows 本机；未改 live/API key/authorization_scope。",
        "- primary_asset: BNB/USDT:USDT, Binance USDT-M Futures perpetual。",
        "- live/deploy: forbidden; authorization_scope unchanged; verified fee-after net positive count = 0。",
        "",
        "## 文件系统复核",
        "- 前序声明不能当事实源；本轮以 /opt/quant-fabric 真实文件为准复核。",
        "- 已补齐缺失脚本: /opt/quant-fabric/10_scripts/v5_runtime_status.py, /opt/quant-fabric/10_scripts/v5_runtime_validate.py, /opt/quant-fabric/10_scripts/affected_slice_rescan.py。",
        "- 已复核存在: safe_task_ingestion, asset_hot_lane_control/state, pool_health hot protection, observer throttle, API priority-first claim, baseline registry, incremental scheduler, ranking_post_gate。",
        "",
        "## V5 runtime validation",
        "```json",
        json.dumps(
            {
                "status": validation.get("status"),
                "gates": validation.get("gates"),
                "hot_lane": hot,
                "task_status": status.get("bnb_task_status"),
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )[:12000],
        "```",
        "",
        "## BNB baseline",
        "```json",
        json.dumps(baseline, ensure_ascii=False, indent=2, sort_keys=True),
        "```",
        "",
        "## 最新任务结果",
    ]
    for task_id, rec in latest_results.items():
        details = rec.get("details") or {}
        bt = details.get("structured_backtest_result") or {}
        lines.append(
            "- {task_id}: status={status} node={node} summary={summary}".format(
                task_id=task_id,
                status=rec.get("status"),
                node=rec.get("node_id"),
                summary=rec.get("summary"),
            )
        )
        if bt:
            lines.append(
                "  - trades={trades} winrate={wr} pnl={pnl} pf={pf} fee={fee} exit={exit}".format(
                    trades=bt.get("total_trades"),
                    wr=bt.get("winrate"),
                    pnl=bt.get("profit_total_abs"),
                    pf=bt.get("profit_factor"),
                    fee=bt.get("fee_estimate"),
                    exit=bt.get("exit_reason_counts"),
                )
            )
        if task_id.endswith("dryrun-evidence-20260621"):
            lines.append(
                "  - dry_run_status={status} failure_reason={reason}".format(
                    status=details.get("dry_run_status"),
                    reason=details.get("failure_reason"),
                )
            )

    lines.extend(["", "## Futures risk ledger corrected_v2"])
    for rec in risk_rows[-4:]:
        lines.append(
            "- {task_id}: lev={lev} pnl={pnl} pf={pf} funding={funding} slippage={slip} "
            "liq_dist={liq} native={native} verdict={verdict}".format(
                task_id=rec.get("task_id"),
                lev=rec.get("requested_leverage"),
                pnl=rec.get("profit_total_abs"),
                pf=rec.get("profit_factor"),
                funding=rec.get("funding_cost_estimate"),
                slip=rec.get("slippage_cost_estimate"),
                liq=rec.get("liquidation_distance_pct_estimate"),
                native=rec.get("leverage_native_confirmed"),
                verdict=rec.get("verdict"),
            )
        )

    lines.extend(
        [
            "",
            "## Dashboard / reports",
            "- dashboard: /opt/quant-fabric/04_reports/dashboard_public_snapshot.json",
            "- current_status: /opt/quant-fabric/04_reports/current_status.md",
            "- next_actions: /opt/quant-fabric/04_reports/next_actions.md",
            "- daily_report: /opt/quant-fabric/04_reports/daily_report_20260621.md",
            "- dashboard v5_runtime.status: " + str((dashboard.get("v5_runtime") or {}).get("status")),
            "",
            "## 回滚",
            "- /opt/quant-fabric/08_backups/v5_real_deploy_20260621T155323Z",
            "- /opt/quant-fabric/08_backups/v5_runtime_status_visibility_20260621T160142Z",
            "- /opt/quant-fabric/08_backups/v5_dashboard_report_update_20260621T160723Z",
            "",
            "## 下一处自然生长点",
            "1. leverage_native_confirmed=false，需要确认 Freqtrade futures backtest 是否真实生效 leverage，而不是 post-process estimate。",
            "2. exit_reason_counts 仍为 unknown-heavy，需要 parser/strategy export 层继续修。",
            "3. L01 dry-run lifecycle snapshot stopped，需要 Hub/L01 通过任务系统自证恢复；Codex 不直接触碰本机。",
            "4. BNB FreqAI futures 当前仍为负样本，live_small 不 ready。",
        ]
    )
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")

    payload = {
        "event": "codex_v5_p0_p2_real_deploy_report",
        "generated_at": now,
        "report_path": str(report),
        "validation_status": validation.get("status"),
        "primary_asset": "BNB/USDT:USDT",
        "live_forbidden": True,
        "authorization_scope_unchanged": True,
        "verified_fee_after_net_positive_count": 0,
        "latest_results": list(latest_results.keys()),
        "evidence_count": len(latest_evidence),
    }
    evidence = INBOX / (
        datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        + "_cloud-hub-01_codex_v5_p0_p2_real_deploy_report.json"
    )
    evidence.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    for name in ["self_audit_actions.jsonl", "engineering_manifest.jsonl"]:
        row = dict(payload)
        row["ledger_event"] = "codex_v5_p0_p2_real_deploy_report"
        row["evidence_path"] = str(evidence)
        with (LEDGERS / name).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    print(
        json.dumps(
            {
                "report": str(report),
                "evidence": str(evidence),
                "sha256": hashlib.sha256(report.read_bytes()).hexdigest(),
            },
            ensure_ascii=False,
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
