"""No Claude subscription, SSH, Git mutation, launchctl or network in these tests."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from tools import macos_claude_launch as L


class ClaudeLaunch(unittest.TestCase):
    def test_continuous_and_preexisting_logs_keep_latest_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out"
            path.write_bytes(b"previous-" * 30)
            L.append_tail(path, b"", 100)
            self.assertEqual(path.stat().st_size, 100)
            for chunk in (b"x" * 40, b"last" * 45):
                expected = (path.read_bytes() + chunk)[-100:]
                L.append_tail(path, chunk, 100)
                self.assertEqual(path.read_bytes(), expected)

    def test_child_exit_and_both_streams_are_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / n for n in ("stdout", "stderr")]
            rc = L.bounded_process([sys.executable, "-c",
                "import sys;print('observed');print('original-error',file=sys.stderr);sys.exit(7)"], paths)
            self.assertEqual(rc, 7)
            self.assertEqual(paths[0].read_bytes(), b"observed\n")
            self.assertEqual(paths[1].read_bytes(), b"original-error\n")

    def test_field_uses_original_prompt_and_no_interactive_or_mcp_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); (root / "docs").mkdir()
            (root / "docs/CLAUDE_FIELD_CHECK.md").write_text("Owner original\n")
            settings = root / "settings.json"
            settings.write_text(json.dumps({"permissions": {"allow": ["Bash(git status)"]}}))
            argv = L.field_command("/fixed/claude", root, settings)
            self.assertEqual(argv[:3], ["/fixed/claude", "-p", "Owner original\n"])
            self.assertEqual(argv[argv.index("--permission-prompts") + 1], "none")
            self.assertEqual(argv[argv.index("--permission-mode") + 1], "dontAsk")
            self.assertNotIn("--bare", argv)
            self.assertIn("--strict-mcp-config", argv)

    def test_dirty_or_wrong_branch_does_not_fetch_or_start_claude(self):
        for outputs in ([b"private-branch\n"], [b"main\n", b" M tracked.py\n"]):
            with self.subTest(outputs=outputs), patch.object(L.subprocess, "check_output", side_effect=outputs), \
                    patch.object(L.subprocess, "run") as run:
                with self.assertRaises(RuntimeError):
                    L.fast_forward(Path("/inert"))
                run.assert_not_called()
