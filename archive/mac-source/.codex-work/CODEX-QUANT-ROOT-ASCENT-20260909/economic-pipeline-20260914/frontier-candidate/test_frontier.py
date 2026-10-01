"""Builder-only actual-function tests. No runtime imports, sockets or research."""
import ast
import copy
import hashlib
import io
import json
from pathlib import Path
import unittest

HERE = Path(__file__).resolve().parent
NAME = "v81_information_gain_controller.py"


def namespace(source, state):
    tree = ast.parse(source)
    names = {"canonical_json", "sha", "exhausted_frontier_observation", "_refresh_locked", "observer_candidate"}
    class State:
        def exists(self): return True
        def read_text(self, encoding): return json.dumps(state)
    writes = []
    def forbidden(*args, **kwargs):
        raise AssertionError("forbidden worker/model/dispatch/outcome/state path")
    def write(path, value):
        if path != "existing-latest-report": forbidden()
        writes.append(copy.deepcopy(value))
    ns = {"json": json, "hashlib": hashlib, "Path": Path,
          "STATE": State(), "LATEST_REPORT": "existing-latest-report",
          "now_iso": lambda: "test-observation-time", "write_json": write,
          "read_json": lambda *args: {}, "advance_after_fast_reject": lambda s, *a: s}
    for name in ("worker_ready", "build_precommit", "find_evidence", "append_event",
                 "fast_screen", "emit_fast_screen_evidence", "evaluate_worker_dispatch"):
        ns[name] = forbidden
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in {"ALLOWED_OPERATORS", "PROTOCOL", "HORIZONS", "CONTROLLER_VERSION"}:
                ns[name] = ast.literal_eval(node.value)
    nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "<captured-controller>", "exec"), ns)
    ns["refresh"] = ns["_refresh_locked"]
    return ns, writes


