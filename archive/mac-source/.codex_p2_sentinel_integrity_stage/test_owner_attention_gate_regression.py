#!/usr/bin/env python3
"""Isolated regression tests for the sentinel's existing owner-attention gate."""

from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path


GATE_PATH = Path("/opt/quant-fabric/10_scripts/owner_attention_gate.py")


def load_gate(temp_root: Path):
    old_root = os.environ.get("QF_ROOT")
    os.environ["QF_ROOT"] = str(temp_root)
    try:
        spec = importlib.util.spec_from_file_location("p2_owner_attention_gate", GATE_PATH)
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(module)
        return module
    finally:
        if old_root is None:
            os.environ.pop("QF_ROOT", None)
        else:
            os.environ["QF_ROOT"] = old_root


class OwnerAttentionGateRegressionTests(unittest.TestCase):
    def test_normal_wait_and_dual_machine_noise_are_suppressed(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            gate = load_gate(Path(temp))
            normal = (
                "AUTONOMY_READ_ONLY_ALERT mode=LOW_COST_WAIT "
                "runtime_condition=RUNTIME_HEALTHY "
                "research_supply_state=HEALTHY_EVIDENCE_WAIT"
            )
            self.assertFalse(gate.should_deliver("worker-sleep-sentinel", normal, "autonomy"))
            self.assertFalse(
                gate.should_deliver(
                    "dual-machine-flow",
                    "WROTE /tmp/dual_machine_flow.txt lines 44",
                    "dual_machine_flow",
                )
            )
            self.assertFalse(
                gate.should_deliver(
                    "dual-machine-flow",
                    "WROTE /tmp/dual_machine_flow.txt lines 45",
                    "dual_machine_flow",
                )
            )

    def test_error_recovery_error_cycle_stays_visible(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            gate = load_gate(Path(temp))
            error = "AUTONOMY_READ_ONLY_ALERT ERROR worker offline"
            normal = "AUTONOMY_READ_ONLY_ALERT mode=LOW_COST_WAIT runtime_condition=RUNTIME_HEALTHY"
            self.assertTrue(gate.should_deliver("worker-sleep-sentinel", error, "autonomy"))
            self.assertFalse(gate.should_deliver("worker-sleep-sentinel", error, "autonomy"))
            self.assertTrue(gate.should_deliver("worker-sleep-sentinel", normal, "autonomy"))
            self.assertTrue(gate.should_deliver("worker-sleep-sentinel", error, "autonomy"))

    def test_explicit_research_supply_attention_is_visible(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            gate = load_gate(Path(temp))
            self.assertTrue(
                gate.should_deliver(
                    "worker-sleep-sentinel",
                    "AUTONOMY_READ_ONLY_ALERT RESEARCH_SUPPLY_ATTENTION=TRUE",
                    "autonomy",
                )
            )


if __name__ == "__main__":
    unittest.main()
