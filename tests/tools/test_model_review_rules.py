"""#1164 audit: the money-path Claude reviewer runs with --setting-sources user, so it gets
the rules from the script's own checkout, not from the checkout under review."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())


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
        self.assertIn("## 硬护栏", out.stdout)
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


class ModelReviewTiers(unittest.TestCase):
    """#1161 / constitution 23: money-path reviews request the highest tier of each CLI per call."""

    def args(self, tool):
        with tempfile.TemporaryDirectory() as d:
            bin_dir, cfg = Path(d) / "bin", Path(d) / "cfg"
            bin_dir.mkdir(); cfg.mkdir()
            fake = bin_dir / tool
            fake.write_text('#!/bin/bash\nfor a in "$@"; do echo "ARG:$a"; done\n')
            fake.chmod(0o755)
            env = dict(os.environ, PATH=f"{bin_dir}:{os.environ['PATH']}", CLAUDE_CONFIG_DIR=str(cfg))
            out = subprocess.run(["bash", str(ROOT / "tools" / "model_review.sh"), tool, "review"],
                                 cwd=d, env=env, capture_output=True, text=True)
            self.assertEqual(out.returncode, 0, out.stderr)
            return [line[4:] for line in out.stdout.splitlines() if line.startswith("ARG:")]

    def test_claude_review_uses_opus_at_max_effort(self):
        args = self.args("claude")
        self.assertEqual(args[args.index("--model") + 1], "claude-opus-5-5")
        self.assertEqual(args[args.index("--effort") + 1], "max")

    def test_codex_review_uses_gpt_6_3_at_ultra_effort_read_only(self):
        args = self.args("codex")
        self.assertEqual(args[args.index("-m") + 1], "gpt-6.3-astra")
        self.assertIn('model_reasoning_effort="ultra"', args)
        self.assertIn('sandbox_mode="read-only"', args)


if __name__ == "__main__":
    unittest.main()
