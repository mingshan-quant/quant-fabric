"""#1164 audit: the money-path Claude reviewer runs with --setting-sources user, so it gets
the rules from the script's own checkout, not from the checkout under review."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class ModelReviewRules(unittest.TestCase):
    def run_review(self, repo):
        with tempfile.TemporaryDirectory() as d:
            bin_dir, cfg = Path(d) / "bin", Path(d) / "cfg"
            bin_dir.mkdir(); cfg.mkdir()
            fake = bin_dir / "claude"
            # Record the arguments and the rules file's text as the reviewer would see them.
            fake.write_text('#!/bin/bash\nfor a in "$@"; do echo "ARG:$a"; done\n'
                            'while [ "$#" -gt 0 ]; do [ "$1" = --append-system-prompt-file ] && cat "$2"; shift; done\n')
            fake.chmod(0o755)
            env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", CLAUDE_CONFIG_DIR=str(cfg))
            other = Path(d) / "pr-under-review"; other.mkdir()
            (other / "AGENTS.md").write_text("PR REWROTE THE RULES\n")
            return subprocess.run(["bash", str(repo / "tools" / "model_review.sh"), "claude", "review"],
                                  cwd=other, env=env, capture_output=True, text=True)

    def test_rules_come_from_the_scripts_checkout(self):
        out = self.run_review(ROOT)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("ARG:--setting-sources", out.stdout)
        self.assertIn((ROOT / "AGENTS.md").read_text().splitlines()[0], out.stdout)
        self.assertIn((ROOT / "charter" / "CONSTITUTION.md").read_text().splitlines()[0], out.stdout)
        self.assertNotIn("PR REWROTE THE RULES", out.stdout)

    def test_missing_rules_refuse(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            (repo / "tools").mkdir()
            shutil.copy(ROOT / "tools" / "model_review.sh", repo / "tools")
            (repo / "AGENTS.md").write_text("entry\n")
            out = self.run_review(repo)
            self.assertEqual(out.returncode, 4)
            self.assertIn("review rules not loaded", out.stderr)


if __name__ == "__main__":
    unittest.main()
