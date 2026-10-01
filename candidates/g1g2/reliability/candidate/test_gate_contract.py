"""Fresh gate code, memory-only state/lock adapters, and a stub evolution route."""

import ast
import builtins
from contextlib import nullcontext
import copy
import hashlib
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

from test_script_boundary import ScriptBoundaryTests, row


HERE = Path(__file__).resolve().parent
DEPENDENCIES = HERE.parent.parent / "fresh-dependencies/10_scripts"
GATE_PATH = DEPENDENCIES / "owner_attention_gate.py"
EVOLUTION_PATH = DEPENDENCIES / "evolution_sentinel.py"
GATE_SHA256 = "6eed70937611a1d873f12da6de2cfd13f364eae7fa8b1a809cba26dced01eb57"
EVOLUTION_SHA256 = "2c518b5b03696110088a2591276711f31240f818cac828928b191308aae5f8dd"
KEY = "dual_machine_flow:dual-machine-flow"
MEASUREMENTS = {}


class MemoryGate:
    def __init__(self, root, state=None, audit_failure=None):
        self.state = copy.deepcopy(state or {})
        self.audit_failure = audit_failure
        self.rows = []
        self.decisions = []
        self.unexpected = []
        self.evolution_calls = []
        self.lock_calls = []
        self.module = types.ModuleType("_offline_fresh_owner_gate")

        def forbid(*args, **kwargs):
            self.unexpected.append("non-stubbed external operation")
            raise AssertionError("no real database/filesystem/runtime access from gate")

        def evolution_forward(payload, gate, decision):
            self.evolution_calls.append((payload, gate, decision))
            return False

        def lock(fd, operation):
            if fd != 70:
                forbid()
            self.lock_calls.append(operation)

        stubs = {
            "os": types.SimpleNamespace(environ={"QF_ROOT": str(root)}, fsync=forbid,
                                        replace=forbid, scandir=forbid),
            "fcntl": types.SimpleNamespace(LOCK_EX=2, LOCK_UN=8, flock=lock),
            "sqlite3": types.SimpleNamespace(Error=RuntimeError, connect=forbid),
            "tempfile": types.SimpleNamespace(NamedTemporaryFile=forbid),
            "evolution_sentinel": types.SimpleNamespace(should_deliver=evolution_forward),
        }

        def safe_import(name, globals=None, locals=None, fromlist=(), level=0):
            if name in stubs:
                return stubs[name]
            if level or name not in {"argparse", "hashlib", "json", "re", "time", "datetime", "pathlib", "sys"}:
                forbid()
            return builtins.__import__(name, globals, locals, fromlist, level)

        self.module.__dict__["__builtins__"] = dict(vars(builtins), __import__=safe_import, open=forbid)
        source = GATE_PATH.read_bytes()
        if hashlib.sha256(source).hexdigest() != GATE_SHA256:
            raise AssertionError("fresh gate hash changed")
        exec(compile(ast.parse(source), str(GATE_PATH), "exec"), self.module.__dict__)
        self.module.now_iso = lambda: "2026-09-26T18:00:00+00:00"
        self.module.LOCK = types.SimpleNamespace(
            parent=types.SimpleNamespace(mkdir=lambda **kwargs: None),
            open=lambda *args: nullcontext(types.SimpleNamespace(fileno=lambda: 70)),
        )
        self.module._load_state = self.load_state
        self.module._append = self.append
        self.module._atomic_state = self.save_state

    def load_state(self):
        if self.audit_failure == "load":
            raise OSError("synthetic audit load failure")
        return copy.deepcopy(self.state)

    def append(self, record):
        if self.audit_failure == "append":
            raise OSError("synthetic audit append failure")
        self.rows.append(copy.deepcopy(record))

    def save_state(self, value):
        if self.audit_failure == "save":
            raise OSError("synthetic audit save failure")
        self.state = copy.deepcopy(value)

    def call(self, *args, decision=None):
        decision = {} if decision is None else decision
        with patch.dict(sys.modules, {self.module.__name__: self.module}):
            result = self.module.should_deliver(*args, decision=decision)
        self.decisions.append(copy.deepcopy(decision))
        if self.unexpected:
            raise AssertionError(self.unexpected)
        return result


class FreshGateContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        ScriptBoundaryTests.setUpClass()

    def setUp(self):
        self.flow = ScriptBoundaryTests(methodName="runTest")
        self.flow.setUp()
        self.addCleanup(self.flow.doCleanups)

    def compare_normal(self, state=None, audit_failure=None):
        baseline_gate = MemoryGate(self.flow.root, state, audit_failure)
        candidate_gate = MemoryGate(self.flow.root, state, audit_failure)
        original = self.flow.run_script("original", gate_callback=baseline_gate.call)
        candidate = self.flow.run_script(gate_callback=candidate_gate.call)
        self.assertEqual((candidate.code, candidate.stdout, candidate.stderr),
                         (original.code, original.stdout, original.stderr))
        self.assertEqual(candidate.calls, original.calls)
        self.assertEqual(candidate_gate.rows, baseline_gate.rows)
        self.assertEqual(candidate_gate.state, baseline_gate.state)
        self.assertEqual(candidate_gate.decisions, baseline_gate.decisions)
        self.assertEqual(candidate_gate.evolution_calls, [])
        self.assertEqual(candidate_gate.unexpected, [])
        return candidate, candidate_gate

    def test_fresh_gate_normal_internal_is_quiet_and_matches_original(self):
        result, gate = self.compare_normal()
        self.assertEqual((result.code, result.stdout, result.stderr), (0, "", ""))
        self.assertTrue(result.calls[0][1].startswith("WROTE /tmp/dual_machine_flow.txt lines "))
        self.assertEqual(gate.rows[0]["severity"], "NORMAL_INTERNAL")
        self.assertEqual(gate.rows[0]["reason"], "normal_projection_suppressed")
        self.assertEqual(gate.rows[0]["action"], "SUPPRESS")
        MEASUREMENTS["normal_internal"] = {"stdout_bytes": 0, "gate_calls": 1,
                                            "reason": gate.rows[0]["reason"],
                                            "memory_state_matches_original": True}

    def test_fresh_gate_remains_quiet_when_repaired_record_count_changes(self):
        gate = MemoryGate(self.flow.root)
        first = self.flow.run_script(gate_callback=gate.call)
        records = [row({"blob": "x" * 1_800_000, "task_id": "LONG" + str(i)}) for i in range(3)]
        self.flow.write("results.jsonl", b"".join(records))
        second = self.flow.run_script(gate_callback=gate.call)
        self.assertEqual(first.stdout + first.stderr + second.stdout + second.stderr, "")
        self.assertEqual(first.code + second.code, 0)
        self.assertEqual([entry["action"] for entry in gate.rows], ["SUPPRESS", "SUPPRESS"])
        self.assertEqual(gate.state["observations"][KEY]["observation_count"], 2)
        self.assertEqual(gate.evolution_calls, [])

    def test_fresh_gate_preserves_one_recovery_then_silence(self):
        for level, confirmed, recovery in (("ERROR", False, True), ("ATTENTION", False, True),
                                           ("TRANSIENT_DISCONNECT", True, True),
                                           ("TRANSIENT_DISCONNECT", False, False)):
            with self.subTest(level=level, confirmed=confirmed):
                state = {"observations": {KEY: {"severity": level, "fingerprint": "old",
                                                 "disconnect_confirmed": confirmed}}}
                first, gate = self.compare_normal(state)
                self.assertEqual(bool(first.stdout), recovery)
                self.assertEqual(gate.rows[0]["reason"], "recovery_to_normal" if recovery
                                 else "normal_projection_suppressed")
                second = self.flow.run_script(gate_callback=gate.call)
                self.assertEqual((second.code, second.stdout, second.stderr), (0, "", ""))
                self.assertEqual(gate.rows[-1]["action"], "SUPPRESS")
        MEASUREMENTS["recovery"] = "unchanged: one recovery for existing error/attention or confirmed disconnect"

    def test_fresh_gate_existing_audit_fail_open_is_not_redefined(self):
        for step in ("load", "append", "save"):
            with self.subTest(step=step):
                result, gate = self.compare_normal(audit_failure=step)
                self.assertEqual(result.code, 0)
                self.assertEqual(result.stdout, result.calls[0][1] + "\n")
                self.assertEqual(len(result.calls), 1)
                self.assertEqual(gate.decisions[-1]["reason"], "audit_failed")
        MEASUREMENTS["audit_fail_open"] = "preserved from fresh source; simulated only, no actual publication diagnosis"

    def test_tail_failure_does_not_mutate_gate_memory_state(self):
        gate = MemoryGate(self.flow.root)
        self.flow.write("results.jsonl", b'{"uncommitted":true}')
        result = self.flow.run_script(gate_callback=gate.call)
        self.flow.assert_failed(result, "tail:results.jsonl", "code=PARTIAL_APPEND")
        self.assertEqual((gate.state, gate.rows, gate.decisions, gate.evolution_calls), ({}, [], [], []))

    def test_shared_evolution_forwarding_remains_stubbed_and_unchanged(self):
        source = EVOLUTION_PATH.read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(), EVOLUTION_SHA256)
        constants = {node.targets[0].id: ast.literal_eval(node.value)
                     for node in ast.parse(source).body if isinstance(node, ast.Assign)
                     and isinstance(node.targets[0], ast.Name)
                     and node.targets[0].id in {"PREFIX", "SCHEMA", "JOB_NAME"}}
        gate = MemoryGate(self.flow.root)
        payload = {"schema_version": constants["SCHEMA"], "issues": []}
        decision = {}
        result = gate.call(constants["JOB_NAME"], constants["PREFIX"] + json.dumps(payload),
                           "evolution", decision=decision)
        self.assertFalse(result)
        self.assertEqual(len(gate.evolution_calls), 1)
        self.assertEqual(gate.evolution_calls[0][0], payload)
        self.assertIs(gate.evolution_calls[0][1], gate.module)
        self.assertIs(gate.evolution_calls[0][2], decision)
        self.assertEqual((gate.state, gate.rows), ({}, []))
        MEASUREMENTS["evolution"] = "forwarded only to in-memory stub; fresh sentinel was parsed, never executed"
