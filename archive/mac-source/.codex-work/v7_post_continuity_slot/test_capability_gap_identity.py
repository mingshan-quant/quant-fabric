#!/usr/bin/env python3
"""Regression check for stable capability-gap self-audit identity."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import self_operating_daemon as daemon


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="qf-gap-identity-") as raw_root:
        ledger = Path(raw_root) / "self_audit_actions.jsonl"
        daemon.SELF_AUDIT_ACTIONS = ledger
        daemon.record_self_audit_action(
            "capability_gap_scanner",
            "codex_backlog_candidate",
            "info",
            {"gap": "misc_engineering_gap", "count": 210, "example": "first"},
            identity={"gap": "misc_engineering_gap", "state": "active"},
        )
        daemon.record_self_audit_action(
            "capability_gap_scanner",
            "codex_backlog_candidate",
            "info",
            {"gap": "misc_engineering_gap", "count": 211, "example": "second"},
            identity={"gap": "misc_engineering_gap", "state": "active"},
        )
        daemon.record_self_audit_action(
            "capability_gap_scanner",
            "codex_backlog_candidate",
            "info",
            {"gap": "structured_backtest_and_strategy_verdict", "count": 98},
            identity={
                "gap": "structured_backtest_and_strategy_verdict",
                "state": "active",
            },
        )
        rows = [
            json.loads(line)
            for line in ledger.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        assert len(rows) == 2
        assert len({row["action_key"] for row in rows}) == 2
    print("CAPABILITY_GAP_IDENTITY_PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
