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

    def test_module_loaded_by_class_name_is_referenced(self):
        # #1333: a paper config picks its strategy by class name, never by module stem.
        d = self.repo({"p/paper_strategy.py": "class QFFrozenPaper:\n    pass\n",
                       "p/paper_config.json": '{"strategy": "QFFrozenPaper"}\n',
                       "p/lonely.py": "class Lonely1:\n    pass\nclass Short:\n    pass\n",
                       "p/notes.md": "Short\n"}, ["p/"])
        self.assertEqual(M.report(d, "m.json")["unreferenced"], ["p/lonely.py"])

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


if __name__ == "__main__":
    unittest.main()
