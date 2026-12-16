import json, subprocess, sys, tempfile, unittest, datetime
from pathlib import Path

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
sys.path[:0] = [str(ROOT / "tools/repository_checks"), str(ROOT / "judge")]
import path_manifest as M


class PathManifestTest(unittest.TestCase):
    def repo(self, files, entries, review_by="2099-01-01"):
        d = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", str(d)], check=True)
        for name, text in files.items():
            (d / name).parent.mkdir(parents=True, exist_ok=True)
            (d / name).write_text(text)
        (d / "m.json").write_text(json.dumps(dict(review_by=review_by, entries=[dict(path=p) for p in entries])))
        subprocess.run(["git", "-C", str(d), "add", "-A"], check=True)
        return d

    def test_mapped_file_keeps_manifest_coverage_and_registered_consumer(self):
        path = "qf/execution/orphan.py"
        manifest_path = "tools/repository_checks/path_manifest.json"
        layout_path = "deploy/layout_map.json"
        d = self.repo({
            path: "pass\n",
            manifest_path: json.dumps({"review_by": "2099-01-01", "entries": [
                {"path": "executor/orphan.py", "consumer": "Hub service"},
                {"path": "deploy/"},
            ]}),
            layout_path: json.dumps({"schema": 1, "rules": [
                {"from": "executor/orphan.py", "to": path}
            ]}),
        }, [])
        result = M.report(d)
        self.assertEqual(result["dangling"], [])
        self.assertEqual(result["unreferenced"], [])
        self.assertEqual(result["unlisted"], ["m.json"])

    def test_projected_view_uses_committed_paths_without_an_index(self):
        layout = json.dumps({"schema": 1, "rules": [
            {"from": "executor/worker.py", "to": "qf/execution/worker.py"},
            {"from": "judge/path_manifest.json", "to": "tools/repository_checks/path_manifest.json"},
        ]})
        manifest = json.dumps({"review_by": "2099-01-01", "entries": [
            {"path": "executor/worker.py", "consumer": "Hub service"},
            {"path": "deploy/"}, {"path": "judge/"}, {"path": "m.json"},
        ]})
        d = self.repo({
            "qf/execution/worker.py": "pass\n",
            "tools/repository_checks/path_manifest.json": manifest,
            "deploy/layout_map.json": layout,
        }, [])
        subprocess.run(["git", "-C", str(d), "-c", "user.name=Test", "-c",
                        "user.email=test@example.invalid", "commit", "-qm", "physical layout"], check=True)
        view = d.parent / (d.name + "-view")
        subprocess.run(["git", "-C", str(d), "worktree", "add", "-q", "--detach",
                        "--no-checkout", str(view), "HEAD"], check=True)
        for name, raw in {"judge/path_manifest.json": manifest, "deploy/layout_map.json": layout}.items():
            target = view / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(raw)
        self.assertEqual(M.git(view, "ls-files"), "")
        result = M.report(view)
        self.assertEqual(result["files"], 4)
        self.assertEqual(result["unlisted"], [])
        self.assertEqual(result["dangling"], [])
        self.assertEqual(result["unreferenced"], [])

    def test_unlisted_and_dangling(self):
        d = self.repo({"a/x.py": "import y\n", "a/y.py": "", "b.md": ""}, ["a/", "gone/"])
        r = M.report(d, "m.json")
        self.assertEqual(r["unlisted"], ["b.md"])
        self.assertEqual(r["dangling"], ["gone/"])

    def test_unreferenced_module_and_expiry(self):
        d = self.repo({"a/x.py": "import y\n", "a/y.py": "", "a/orphan.py": ""}, ["a/"], review_by="2000-01-01")
        r = M.report(d, "m.json", today=datetime.date(2026, 12, 10))
        self.assertEqual(r["unreferenced"], ["a/orphan.py", "a/x.py"])
        self.assertTrue(r["expired"])

    def test_manifest_entry_is_not_a_reference(self):
        d = self.repo({"orphan.py": ""}, ["orphan.py"])
        r = M.report(d, "m.json")
        self.assertEqual(r["unreferenced"], ["orphan.py"])

    def test_registered_outside_consumer_is_not_a_lead(self):
        d = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-q", str(d)], check=True)
        (d / "cron_job.py").write_text("")
        (d / "m.json").write_text(json.dumps(dict(review_by="2099-01-01", entries=[
            dict(path="cron_job.py", consumer="Hub crontab")])))
        subprocess.run(["git", "-C", str(d), "add", "-A"], check=True)
        self.assertEqual(M.report(d, "m.json")["unreferenced"], [])

    def test_markdown_lists_leads_and_findings_flag(self):
        d = self.repo({"a/x.py": "", "b.md": ""}, ["a/"])
        r = M.report(d, "m.json")
        text = M.markdown(r)
        self.assertIn("`b.md`", text)
        self.assertIn("`a/x.py`", text)
        self.assertTrue(M.findings(r))
        clean = dict(r, unlisted=[], dangling=[], expired=False, unreferenced=[])
        self.assertFalse(M.findings(clean))

    def test_default_manifest_found_under_either_generation(self):
        for path in M.MANIFEST_PATHS:
            d = self.repo({"a/x.py": "", "b.md": ""}, ["a/"])
            (d / path).parent.mkdir(parents=True, exist_ok=True)
            (d / "m.json").rename(d / path)
            if path == M.MANIFEST_PATHS[1]:
                (d / "deploy").mkdir()
                (d / "deploy/layout_map.json").write_text(json.dumps({"schema": 1, "rules": [
                    {"from": "a/old.py", "to": "a/x.py"}
                ]}))
            subprocess.run(["git", "-C", str(d), "add", "-A"], check=True)
            reported = M.report(d)["unlisted"]
            self.assertEqual(reported, ["b.md"] if path == M.MANIFEST_PATHS[0] else ["b.md", "deploy/layout_map.json"])
        d = self.repo({"a/x.py": ""}, ["a/"])
        with self.assertRaises(RuntimeError):
            M.report(d)
        for path in M.MANIFEST_PATHS:
            (d / path).parent.mkdir(parents=True, exist_ok=True)
            (d / path).write_text((d / "m.json").read_text())
        with self.assertRaises(RuntimeError):
            M.report(d)

    def test_weekly_workflow_runs_the_check(self):
        wf = (ROOT / ".github/workflows/path-cleanup.yml").read_text()
        self.assertIn('checks=tools/repository_checks', wf)
        self.assertIn('|| checks=judge', wf)
        self.assertIn('$checks/path_manifest.py', wf)
        self.assertIn("schedule:", wf)
        self.assertNotIn("contents: write", wf)

    def test_current_repository_is_fully_listed(self):
        r = M.report(ROOT)
        self.assertEqual((r["unlisted"], r["dangling"]), ([], []))


