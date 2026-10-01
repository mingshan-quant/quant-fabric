#!/usr/bin/env python3
"""Regression checks for the OOS parked-candidate execution slot."""

from __future__ import annotations

import importlib
import os
import tempfile
from pathlib import Path


def candidate(candidate_id: str, stage: str) -> dict:
    return {
        "candidate_id": candidate_id,
        "stage": stage,
        "candidate_stage": "oos_validation" if stage.startswith("OOS_") else "discovery",
        "dispatch_ready": stage == "DISCOVERY_READY",
        "loadable_contract": True,
        "semantic_lineage_sha256": f"semantic-{candidate_id}",
    }


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="qf-slot-test-") as raw_root:
        os.environ["QF_ROOT"] = raw_root
        root = Path(raw_root)
        (root / "14_ledgers").mkdir(parents=True)
        (root / "11_packages" / "strategy_family_candidates").mkdir(parents=True)

        governor = importlib.import_module("strategy_family_proposer")
        frontend = importlib.import_module("strategy_research_frontend")

        terminal = candidate("terminal-parent", "COLD_ARCHIVE_DISCOVERY_REJECT")
        parked = candidate("sealed-parent", "OOS_SEALED_WAIT_FOR_WINDOW")
        in_flight = candidate("running-child", "DISCOVERY_RUNNING")

        parked_state = {"candidates": [terminal, parked], "active_candidate": parked}
        memory = governor.build_failure_memory(
            parked_state,
            scheduler={},
            radar={},
            trial_state={"max_observed_window_end": "20260712"},
        )
        assert memory["all_current_candidates_terminal"] is False
        assert memory["all_current_candidates_terminal_or_parked"] is True
        assert memory["execution_slot_available"] is True
        assert memory["parked_candidate_count"] == 1
        assert memory["execution_blocking_candidate_count"] == 0
        assert frontend.open_candidate(parked_state) is None
        assert len(frontend.parked_candidates(parked_state)) == 1

        running_state = {
            "candidates": [terminal, parked, in_flight],
            "active_candidate": in_flight,
        }
        memory = governor.build_failure_memory(
            running_state,
            scheduler={},
            radar={},
            trial_state={"max_observed_window_end": "20260712"},
        )
        assert memory["execution_slot_available"] is False
        assert memory["execution_blocking_candidate_count"] == 1
        assert frontend.open_candidate(running_state)["candidate_id"] == "running-child"

    print("RESEARCH_SLOT_SEMANTICS_PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