class FrontierTests(unittest.TestCase):
    def setUp(self):
        self.old = (HERE / "preimage" / NAME).read_text()
        self.new = (HERE / "candidate" / NAME).read_text()
        ns, _ = namespace(self.old, {})
        self.state = {"phase": "ORTHOGONAL_FRONTIER_EXHAUSTED",
                      "family_id": "unchanged-family", "updated_at": "old-time",
                      "family_trials": [{"operator_id": op["operator_id"], "outcome": "REJECT", "task_id": str(i)}
                                        for i, op in enumerate(ns["ALLOWED_OPERATORS"])],
                      "old_outcomes": ["immutable"]}
        self.original = copy.deepcopy(self.state)
        self.ns, self.writes = namespace(self.new, self.state)

    def refresh(self):
        result = self.ns["_refresh_locked"]()
        self.assertIsNone(result["candidate"])
        self.assertEqual(result["state"], self.original)
        self.assertEqual(self.state, self.original)
        self.assertEqual(len(self.writes), 1)
        return result

    def extra(self):
        operator = dict(self.ns["ALLOWED_OPERATORS"][0], operator_id="new-reviewed-id")
        self.ns["ALLOWED_OPERATORS"] = (*self.ns["ALLOWED_OPERATORS"], operator)

    def test_current_three_remain_exhausted(self):
        result = self.refresh()
        self.assertEqual(result["status"], "ORTHOGONAL_FRONTIER_EXHAUSTED")
        obs = result["frontier_observation"]
        self.assertEqual(len(obs["attempted_operator_ids"]), 3)
        self.assertEqual(obs["remaining_operator_ids"], [])
        self.assertEqual(len(obs["reviewed_scope_sha256"]), 64)

    def test_new_operator_observed_without_execution(self):
        self.extra()
        result = self.refresh()
        self.assertEqual(result["status"], "REVIEWED_FRONTIER_CHANGE_REQUIRES_GOVERNANCE")
        obs = result["frontier_observation"]
        self.assertEqual(obs["remaining_operator_ids"], ["new-reviewed-id"])
        self.assertEqual(obs["governance_consumer"], "cloud-hub-01 / Hermes Agent")
        self.assertFalse(obs["admission_authorized"])
        self.assertFalse(obs["automatic_reopen"])
        self.assertEqual(obs["independent_information_gain_increment"], 0)

    def test_renamed_operator_does_not_admit_or_gain(self):
        self.ns["ALLOWED_OPERATORS"][0]["operator_id"] = "renamed-only"
        result = self.refresh()
        self.assertEqual(result["frontier_observation"]["independent_information_gain_increment"], 0)
        self.assertEqual(result["frontier_observation"]["remaining_operator_ids"], ["renamed-only"])
        self.assertIsNone(self.ns["observer_candidate"]())

    def test_chaff_order_and_wall_clock_are_stable(self):
        before = self.ns["exhausted_frontier_observation"](self.state)
        self.ns["ALLOWED_OPERATORS"] = tuple(dict(reversed(list(item.items())))
                                              for item in reversed(self.ns["ALLOWED_OPERATORS"]))
        self.ns["HORIZONS"] = tuple(reversed(self.ns["HORIZONS"]))
        other = copy.deepcopy(self.state)
        other.update(updated_at="new-time", unrelated_generated_counter=987)
        other["family_trials"].reverse()
        after = self.ns["exhausted_frontier_observation"](other)
        self.assertEqual(before, after)

    def test_definition_protocol_horizon_are_bound_not_permissions(self):
        before = self.ns["exhausted_frontier_observation"](self.state)["reviewed_scope_sha256"]
        for field in ("protocol", "horizon", "definition"):
            ns, _ = namespace(self.new, self.state)
            if field == "protocol": ns["PROTOCOL"] += "-successor"
            elif field == "horizon": ns["HORIZONS"] += (24,)
            else: ns["ALLOWED_OPERATORS"][0]["trigger"] += " and revised_condition"
            obs = ns["exhausted_frontier_observation"](self.state)
            self.assertNotEqual(before, obs["reviewed_scope_sha256"])
            self.assertFalse(obs["admission_authorized"])
            self.assertEqual(obs["remaining_operator_ids"], [])

    def test_restart_replay_same_observation(self):
        self.extra()
        first = self.ns["_refresh_locked"]()
        other, _ = namespace(self.new, self.state)
        other["ALLOWED_OPERATORS"] = copy.deepcopy(self.ns["ALLOWED_OPERATORS"])
        other["now_iso"] = lambda: "later-time"
        second = other["_refresh_locked"]()
        self.assertEqual(first["frontier_observation"], second["frontier_observation"])
        self.assertEqual(first["state"], second["state"])

    def test_invalid_definitions_fail_closed(self):
        base = self.ns["ALLOWED_OPERATORS"]
        mutations = [None, [], [None], [dict(base[0]), dict(base[0])],
                     [dict(base[0], trigger="")], [dict(base[0], trigger=123)],
                     [dict(base[0], extra_unknown_semantics=True)],
                     [dict(base[0], operator_id=" padded ")],
                     [dict(base[0], trigger="x" * 4097)], [base[0]] * 129]
        for value in mutations:
            with self.subTest(value_type=type(value).__name__):
                ns, writes = namespace(self.new, self.state)
                ns["ALLOWED_OPERATORS"] = value
                report = ns["_refresh_locked"]()
                self.assertEqual(report["status"], "ERROR_REVIEWED_FRONTIER_CONTRACT")
                self.assertIsNone(report["candidate"])
                self.assertEqual(report["state"], self.original)
                self.assertEqual(len(writes), 1)

    def test_invalid_horizons_protocol_history_fail_closed(self):
        for field, value in [("HORIZONS", (1, 1)), ("HORIZONS", (True,)),
                             ("HORIZONS", (0,)), ("HORIZONS", "1"),
                             ("PROTOCOL", None), ("PROTOCOL", "")]:
            with self.subTest(field=field, value=value):
                ns, _ = namespace(self.new, self.state)
                ns[field] = value
                self.assertEqual(ns["_refresh_locked"]()["status"], "ERROR_REVIEWED_FRONTIER_CONTRACT")
        for trials in [None, {}, [None], [{}], [{"operator_id": ""}]]:
            state = dict(self.state, family_trials=trials)
            ns, _ = namespace(self.new, state)
            self.assertEqual(ns["_refresh_locked"]()["status"], "ERROR_REVIEWED_FRONTIER_CONTRACT")

    def test_other_terminal_behavior_unchanged(self):
        for phase in ["HYPOTHESIS_FAILED", "ABSTAIN_DATA_REQUIREMENT", "FAST_SCREEN_REJECT",
                      "FAST_SCREEN_ELIGIBLE_FOR_FREQTRADE", "ESCROW_INTEGRITY_FAILURE"]:
            state = dict(self.state, phase=phase)
            old, ow = namespace(self.old, state)
            new, nw = namespace(self.new, state)
            self.assertEqual(old["_refresh_locked"](), new["_refresh_locked"]())
            self.assertEqual(ow, nw)

    def test_only_terminal_branch_and_one_helper_changed(self):
        old = ast.parse(self.old)
        new = ast.parse(self.new)
        without = lambda t: [ast.dump(n) for n in t.body if not (
            isinstance(n, ast.FunctionDef) and n.name in {"_refresh_locked", "exhausted_frontier_observation"})]
        self.assertEqual(without(old), without(new))
        function = lambda t: next(n for n in t.body if isinstance(n, ast.FunctionDef) and n.name == "_refresh_locked")
        a, b = function(old), function(new)
        target = next(n for n in b.body if isinstance(n, ast.If) and
                      isinstance(n.test, ast.Compare) and ast.unparse(n.test) == "state.get('phase') in terminal")
        self.assertEqual(len(target.body), 4)
        del target.body[1]
        self.assertEqual(ast.dump(a), ast.dump(b))

    def test_functional_restore_exact_preimage(self):
        import tempfile
        original_bytes = (HERE / "preimage" / NAME).read_bytes()
        with tempfile.TemporaryDirectory() as folder:
            installed = Path(folder) / NAME
            installed.write_bytes((HERE / "candidate" / NAME).read_bytes())
            deployed, _ = namespace(installed.read_text(), self.state)
            extra = dict(deployed["ALLOWED_OPERATORS"][0], operator_id="new-reviewed-id")
            deployed["ALLOWED_OPERATORS"] += (extra,)
            self.assertEqual(deployed["_refresh_locked"]()["status"], "REVIEWED_FRONTIER_CHANGE_REQUIRES_GOVERNANCE")
            installed.write_bytes(original_bytes)
            self.assertEqual(installed.read_bytes(), original_bytes)
            restored, _ = namespace(installed.read_text(), self.state)
            restored["ALLOWED_OPERATORS"] += (extra,)
            self.assertEqual(restored["_refresh_locked"]()["status"], "ORTHOGONAL_FRONTIER_EXHAUSTED")
            self.assertNotIn("frontier_observation", restored["_refresh_locked"]())
            self.assertEqual(self.state, self.original)


if __name__ == "__main__":
    import sys
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(FrontierTests))
    receipt = {"scope": "Builder-only isolated actual AST behavior; no formal acceptance",
               "tests": result.testsRun, "passed": result.wasSuccessful(),
               "failures": len(result.failures), "errors": len(result.errors),
               "output": output.getvalue(), "production_writes": 0, "economic_executions": 0,
               "model_calls": 0, "worker_calls": 0,
               "candidate_sha256": hashlib.sha256((HERE / "candidate" / NAME).read_bytes()).hexdigest(),
               "test_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    path = HERE / (sys.argv[1] if len(sys.argv) > 1 else "tests.json")
    with path.open("x") as stream: json.dump(receipt, stream, indent=2)
    print(output.getvalue())
    raise SystemExit(not result.wasSuccessful())