class RegisteredBuildInputs(unittest.TestCase):
    def setUp(self):
        import lanes
        self.reader = lanes
        self.path = "deploy/group/rules.toml"
        self.hash = "1" * 40
        self.spec = {"lanes": {"deploy": {"types": [".txt"]}}, "retiring": {},
                     "build_inputs": {"deploy/group": {"rules.toml": ["rules.toml", self.hash]}}}

    def verify(self, files, rules=(), previous=None, mode="100644", oid=None):
        from unittest.mock import patch
        listing = (f"{mode} blob {oid or self.hash}\t{self.path}\0").encode()
        with patch.object(self.reader, "git", return_value=listing):
            return self.reader.verified_inputs("HEAD", self.spec, previous or self.spec,
                                               {self.path}, files, rules)

    def test_exact_file_does_not_open_an_extension(self):
        names = {self.path}
        checked = self.verify(names)
        self.assertEqual(self.reader.outside(names, self.spec, names), names)
        self.assertFalse(self.reader.outside(names, self.spec, names, checked))
        other = {"deploy/other/rules.toml", "deploy/other.patch"}
        self.assertEqual(self.reader.outside(other, self.spec, names, checked), other)

    def test_inputs_reject_changes_removal_extra_names_and_aliases(self):
        for names in [set(), {self.path, "deploy/group/other.txt"}]:
            with self.assertRaises(ValueError):
                self.verify(names)
        for kw in [{"mode": "100755"}, {"oid": "2" * 40}, {"previous": {"retiring": {}}},
                   {"rules": [{"from": "alternate", "to": self.path}]}]:
            with self.assertRaises(ValueError):
                self.verify({self.path}, **kw)


