import json, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
sys.path[:0] = [str(ROOT / "tools/repository_checks"), str(ROOT / "judge")]
import baseline_gate as G


REPO_MANIFEST = next(ROOT / path for path in G.MANIFEST_PATHS if (ROOT / path).is_file())


def claim(**over):
    c = {"schema": "qf.baseline-claim.v0", "module": "g/x.py", "kind": "improvement",
         "baseline": {"source": "best known", "metrics": {"net_return_after_costs": 0.01, "max_drawdown": 0.1}},
         "candidate": {"metrics": {"net_return_after_costs": 0.02, "max_drawdown": 0.09}},
         "pass_line": {"min_net_gain": 0.005},
         "data": {"method": "replay", "costs": {"fees": True, "funding": True, "slippage": True}},
         "evidence": "abc:out.json"}
    c.update(over)
    return c


class BaselineGateTest(unittest.TestCase):
    def setUp(self):
        repo = tempfile.TemporaryDirectory()
        self.addCleanup(repo.cleanup)
        self.d = Path(repo.name)
        self.run_git("init", "-q")
        self.run_git("config", "user.email", "t@t")
        self.run_git("config", "user.name", "t")
        self.write("judge/path_manifest.json", json.dumps({"entries": [
            {"path": "g/", "baseline": True}, {"path": "docs/"}]}))
        self.write("g/x.py", "a = 1\n")
        self.write("docs/a.md", "x\n")
        self.base = self.commit()

    def run_git(self, *args):
        return subprocess.run(["git", "-C", str(self.d), *args], check=True, capture_output=True, text=True).stdout.strip()

    def write(self, name, text):
        (self.d / name).parent.mkdir(parents=True, exist_ok=True)
        (self.d / name).write_text(text)

    def commit(self):
        self.run_git("add", "-A")
        self.run_git("commit", "-qm", "c")
        return self.run_git("rev-parse", "HEAD")

    def gate(self):
        return G.gate(self.d, self.base, self.commit())

    def use_repository_guards(self):
        self.run_git("rm", "judge/path_manifest.json")
        self.run_git("config", "core.quotePath", "true")
        self.write("tools/repository_checks/path_manifest.json", REPO_MANIFEST.read_text())
        self.write("deploy/layout_map.json", (ROOT / "deploy/layout_map.json").read_text())
        self.base = self.commit()

    def test_f18_non_ascii_risk_path_needs_claim(self):
        self.use_repository_guards()
        path = "qf/risk/测试.py"
        self.write(path, "pass\n")
        result = self.gate()
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["guarded_changes"], [path])
        self.assertIn("without a claim", result["error"])

        proof = "tools/repository_checks/baselines/测试.json"
        self.write(proof, json.dumps(claim(module=path)))
        result = self.gate()
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["claims"], {proof: []})

    def test_f18_string_costs_and_boolean_returns_are_rejected(self):
        self.use_repository_guards()
        path = "qf/risk/new.py"
        self.write(path, "pass\n")
        proof = "tools/repository_checks/baselines/x.json"
        c = claim(module=path, pass_line={})
        c["data"]["costs"] = dict.fromkeys(G.COSTS, "false")
        for side, value in (("baseline", False), ("candidate", True)):
            c[side]["metrics"] = {"net_return_after_costs": value, "max_drawdown": 0}
        self.write(proof, json.dumps(c))
        result = self.gate()
        self.assertFalse(result["ok"], result)
        self.assertIn("costs not included: fees, funding, slippage", result["claims"][proof])
        self.assertTrue(any("b_ret" in error and "c_ret" in error for error in result["claims"][proof]))

        c["data"]["costs"] = dict.fromkeys(G.COSTS, True)
        c["baseline"]["metrics"]["net_return_after_costs"] = 0
        c["candidate"]["metrics"]["net_return_after_costs"] = 1
        self.write(proof, json.dumps(c))
        self.assertTrue(self.gate()["ok"])

    def test_control_characters_in_git_paths_survive_add_and_delete(self):
        paths = ['g/a\nb.py', 'g/c\rd.py', 'g/e\tf.py', 'g/x"y.py', 'g/u\\v.py']
        for path in paths:
            self.write(path, "pass\n")
        self.write("docs/note\ng/fake.py", "text\n")
        proof = "judge/baselines/line\nbreak.json"
        self.write(proof, json.dumps(claim()))
        head = self.commit()
        result = G.gate(self.d, self.base, head)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["guarded_changes"], sorted(paths))
        self.assertEqual(result["claims"], {proof: []})
        self.base = head
        self.run_git("rm", "--", *paths, proof)
        result = self.gate()
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["guarded_changes"], sorted(paths))
        self.assertIn("without a claim", result["error"])

    def test_relocated_base_uses_only_its_approved_map(self):
        self.run_git("rm", "judge/path_manifest.json", "g/x.py")
        self.write("tools/repository_checks/path_manifest.json", json.dumps({
            "entries": [{"path": "g/", "baseline": True}, {"path": "docs/"}]}))
        map_path = "deploy/layout_map.json"
        self.write(map_path, json.dumps({"schema": 1, "rules": [{
            "from": "g/x.py", "to": "qf/execution/x.py"}]}))
        self.write("qf/execution/x.py", "a = 1\n")
        self.base = self.commit()
        self.write(map_path, json.dumps({"schema": 1, "rules": [{
            "from": "docs/x.py", "to": "qf/execution/x.py"}]}))
        self.write("qf/execution/x.py", "a = 2\n")
        result = self.gate()
        self.assertFalse(result["ok"])
        self.assertEqual(result["guarded_changes"], ["qf/execution/x.py"])

    def test_relocated_guard_covers_new_files_even_if_head_removes_it(self):
        self.run_git("rm", "judge/path_manifest.json", "g/x.py")
        manifest_path = "tools/repository_checks/path_manifest.json"
        manifest = {"entries": [{"path": "g/", "baseline": True}, {"path": "docs/"}],
                    "physical_baseline_prefixes": ["qf/execution/", "qf/research/", "deploy/freqtrade/"]}
        self.write(manifest_path, json.dumps(manifest))
        self.write("deploy/layout_map.json", json.dumps({"schema": 1, "rules": [
            {"from": "g/x.py", "to": "qf/execution/x.py"}]}))
        self.write("qf/execution/x.py", "a = 1\n")
        self.base = self.commit()

        self.write("docs/new.md", "new documentation\n")
        self.assertTrue(self.gate()["ok"])

        manifest["physical_baseline_prefixes"] = []
        self.write(manifest_path, json.dumps(manifest))
        protected = ["deploy/freqtrade/new_patch.py", "qf/execution/new_money_path.py",
                     "qf/research/new_research.py"]
        for path in protected:
            self.write(path, "pass\n")
        result = self.gate()
        self.assertFalse(result["ok"], result)
        self.assertEqual(result["guarded_changes"], protected)
        self.assertIn("without a claim", result["error"])

        test_path = "tests/execution/test_new.py"
        self.write(test_path, "def test_new():\n    assert True\n")
        self.write("tools/repository_checks/baselines/x.json", json.dumps(
            claim(kind="fix", tests=[test_path], evidence="replay:old-fail-new-pass")))
        result = self.gate()
        self.assertTrue(result["ok"], result)

    def test_fix_claim_accepts_changed_nested_tests_only(self):
        for path in ("tests/execution/test_new.py", "tests/tools/test_new.py"):
            with self.subTest(path=path):
                fixed = claim(kind="fix", tests=[path], evidence="replay:old-fail-new-pass")
                self.assertEqual(G.check_claim(fixed, changed=(path,)), [])
                self.assertTrue(G.check_claim(fixed, changed=()))
        traversal = "tests/../tools/test_new.py"
        fixed = claim(kind="fix", tests=[traversal], evidence="replay:old-fail-new-pass")
        self.assertTrue(G.check_claim(fixed, changed=(traversal,)))

    def test_unguarded_change_passes(self):
        self.write("docs/a.md", "y\n")
        self.assertTrue(self.gate()["ok"])

    def test_guarded_change_without_claim_fails(self):
        self.write("g/x.py", "a = 2\n")
        r = self.gate()
        self.assertFalse(r["ok"])
        self.assertIn("without a claim", r["error"])

    def test_claim_that_beats_baseline_passes(self):
        self.write("g/x.py", "a = 2\n")
        self.write("judge/baselines/x.json", json.dumps(claim()))
        self.assertTrue(self.gate()["ok"])

    def test_gain_that_overflows_on_subtraction_is_refused(self):
        # finite inputs whose difference is not finite must not pass the gate
        claim_big = claim(baseline={'source': 'best known', 'metrics': {'net_return_after_costs': -1e308, 'max_drawdown': 0.1}},
                          candidate={'metrics': {'net_return_after_costs': 1e308, 'max_drawdown': 0.1}})
        errs = G.check_claim(claim_big)
        self.assertIn('net gain overflows to non-finite', errs)

    def test_fix_tests_must_be_python_test_files(self):
        # a README under tests/ is not a regression test and must not pass as one
        c = claim(kind="fix", tests=["tests/README.md"], evidence="x:y")
        errs = G.check_claim(c, changed=("tests/README.md",))
        self.assertTrue(any("fix tests must be test files" in e for e in errs), errs)

    def test_unknown_caller_is_not_registered_as_consumer(self):
        # built at runtime so the test file itself does not count as a reference to the module
        target = 'runtime/hub/' + 'model_actual_usage' + '_reconciler' + '.py'
        m = json.loads(REPO_MANIFEST.read_text())
        hit = [e for e in m['entries'] if e['path'] == target]
        self.assertEqual(len(hit), 1)
        self.assertFalse(hit[0].get('consumer'), 'unconfirmed caller must not count as a consumer')

    def test_copying_the_baseline_fails(self):
        self.write("g/x.py", "a = 2\n")
        same = {"metrics": {"net_return_after_costs": 0.01, "max_drawdown": 0.1}}
        self.write("judge/baselines/x.json", json.dumps(claim(candidate=same, pass_line={})))
        r = self.gate()
        self.assertFalse(r["ok"])

    def test_gain_below_pass_line_or_worse_drawdown_fails(self):
        self.write("g/x.py", "a = 2\n")
        weak = {"metrics": {"net_return_after_costs": 0.012, "max_drawdown": 0.2}}
        self.write("judge/baselines/x.json", json.dumps(claim(candidate=weak)))
        errs = self.gate()["claims"]["judge/baselines/x.json"]
        self.assertEqual(len(errs), 2)

    def test_non_finite_metrics_or_negative_pass_line_fail(self):
        for side, key, val in (("candidate", "max_drawdown", "NaN"), ("candidate", "net_return_after_costs", "Infinity"),
                               ("baseline", "net_return_after_costs", "-inf")):
            c = claim()
            c[side]["metrics"][key] = val
            self.assertTrue(any("non-finite" in e for e in G.check_claim(c)), (side, key))
        self.assertTrue(G.check_claim(claim(pass_line={"min_net_gain": "nan"})))
        self.assertTrue(G.check_claim(claim(pass_line={"min_net_gain": -1})))

    def test_missing_costs_fails(self):
        self.write("g/x.py", "a = 2\n")
        self.write("judge/baselines/x.json", json.dumps(claim(data={"method": "backtest", "costs": {"fees": True}})))
        errs = self.gate()["claims"]["judge/baselines/x.json"]
        self.assertTrue(any("funding" in e and "slippage" in e for e in errs))

    def test_each_cost_requires_json_true(self):
        for key in G.COSTS:
            for value in (False, "false", "true", 1, 1.0, None, [True], {"value": True}):
                with self.subTest(key=key, value=value):
                    c = claim()
                    c["data"]["costs"][key] = value
                    self.assertIn("costs not included: " + key, G.check_claim(c))

    def test_each_metric_and_pass_line_requires_finite_json_number(self):
        for value in (False, True, "0.01", None, [], {}, float("inf"), float("nan"), 10**400):
            for key, side, metric in (
                ("b_ret", "baseline", "net_return_after_costs"),
                ("c_ret", "candidate", "net_return_after_costs"),
                ("b_dd", "baseline", "max_drawdown"),
                ("c_dd", "candidate", "max_drawdown"),
                ("need", "pass_line", "min_net_gain"),
            ):
                with self.subTest(key=key, value=value):
                    c = claim()
                    target = c[side] if side == "pass_line" else c[side]["metrics"]
                    target[metric] = value
                    self.assertTrue(any(key in error for error in G.check_claim(c)))

    def test_malformed_cost_or_pass_line_container_is_rejected(self):
        for value in (None, False, 0, "", "true", [], [True]):
            with self.subTest(value=value):
                self.assertTrue(G.check_claim(claim(pass_line=value)))
                self.assertTrue(G.check_claim(claim(data={"method": "replay", "costs": value})))
        c = claim()
        del c["pass_line"]
        self.assertEqual(G.check_claim(c), [])

    def test_malformed_claim_sections_return_errors(self):
        for c in ([], claim(data=True), claim(baseline=None), claim(candidate="1")):
            with self.subTest(c=c):
                self.assertTrue(G.check_claim(c))

    def test_equivalence_needs_evidence_only(self):
        self.run_git("mv", "g/x.py", "g/y.py")
        self.write("judge/baselines/move.json", json.dumps({"schema": "qf.baseline-claim.v0", "kind": "equivalence",
                                                            "data": {"method": "replay"}, "evidence": "abc:diff.txt"}))
        self.assertTrue(self.gate()["ok"])

    def test_fix_claim_format_accepts_a_listed_test_in_the_diff(self):
        self.write("g/x.py", "a = 2\n")
        self.write("tests/test_x.py", "assert True\n")
        fix = {"schema": "qf.baseline-claim.v0", "kind": "fix", "tests": ["tests/test_x.py"],
               "evidence": "fails on base: wrong terminal state"}
        self.write("judge/baselines/fix.json", json.dumps(fix))
        result = self.gate()
        self.assertTrue(result["ok"])
        self.assertEqual(result["verifies"], "paths_and_claim_format_only")

    def test_fix_without_tests_or_with_tests_outside_the_diff_fails(self):
        self.write("g/x.py", "a = 2\n")
        fix = {"schema": "qf.baseline-claim.v0", "kind": "fix", "evidence": "e"}
        self.write("judge/baselines/fix.json", json.dumps(fix))
        self.assertFalse(self.gate()["ok"])
        fix["tests"] = ["tests/test_untouched.py"]
        self.write("judge/baselines/fix.json", json.dumps(fix))
        errs = self.gate()["claims"]["judge/baselines/fix.json"]
        self.assertTrue(any("changed in this PR" in e for e in errs))

    def test_deleted_test_cannot_support_a_fix(self):
        test = "tests/test_old.py"
        self.write(test, "def test_old(): pass\n")
        self.base = self.commit()
        self.run_git("rm", test)
        self.write("g/x.py", "a = 2\n")
        self.write("judge/baselines/fix.json", json.dumps(claim(kind="fix", tests=[test])))
        result = self.gate()
        self.assertFalse(result["ok"], result)
        self.assertIn(test, result["claims"]["judge/baselines/fix.json"][0])

    def test_move_out_of_guarded_path_needs_claim(self):
        (self.d / "docs").mkdir(exist_ok=True)
        self.run_git("mv", "g/x.py", "docs/x.py")
        r = self.gate()
        self.assertFalse(r["ok"])
        self.assertEqual(r["guarded_changes"], ["g/x.py"])

    def test_removing_the_guard_in_the_same_pr_does_not_lift_it(self):
        self.write("g/x.py", "a = 2\n")
        self.write("judge/path_manifest.json", json.dumps({"entries": [{"path": "g/"}, {"path": "docs/"}]}))
        self.assertFalse(self.gate()["ok"])

    def test_manifest_and_claim_at_the_new_checks_path(self):
        self.run_git("mv", "judge", "tools_tmp")
        (self.d / "tools/repository_checks").mkdir(parents=True)
        self.run_git("mv", "tools_tmp/path_manifest.json", "tools/repository_checks/path_manifest.json")
        self.write("deploy/layout_map.json", json.dumps({"schema": 1, "rules": [{
            "from": "docs/old.md", "to": "docs/new.md"}]}))
        self.base = self.commit()
        self.write("g/x.py", "a = 2\n")
        self.assertFalse(self.gate()["ok"])
        self.write("tools/repository_checks/baselines/x.json", json.dumps(claim()))
        r = self.gate()
        self.assertTrue(r["ok"], r)
        self.assertIn("tools/repository_checks/baselines/x.json", r["claims"])

    def test_moving_the_manifest_keeps_the_guard(self):
        (self.d / "tools/repository_checks").mkdir(parents=True)
        self.run_git("mv", "judge/path_manifest.json", "tools/repository_checks/path_manifest.json")
        self.write("g/x.py", "a = 2\n")
        self.assertFalse(self.gate()["ok"])

    def test_no_manifest_at_base_or_head_fails_closed(self):
        self.run_git("rm", "-q", "judge/path_manifest.json")
        self.base = self.commit()
        self.write("docs/a.md", "y\n")
        r = self.gate()
        self.assertFalse(r["ok"])
        self.assertIn("path manifest not found", r["error"])

    def test_workflow_runs_gate_read_only(self):
        wf = (ROOT / ".github/workflows/baseline-gate.yml").read_text()
        self.assertIn("judge/baseline_gate.py", wf)
        self.assertIn("pull_request", wf)
        self.assertNotIn("write", wf)
        self.assertIn("$BASE:judge/baseline_gate.py", wf)
        self.assertIn("$BASE:tools/repository_checks/baseline_gate.py", wf)

    def test_manifest_guards_money_and_pipeline_paths(self):
        m = json.loads(REPO_MANIFEST.read_text())
        self.assertTrue({"executor/", "runtime/hub/", "producer/", "core/", "deploy/freqtrade/"} <= set(G.guarded_prefixes(m)))
        for name in ("LICENSE.txt", "project.patch", "pyproject.toml", "requirements.txt"):
            self.assertTrue(G.is_guarded("deploy/freqtrade/" + name, G.guarded_prefixes(m, physical=True)))


if __name__ == "__main__":
    unittest.main()
