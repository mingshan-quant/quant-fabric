"""No Claude subscription, SSH, Git mutation, launchctl or network in these tests."""
import hashlib
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from tools import macos_claude_launch as L


class ClaudeLaunch(unittest.TestCase):
    def response(self, body="latest original", returncode=0, errors=None):
        comments = {"totalCount": 164, "pageInfo": {"hasPreviousPage": True}, "nodes": [
            {"id": "IC_latest", "url": "https://github.com/aba415319ming/quant-fabric/issues/228#issuecomment-1",
             "author": {"login": "original-author"}, "createdAt": "2026-11-10T18:05:05Z",
             "updatedAt": "2026-11-10T18:06:05Z", "body": body}]}
        value = {"data": {"repository": {"issue": {"comments": comments}}}}
        if errors:
            value["errors"] = errors
        return subprocess.CompletedProcess([], returncode, json.dumps(value).encode(), b"original-stderr")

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

    def test_large_comment_input_is_complete_while_both_output_pipes_fill(self):
        payload = ("original-body-\u539f\u6587\n" * 20000).encode()
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / n for n in ("stdout", "stderr")]
            rc = L.bounded_process([sys.executable, "-c",
                "import hashlib,os,signal,sys;signal.alarm(10);"
                "os.write(1,b'x'*80000);os.write(2,b'y'*80000);"
                "data=sys.stdin.buffer.read();print(hashlib.sha256(data).hexdigest())"], paths, payload)
            self.assertEqual(rc, 0)
            self.assertEqual(paths[0].read_bytes(), b"x" * 80000 + hashlib.sha256(payload).hexdigest().encode() + b"\n")
            self.assertEqual(paths[1].read_bytes(), b"y" * 80000)

    def test_closed_input_records_unknown_and_keeps_child_output(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / n for n in ("stdout", "stderr")]
            rc = L.bounded_process([sys.executable, "-c",
                "import os;os.close(0);print('other-checks-continue')"], paths, b"original" * 100000)
            self.assertEqual(rc, 0)
            self.assertEqual(paths[0].read_bytes(), b"other-checks-continue\n")
            self.assertIn(b"#228 stdin UNKNOWN:", paths[1].read_bytes())

    def test_comments_are_bounded_at_github_and_large_body_is_not_sliced(self):
        body = "original-first\n" + "\u5b8c\u6574\u6b63\u6587" * 12000 + "\noriginal-last"
        with patch.object(L.subprocess, "run", return_value=self.response(body)) as run:
            receipt = L.latest_comments()
        command = run.call_args.args[0]
        self.assertEqual(command[:4], ["/Users/macmini/.local/bin/gh", "api", "graphql", "-f"])
        self.assertIn('repository(owner: "aba415319ming", name: "quant-fabric")', command[4])
        self.assertIn("issue(number: 228)", command[4])
        self.assertIn("comments(last: 6)", command[4])
        self.assertNotIn("--paginate", command)
        self.assertEqual(run.call_args.kwargs, {"capture_output": True, "timeout": 30})
        self.assertEqual(receipt["status"], "READ")
        node = receipt["comments"]["nodes"][0]
        self.assertEqual(node["body"], body)
        self.assertEqual(node["author"], {"login": "original-author"})
        self.assertEqual(node["updatedAt"], "2026-11-10T18:06:05Z")
        self.assertNotIn("stdout", receipt)  # no second copy of the successful bodies

    def test_nonzero_graphql_errors_and_bad_json_keep_originals_unknown(self):
        responses = [self.response(returncode=1), self.response(errors=[{"message": "original GraphQL error"}]),
                     subprocess.CompletedProcess([], 0, b"broken original JSON", b"original parser stderr"),
                     subprocess.CompletedProcess([], 0, b"[]", b"original shape stderr")]
        for response in responses:
            with self.subTest(stdout=response.stdout), patch.object(L.subprocess, "run", return_value=response) as run:
                receipt = L.latest_comments()
            self.assertEqual(receipt["status"], "UNKNOWN")
            self.assertEqual(receipt["returncode"], response.returncode)
            self.assertEqual(receipt["stdout"], response.stdout.decode())
            self.assertEqual(receipt["stderr"], response.stderr.decode())
            run.assert_called_once()

    def test_transport_failures_keep_original_error_and_partial_output(self):
        failures = [FileNotFoundError("original gh missing"),
                    subprocess.TimeoutExpired(["gh"], 30, output=b"original partial", stderr=b"original timeout")]
        for failure in failures:
            with self.subTest(failure=failure), patch.object(L.subprocess, "run", side_effect=failure) as run:
                receipt = L.latest_comments()
            self.assertEqual(receipt["status"], "UNKNOWN")
            self.assertEqual(receipt["error"], str(failure))
            if isinstance(failure, subprocess.TimeoutExpired):
                self.assertEqual(receipt["stdout"], "original partial")
                self.assertEqual(receipt["stderr"], "original timeout")
            run.assert_called_once()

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

    def test_actual_field_launch_delivers_read_or_unknown_input_and_continues(self):
        for response in (self.response("full original field input"), self.response(returncode=1)):
            with self.subTest(returncode=response.returncode), tempfile.TemporaryDirectory() as folder:
                root = Path(folder); (root / "docs").mkdir()
                prompt = "Owner original\n"
                (root / "docs/CLAUDE_FIELD_CHECK.md").write_text(prompt)
                settings = root / "settings.json"
                settings.write_text(json.dumps({"permissions": {"allow": ["Bash(git status)"]}}))
                argv = ["launcher", "field-check", "--claude", "/fixed/claude", "--project", folder,
                        "--logs", folder, "--settings", str(settings), "--evidence", folder]
                with patch.object(sys, "argv", argv), patch.object(L.os, "chdir"), \
                        patch.object(L, "fast_forward"), patch.object(L.subprocess, "run", return_value=response), \
                        patch.object(L, "bounded_process", return_value=0) as start:
                    self.assertEqual(L.main(), 0)
                command, logs, raw_input = start.call_args.args
                self.assertEqual(command[:3], ["/fixed/claude", "-p", prompt])
                receipt = json.loads(raw_input)
                self.assertEqual(receipt["status"], "READ" if response.returncode == 0 else "UNKNOWN")
                if response.returncode == 0:
                    self.assertEqual(receipt["comments"]["nodes"][0]["body"], "full original field input")
                else:
                    self.assertEqual(receipt["stderr"], "original-stderr")
                self.assertNotIn("original-stderr", " ".join(command))
                self.assertNotIn("issue view", command[command.index("--append-system-prompt") + 1])
                start.assert_called_once()

    def test_dirty_or_wrong_branch_does_not_fetch_or_start_claude(self):
        for outputs in ([b"private-branch\n"], [b"main\n", b" M tracked.py\n"]):
            with self.subTest(outputs=outputs), patch.object(L.subprocess, "check_output", side_effect=outputs), \
                    patch.object(L.subprocess, "run") as run:
                with self.assertRaises(RuntimeError):
                    L.fast_forward(Path("/inert"))
                run.assert_not_called()