class ReshapeLayoutTest(unittest.TestCase):
    def test_new_tests_have_an_existing_production_module(self):
        import lanes
        names = {"qf/risk/a.py", "tests/unit/risk/test_a.py", "tests/integration/test_flow.py",
                 "tests/fixtures/test_z.py", "tests/unit/risk/test_missing.py"}
        self.assertEqual(set(lanes.unmatched(names)), {"tests/unit/risk/test_missing.py"})

    def test_retiring_lanes_cannot_grow(self):
        import lanes
        policy = {"lanes": {}, "root": [], "retiring": {"old": {"types": [".py"]}}}
        names = {"old/a.py", "old/b.py", "new/a.py"}
        self.assertEqual(lanes.outside(names, policy, {"old/a.py"}), {"old/b.py", "new/a.py"})

    def test_only_independent_tests_can_skip_the_matrix(self):
        import money_scope
        uncertain = (
            'def test_invalid(\n',
            'import importlib as loader\nloader.import_module("exe"+"cutor")',
            'from tests.helpers import balance',
            'from . import money_fixture',
            'import missing_plugin',
            'x = __import__\nx("run"+"time")',
            'getattr(self, "load")("run" + "time")',
            'from qf import risk',
            'target = "qf.ledger.positions"',
            'target = "qf/execution/order.py"',
            'def test_value(market_fixture): assert market_fixture',
            'async def test_value(order_fixture): pass',
        )
        with tempfile.TemporaryDirectory() as d:
            view = Path(d)
            (view / "tests").mkdir()
            path = "tests/test_alpha.py"
            def selected(source):
                (view / path).write_text(source)
                return money_scope.tests_in_scope({path}, [(view, {})], lambda *_: False)
            for body in uncertain:
                with self.subTest(body=body):
                    self.assertTrue(selected(body))
            self.assertFalse(selected("from math import sqrt\ndef test_root(): assert sqrt(4) == 2"))
            (view / "math.py").write_text("from qf import execution")
            self.assertTrue(selected("import math"))

    def test_unknown_projection_requires_the_matrix(self):
        import money_scope
        from unittest.mock import patch
        with patch.object(money_scope, "git", side_effect=OSError("missing tree")):
            self.assertTrue(money_scope.impacted("base", "head"))

    def test_reverse_fixture_reference_requires_full_matrix(self):
        import money_scope
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            (repo / "tests").mkdir()
            (repo / "tests/check.py").write_text("from tests import test_shared")
            (repo / "tests/test_shared.py").write_text("pass")
            self.assertTrue(money_scope.tests_in_scope(
                {"tests/test_shared.py"}, [(repo, {})], lambda root, path: False))

    def test_scope_keeps_unknown_tools_and_missing_readers(self):
        import money_scope
        from unittest.mock import patch
        for path in ("core/math.py", "tools/reader.py", "producer/feature.py", "qf/ops/x.py"):
            with patch.object(money_scope, "git", return_value=path.encode()):
                self.assertTrue(money_scope.impacted("base", "head"))
        with patch.object(money_scope, "git", return_value=b"docs/note.md"):
            self.assertFalse(money_scope.impacted("base", "head"))
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(money_scope.tests_in_scope(
                {"tests/test_missing.py"}, [(Path(d), {})], lambda root, path: False))


if __name__ == "__main__":
    unittest.main()
