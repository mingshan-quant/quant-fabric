"""Delivery metrics from Git (#1240 DORA row): counts, lead time sources and the revert lower bound."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "tools" / "delivery_metrics.py").is_file())
sys.path.insert(0, str(_ROOT / "tools"))
import delivery_metrics as M  # noqa: E402


def commit(sha, at, subject, body="", merge=False, first=None):
    return dict(sha=sha, merge=merge, committed=at, subject=subject, body=body, first_brought_in=first)


class Pure(unittest.TestCase):
    def test_counts_lead_time_and_reverts(self):
        commits = [
            commit("a" * 40, "2026-12-01T00:00:00+00:00", "before the window (#1)"),
            commit("b" * 40, "2026-12-02T00:00:00+00:00", "squash with a pull (#2)"),
            commit("c" * 40, "2026-12-02T06:00:00+00:00", "Merge branch x", merge=True, first="2026-12-01T18:00:00+00:00"),
            commit("d" * 40, "2026-12-03T00:00:00+00:00", "squash without a pull (#4)"),
            commit("e" * 40, "2026-12-03T12:00:00+00:00", "Revert", body="This reverts commit bbbbbbbb."),
        ]
        pulls = [dict(number=2, created_at="2026-12-01T20:00:00Z", merged_at="2026-12-02T00:00:00Z"), dict(number="x")]
        out = M.metrics(commits, "2026-12-02T00:00:00+00:00", "2026-12-04T00:00:00+00:00", pulls)
        self.assertEqual(out["deployments"]["count"], 4)
        self.assertEqual(out["deployments"]["per_day"], 2.0)
        self.assertEqual(out["lead_time"], dict(median_hours=8.0, samples=2, unknown=2))
        self.assertEqual(out["change_failure"]["reverted"], 1)
        self.assertEqual(out["change_failure"]["rate"], 0.25)
        self.assertEqual(out["time_to_restore"], dict(median_hours=36.0, samples=1))
        self.assertEqual(out["pulls_supplied"], 1)

    def test_ambiguous_revert_target_is_not_counted(self):
        commits = [commit("ab" + "1" * 38, "2026-12-02T00:00:00Z", "x"), commit("ab" + "2" * 38, "2026-12-02T01:00:00Z", "y"),
                   commit("f" * 40, "2026-12-02T02:00:00Z", "Revert", body="This reverts commit ab.")]
        out = M.metrics(commits, "2026-12-01T00:00:00Z", "2026-12-03T00:00:00Z")
        self.assertEqual(out["change_failure"]["reverted"], 0)

    def test_empty_window_and_bad_input(self):
        out = M.metrics([], "2026-12-01T00:00:00Z", "2026-12-02T00:00:00Z")
        self.assertIsNone(out["change_failure"]["rate"])
        self.assertIsNone(out["lead_time"]["median_hours"])
        for start, end in (("2026-12-02T00:00:00Z", "2026-12-01T00:00:00Z"), ("2026-12-01T00:00:00", "2026-12-02T00:00:00Z")):
            with self.assertRaises(ValueError):
                M.metrics([], start, end)


@unittest.skipUnless(shutil.which("git"), "git not installed")
class FromGit(unittest.TestCase):
    def git(self, *args, at="2026-12-02T00:00:00+00:00"):
        env = dict(os.environ, GIT_AUTHOR_DATE=at, GIT_COMMITTER_DATE=at, GIT_AUTHOR_NAME="t",
                   GIT_AUTHOR_EMAIL="t@example.invalid", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@example.invalid")
        return subprocess.run(["git", "-C", self.repo, *args], check=True, capture_output=True, text=True, env=env).stdout.strip()

    def test_merge_and_revert_read_from_a_repository(self):
        with tempfile.TemporaryDirectory() as self.repo:
            self.git("init", "-q", "-b", "main")
            self.git("commit", "-q", "--allow-empty", "-m", "root", at="2026-12-01T00:00:00+00:00")
            self.git("checkout", "-q", "-b", "side")
            self.git("commit", "-q", "--allow-empty", "-m", "work", at="2026-12-01T22:00:00+00:00")
            self.git("checkout", "-q", "main")
            self.git("merge", "-q", "--no-ff", "side", "-m", "Merge side", at="2026-12-02T04:00:00+00:00")
            merged = self.git("rev-parse", "HEAD")
            self.git("commit", "-q", "--allow-empty", "-m", "Revert", "-m", f"This reverts commit {merged}.",
                     at="2026-12-02T10:00:00+00:00")
            commits = M.read_git(self.repo, "main")
            self.assertEqual([c["merge"] for c in commits], [False, True, False])
            out = M.metrics(commits, "2026-12-02T00:00:00Z", "2026-12-03T00:00:00Z")
            self.assertEqual(out["deployments"]["count"], 2)
            self.assertEqual(out["lead_time"], dict(median_hours=6.0, samples=1, unknown=1))
            self.assertEqual(out["time_to_restore"], dict(median_hours=6.0, samples=1))


if __name__ == "__main__":
    unittest.main()
