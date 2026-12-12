import json, subprocess, sys, tempfile, unittest, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "judge"))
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
            subprocess.run(["git", "-C", str(d), "add", "-A"], check=True)
            self.assertEqual(M.report(d)["unlisted"], ["b.md"])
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
        self.assertIn("judge/path_manifest.py", wf)
        self.assertIn("schedule:", wf)
        self.assertNotIn("contents: write", wf)

    def test_current_repository_is_fully_listed(self):
        r = M.report(ROOT, "judge/path_manifest.json")
        self.assertEqual((r["unlisted"], r["dangling"]), ([], []))


if __name__ == "__main__":
    unittest.main()
