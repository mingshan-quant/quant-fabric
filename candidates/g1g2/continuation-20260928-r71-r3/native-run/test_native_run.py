import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
import unittest

import native_run as nr


HERE = Path(__file__).resolve().parent
CLI = HERE / "native_run.py"
RESULT = {"type": "result", "session_id": "session-A", "result": "durable native text",
          "is_error": False, "task_id": "task-A", "source_id": "fixture-cli"}
RAW = nr.encoded(RESULT)


class NativeRunTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix=".test-", dir=HERE)
        self.root = Path(self.temp.name)
        self.state = self.root / "state"

    def tearDown(self):
        self.temp.cleanup()

    def args(self, mode="run", attempt="attempt-1", auth="approval-1", extra=(), code=None):
        args = [mode, "--state-dir", str(self.state), "--task-id", "task-A", "--source-id",
                "fixture-cli", "--run-id", "run-A", "--attempt-id", attempt]
        if mode != "collect":
            args += ["--authorization-ref", auth, "--session-id", "session-A",
                     "--timeout", "2", "--grace", "0.05", *extra]
        if mode == "run":
            args += ["--", sys.executable, "-B", "-c", code or
                     f"import os; os.write(1, {RAW!r})"]
        return args

    def call(self, args=None, input=None):
        return subprocess.run([sys.executable, "-B", str(CLI), *(args or self.args())],
                              input=input, capture_output=True, timeout=8, cwd=HERE)

    def artifacts(self, completed):
        self.assertTrue(completed.stdout, completed.stderr.decode())
        response = json.loads(completed.stdout)
        path = Path(response["receipt"])
        return path.parent, json.loads(path.read_bytes())

    def test_success_raw_and_independent_hashes(self):
        err = b"native stderr without final LF"
        done = self.call(self.args(code=f"import os; os.write(1, {RAW!r}); os.write(2, {err!r})"))
        self.assertEqual(done.returncode, 0, done.stderr)
        path, receipt = self.artifacts(done)
        self.assertEqual((path / "stdout.raw").read_bytes(), RAW)
        self.assertEqual((path / "stderr.raw").read_bytes(), err)
        self.assertEqual((path / "result.jsonl").read_bytes(), RAW)
        self.assertTrue(receipt["result_available"])
        self.assertEqual(receipt["session_id"], "session-A")
        for item in [*receipt["raw"].values(), receipt["summary"], receipt["result_slice"]]:
            self.assertEqual(hashlib.sha256((path / item["file"]).read_bytes()).hexdigest(), item["sha256"])
        self.assertEqual(receipt["authority"], "capture_only_not_acceptance")

    def test_nonzero_preserves_result_and_native_exit(self):
        result = {**RESULT, "is_error": True, "subtype": "partial"}
        done = self.call(self.args(code=f"import os; os.write(1, {nr.encoded(result)!r}); raise SystemExit(1)"))
        self.assertEqual(done.returncode, 1)
        path, receipt = self.artifacts(done)
        self.assertEqual(receipt["execution"]["native_exit_code"], 1)
        self.assertTrue(receipt["result_available"])
        self.assertTrue(json.loads((path / "result.jsonl").read_bytes())["is_error"])

    def test_timeout_keeps_result_does_not_become_success(self):
        done = self.call(self.args(extra=["--timeout", "0.15"], code=
            f"import os,time; os.write(1, {RAW!r}); time.sleep(10)"))
        self.assertEqual(done.returncode, 124)
        _, receipt = self.artifacts(done)
        self.assertEqual(receipt["execution"]["reason"], "timeout")
        self.assertEqual(receipt["execution"]["native_exit_code"], -signal.SIGTERM)
        self.assertTrue(receipt["result_available"])

    def test_timeout_with_native_zero_stays_timeout(self):
        done = self.call(self.args(extra=["--timeout", "0.15"], code=
            f"import os,time,signal; signal.signal(signal.SIGTERM, lambda *_: exit(0)); os.write(1, {RAW!r}); time.sleep(10)"))
        self.assertEqual(done.returncode, 124)
        self.assertEqual(self.artifacts(done)[1]["execution"]["native_exit_code"], 0)

    def test_timeout_escalates_sigkill(self):
        done = self.call(self.args(extra=["--timeout", "0.15"], code=
            "import signal,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(10)"))
        self.assertEqual(done.returncode, 124)
        self.assertEqual(self.artifacts(done)[1]["execution"]["native_exit_code"], -signal.SIGKILL)

    def test_partial_and_missing_output_never_complete(self):
        for payload in (b'{"type":"res', b'', nr.encoded({"type": "system", "session_id": "session-A"}), RAW[:-1]):
            with self.subTest(payload=payload):
                done = self.call(self.args(attempt=str(len(payload)), auth="auth" + str(len(payload)),
                                           code=f"import os; os.write(1, {payload!r})"))
                self.assertEqual(done.returncode, 65)
                path, receipt = self.artifacts(done)
                self.assertFalse(receipt["result_available"])
                self.assertFalse((path / "result.jsonl").exists())
                self.assertEqual((path / "stdout.raw").read_bytes(), payload)

    def test_oversized_line_and_total_output_are_bounded(self):
        for index, extra in enumerate((["--max-line", "64"], ["--max-bytes", "128"])):
            done = self.call(self.args(attempt=str(index), auth=str(index), extra=extra,
                code="import os; os.write(1,b'x'*200000); os.write(2,b'y'*200000)"))
            self.assertNotEqual(done.returncode, 0)
            path, receipt = self.artifacts(done)
            self.assertFalse(receipt["result_available"])
            self.assertFalse(receipt["execution"]["raw_complete"])
            self.assertEqual(receipt["execution"]["reason"], "output_limit")
            limit = 128 if index else 8 * 1024 * 1024
            self.assertLessEqual(sum((path / f"{n}.raw").stat().st_size for n in ("stdout", "stderr")), limit)

    def test_duplicate_result_even_identical_is_rejected(self):
        done = self.call(self.args(code=f"import os; os.write(1, {RAW + RAW!r})"))
        self.assertEqual(done.returncode, 65)
        path, receipt = self.artifacts(done)
        self.assertFalse(receipt["result_available"])
        self.assertIn("duplicate_result", json.loads((path / "summary.json").read_bytes())["issues"])

    def test_session_task_source_conflicts_and_missing_session(self):
        cases = [{**RESULT, "session_id": "wrong"}, {**RESULT, "task_id": "wrong"},
                 {**RESULT, "source_id": "wrong"}, {k: v for k, v in RESULT.items() if k != "session_id"},
                 {**RESULT, "session_id": "\ud800"}]
        for index, event in enumerate(cases):
            done = self.call(self.args(attempt=str(index), auth=str(index),
                                       code=f"import os; os.write(1, {nr.encoded(event)!r})"))
            self.assertEqual(done.returncode, 65)
            self.assertFalse(self.artifacts(done)[1]["result_available"])

    def test_native_session_can_be_learned_but_cannot_change(self):
        args = self.args()
        index = args.index("--session-id")
        del args[index:index + 2]
        done = self.call(args)
        self.assertEqual(done.returncode, 0)
        self.assertEqual(self.artifacts(done)[1]["session_id"], "session-A")
        payload = nr.encoded({"type": "system", "session_id": "other"}) + RAW
        args = self.args(attempt="2", auth="2", code=f"import os; os.write(1, {payload!r})")
        index = args.index("--session-id")
        del args[index:index + 2]
        self.assertEqual(self.call(args).returncode, 65)

    def test_completed_attempt_cannot_rerun_and_new_auth_is_required(self):
        self.assertEqual(self.call().returncode, 0)
        self.assertEqual(self.call().returncode, 73)
        self.assertEqual(self.call(self.args(attempt="attempt-2")).returncode, 73)
        self.assertEqual(self.call(self.args(attempt="attempt-2", auth="new-approval")).returncode, 0)

    def wait_for(self, path, glob=False):
        end = time.monotonic() + 3
        while time.monotonic() < end:
            matches = list(self.state.glob(path)) if glob else [path] if path.exists() else []
            if matches and matches[0].stat().st_size:
                return matches[0]
            time.sleep(0.01)
        self.fail("fixture did not reach durable output")

    def test_concurrent_attempt_is_locked_and_sigint_is_recorded(self):
        args = self.args(code=f"import os,time; os.write(1, {RAW!r}); time.sleep(10)")
        proc = subprocess.Popen([sys.executable, "-B", str(CLI), *args], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            self.wait_for("*/*/stdout.raw", glob=True)
            self.assertEqual(self.call(args).returncode, 73)
            self.assertEqual(self.call(self.args(attempt="2", auth="2")).returncode, 73)
            self.assertEqual(self.call(self.args(mode="collect")).returncode, 73)
            proc.send_signal(signal.SIGINT)
            out, err = proc.communicate(timeout=4)
            self.assertEqual(proc.returncode, 130, err)
            _, receipt = self.artifacts(subprocess.CompletedProcess([], proc.returncode, out, err))
            self.assertEqual(receipt["execution"]["reason"], "interrupted")
            self.assertTrue(receipt["result_available"])
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()

    def test_stdin_and_argv_bounds(self):
        done = self.call(self.args(extra=["--stdin"], code=
            f"import sys,os; assert sys.stdin.buffer.read()==b'input'; os.write(1,{RAW!r})"), input=b"input")
        self.assertEqual(done.returncode, 0, done.stderr)
        done = self.call(self.args(attempt="2", auth="2", extra=["--stdin"]), input=b"x" * (nr.MAX_INPUT + 1))
        self.assertNotEqual(done.returncode, 0)
        self.assertIsNone(self.artifacts(done)[1]["execution"]["native_exit_code"])
        with self.assertRaises(nr.Refused):
            nr.arguments(["x" * (nr.MAX_INPUT + 1)])

    def test_stdin_timeout(self):
        proc = subprocess.Popen([sys.executable, "-B", str(CLI), *self.args(extra=["--stdin", "--input-timeout", "0.05"])],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            proc.wait(timeout=3)
            out, err = proc.communicate()
            _, receipt = self.artifacts(subprocess.CompletedProcess([], proc.returncode, out, err))
            self.assertEqual(receipt["execution"]["reason"], "input_error")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()

    def test_spawn_failure_is_durable_and_consumes_attempt(self):
        args = self.args()
        args[args.index("--") + 1:] = [str(self.root / "missing-command")]
        done = self.call(args)
        self.assertEqual(done.returncode, 65)
        self.assertEqual(self.artifacts(done)[1]["execution"]["reason"], "spawn_error")
        self.assertEqual(self.call().returncode, 73)

    def test_import_unique_jsonl_not_syslog_no_process(self):
        for index, raw in enumerate((RAW, RAW + RAW, b"syslog prefix " + RAW, b"")):
            path = self.root / (str(index) + ".jsonl")
            path.write_bytes(raw)
            done = self.call(self.args("import", attempt=str(index), auth=str(index), extra=["--journal", str(path)]))
            self.assertEqual(done.returncode, 0 if index == 0 else 65)
            attempt, receipt = self.artifacts(done)
            self.assertFalse((attempt / "process.json").exists())
            self.assertIsNone(receipt["execution"]["native_exit_code"])
            self.assertEqual((attempt / "stdout.raw").read_bytes(), raw)
            self.assertEqual(path.read_bytes(), raw)

    def test_collect_is_deterministic_and_retains_native_failure(self):
        done = self.call(self.args(code=f"import os; os.write(1, {RAW!r}); exit(1)"))
        path, _ = self.artifacts(done)
        before = {name: (path / name).read_bytes() for name in
                  ("stdout.raw", "stderr.raw", "receipt.json", "summary.json", "result.jsonl", "execution.json")}
        for _ in range(2):
            collected = self.call(self.args("collect"))
            self.assertEqual(collected.returncode, 0)
            self.assertEqual(self.artifacts(collected)[1]["execution"]["native_exit_code"], 1)
        self.assertEqual(before, {name: (path / name).read_bytes() for name in before})

    def test_interruption_replay_after_exit_evidence_and_before_it(self):
        for index, before_execution in enumerate((False, True)):
            args = self.args(attempt=str(index), auth=str(index), code=f"import os; os.write(1, {RAW!r}); exit(1)")
            if before_execution:
                inject = "old=n.write_json\ndef crash(path,value):\n if path.name=='execution.json': os._exit(99)\n old(path,value)\nn.write_json=crash\n"
            else:
                inject = "n.finalize=lambda *a: os._exit(99)\n"
            script = "import os,native_run as n\n" + inject + f"n.main({args!r})"
            crashed = subprocess.run([sys.executable, "-B", "-c", script], capture_output=True, cwd=HERE, timeout=4)
            self.assertEqual(crashed.returncode, 99, crashed.stderr)
            collected = self.call(self.args("collect", attempt=str(index)))
            self.assertEqual(collected.returncode, 0, collected.stderr)
            _, receipt = self.artifacts(collected)
            self.assertEqual(receipt["execution"]["native_exit_code"], None if before_execution else 1)
            self.assertEqual(self.call(args).returncode, 73)

    def test_tampering_cannot_silently_replace_a_receipt(self):
        path, _ = self.artifacts(self.call())
        original = (path / "receipt.json").read_bytes()
        (path / "stdout.raw").write_bytes(RAW.replace(b"durable", b"changed"))
        self.assertEqual(self.call(self.args("collect")).returncode, 73)
        self.assertEqual((path / "receipt.json").read_bytes(), original)

    def test_symlink_and_special_input_refused(self):
        target = self.root / "input"
        target.write_bytes(RAW)
        link = self.root / "link"
        link.symlink_to(target)
        fifo = self.root / "fifo"
        os.mkfifo(fifo)
        for index, path in enumerate((link, fifo)):
            done = self.call(self.args("import", attempt=str(index), auth=str(index), extra=["--journal", str(path)]))
            self.assertNotEqual(done.returncode, 0)
            self.assertFalse(self.artifacts(done)[1]["result_available"])

    def test_event_limit_invalid_json_and_duplicate_keys(self):
        cases = [(RAW, ["--max-events", "1"]),
                 (b'{"type":"result","type":"result","session_id":"session-A"}\n', []),
                 (b"not json\n", [])]
        for index, (raw, options) in enumerate(cases):
            if index == 0:
                raw = nr.encoded({"type": "system", "session_id": "session-A"}) + raw
            done = self.call(self.args(attempt=str(index), auth=str(index), extra=options,
                                       code=f"import os; os.write(1, {raw!r})"))
            self.assertNotEqual(done.returncode, 0)
            self.assertFalse(self.artifacts(done)[1]["result_available"])

    def test_child_resource_limits_are_applied(self):
        code = "import resource,os; assert resource.getrlimit(resource.RLIMIT_NOFILE)[0]<=128; assert resource.getrlimit(resource.RLIMIT_CORE)[0]==0; "
        if sys.platform.startswith("linux"):
            code += "assert resource.getrlimit(resource.RLIMIT_AS)[0]<=768*1024*1024; "
        done = self.call(self.args(code=code + f"os.write(1,{RAW!r})"))
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_nonzero_without_result_is_never_promoted(self):
        done = self.call(self.args(code="import sys; sys.stderr.write('failure\\n'); exit(7)"))
        self.assertEqual(done.returncode, 7)
        _, receipt = self.artifacts(done)
        self.assertEqual(receipt["execution"]["native_exit_code"], 7)
        self.assertFalse(receipt["result_available"])

    def test_no_stdin_pipe_deadlock_when_child_does_not_read(self):
        done = self.call(self.args(extra=["--stdin", "--timeout", "0.15"],
                                   code="import time; time.sleep(10)"), input=b"x" * nr.MAX_INPUT)
        self.assertEqual(done.returncode, 124)

    def test_import_oversize_and_malformed_limits(self):
        path = self.root / "large.jsonl"
        path.write_bytes(RAW)
        done = self.call(self.args("import", extra=["--journal", str(path), "--max-bytes", "32"]))
        self.assertEqual(done.returncode, 65)
        attempt, receipt = self.artifacts(done)
        self.assertEqual((attempt / "stdout.raw").stat().st_size, 32)
        self.assertFalse(receipt["execution"]["raw_complete"])
        for value in ("nan", "inf", "0", "1000000"):
            self.assertEqual(self.call(self.args(extra=["--timeout", value])).returncode, 73)

    def test_replay_without_result_and_new_attempt_after_unknown_exit(self):
        args = self.args(code="import os; os.write(1,b'{partial')")
        script = "import os,native_run as n\nold=n.write_json\ndef crash(path,value):\n if path.name=='execution.json': os._exit(99)\n old(path,value)\nn.write_json=crash\n" + f"n.main({args!r})"
        crashed = subprocess.run([sys.executable, "-B", "-c", script], cwd=HERE, capture_output=True, timeout=4)
        self.assertEqual(crashed.returncode, 99)
        done = self.call(self.args("collect"))
        self.assertEqual(done.returncode, 65)
        self.assertFalse(self.artifacts(done)[1]["result_available"])
        self.assertEqual(self.call(self.args(attempt="2", auth="2")).returncode, 73)

    def test_journal_prefix_line_offsets_and_reported_exit_are_preserved(self):
        header, prefix = b"journal header\n", b"Sep 28 host hermes[123]: "
        journal = header + prefix + RAW + b"service exit status=1\n"
        source = self.root / "journal.txt"
        source.write_bytes(journal)
        extracted = self.root / "native.jsonl"
        extracted.write_bytes(RAW)
        mapping = self.root / "map.json"
        record = {"journal_line": 2, "prefix_byte_start": len(header),
                  "byte_start": len(header + prefix), "byte_end": len(header + prefix + RAW)}
        metadata = {"version": 1, "records": [record], "reported_execution":
                    {"native_exit_code": 1, "reason": "max-turn", "tools": 17, "duration_seconds": 77.644}}
        mapping.write_bytes(nr.encoded(metadata))
        extra = ["--journal", str(extracted), "--source-journal", str(source),
                 "--source-map", str(mapping), "--source-sha256", nr.sha(journal), "--source-bytes", str(len(journal))]
        done = self.call(self.args("import", extra=extra))
        self.assertEqual(done.returncode, 0, done.stderr)
        path, receipt = self.artifacts(done)
        self.assertEqual((path / "source-journal.raw").read_bytes(), journal)
        self.assertEqual((path / "source-map.json").read_bytes(), mapping.read_bytes())
        self.assertIsNone(receipt["execution"]["native_exit_code"])
        self.assertEqual(receipt["journal_provenance"]["reported_execution"]["native_exit_code"], 1)
        self.assertEqual(self.call(self.args("collect")).returncode, 0)
        metadata["records"][0]["journal_line"] = 3
        mapping.write_bytes(nr.encoded(metadata))
        bad = self.call(self.args("import", attempt="2", auth="2", extra=extra))
        self.assertEqual(bad.returncode, 65)
        self.assertFalse(self.artifacts(bad)[1]["result_available"])

    def test_pinned_source_hash_mismatch_cannot_deliver(self):
        path = self.root / "journal.txt"
        path.write_bytes(RAW)
        done = self.call(self.args("import", extra=["--journal", str(path), "--source-journal", str(path),
            "--source-map", str(path), "--source-sha256", "0" * 64, "--source-bytes", str(len(RAW))]))
        self.assertEqual(done.returncode, 65)
        self.assertFalse(self.artifacts(done)[1]["result_available"])


if __name__ == "__main__":
    unittest.main()
