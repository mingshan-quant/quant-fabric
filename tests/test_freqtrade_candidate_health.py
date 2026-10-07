"""Targeted fixed health checks using isolated mapped Windows fixtures."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import time
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_freqtrade_candidate_observation as fixture_module
import qf_freqtrade_candidate_health as health
import qf_freqtrade_candidate_observation as observation
import qf_freqtrade_staged_upgrade as staged
REAL_PYTHON = sys.executable


class HealthTests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture_module.ObservationTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.params = {"candidate_health": health.CONTRACT,
                       "live_forbidden": True, "deploy_forbidden": True}
        self.commands = []
        self.freeze = "fixture==1"
        for name in ("temp", "home"):
            (self.fixture.candidate / name).mkdir()

    def process(self, argv, **kwargs):
        self.commands.append((argv, kwargs))
        if argv[-2:] == ["-c", staged._LOAD_PROBE]:
            raw = json.dumps(self.fixture.state["loaded"])
        elif argv[-2:] == ["pip", "check"]:
            raw = "No broken requirements found.\n"
        elif argv[-2:] == ["freqtrade", "--version"]:
            raw = "Freqtrade Version: freqtrade 2026.9\n"
        elif argv[-2:] == ["freeze", "--all"]:
            raw = self.freeze
        else:
            return self.fixture.run_process(argv, **kwargs)
        return {"returncode": 0, "_stdout_full": raw, "_stderr_full": ""}

    def run_health(self, process=None):
        return health.collect_candidate_health(self.params, worker=self.fixture.worker,
                                               run_process=process or self.process,
                                               run_health_process=process or self.process)

    def test_actual_checked_calls_and_unchanged_candidate(self):
        state_before = (self.fixture.candidate / "state.json").read_bytes()
        result = self.run_health()
        self.assertTrue(result["status_ok"], result)
        self.assertEqual(result["source_files_verified"], 417)
        self.assertEqual(len(result["steps"]), 4)
        self.assertEqual(state_before, (self.fixture.candidate / "state.json").read_bytes())
        for argv, options in self.commands:
            if "-I" not in argv:
                continue
            self.assertEqual(argv[1:3], ["-I", "-B"])
            self.assertEqual(options["cwd"], self.fixture.candidate)
            self.assertTrue(options["env"]["TEMP"].startswith(str(self.fixture.candidate)))
            self.assertNotIn("SECRET_WORKER_TOKEN", json.dumps(options, default=str))
        self.assertFalse(result["research_admission"])

    def test_old_source_import_is_rejected(self):
        def run(argv, **options):
            value = self.process(argv, **options)
            if argv[-2:] == ["-c", staged._LOAD_PROBE]:
                loaded = copy.deepcopy(self.fixture.state["loaded"])
                loaded["module_path"] = r"C:\old\freqtrade\__init__.py"
                value["_stdout_full"] = json.dumps(loaded)
            return value
        result = self.run_health(run)
        self.assertFalse(result["status_ok"])
        self.assertEqual(len(result["steps"]), 1)

    def test_dependency_change_is_not_accepted(self):
        self.freeze = "fixture==2"
        result = self.run_health()
        self.assertEqual(result["failure_reason"], "current_dependency_freeze_changed")

    def test_crlf_original_freeze_is_equivalent(self):
        raw = b"fixture==1\r\n"
        self.fixture.write(self.fixture.local(str(self.fixture.freeze_path)), raw)
        digest = hashlib.sha256(raw).hexdigest()
        for value in (self.fixture.state, self.fixture.receipt):
            value["pip_freeze_sha256"] = digest
        self.fixture.save_json(self.fixture.candidate / "state.json", self.fixture.state)
        self.fixture.save_json(self.fixture.package / observation.RECEIPT_FILE, self.fixture.receipt)
        new_hash = staged._file_sha(self.fixture.package / observation.RECEIPT_FILE)
        with mock.patch.object(observation, "RECEIPT_SHA256", new_hash):
            # Existing release manifest still binds original bytes and must be
            # updated as part of this isolated fixture, never production.
            for row in self.fixture.release["files"]:
                if row["path"] == observation.RECEIPT_FILE:
                    row["sha256"] = new_hash
            self.fixture.save_json(self.fixture.package / "worker_release_manifest.json", self.fixture.release)
            self.assertTrue(self.run_health()["status_ok"])

    def test_failed_pip_check_never_reaches_remaining_commands(self):
        def run(argv, **kwargs):
            value = self.process(argv, **kwargs)
            if argv[-2:] == ["pip", "check"]:
                value.update(returncode=1, _stderr_full="PRIVATE_ERROR_TOKEN")
            return value
        result = self.run_health(run)
        self.assertEqual(result["failure_reason"], "child_failed:pip_check")
        self.assertEqual(len(result["steps"]), 2)
        self.assertNotIn("PRIVATE_ERROR_TOKEN", json.dumps(result))

    def test_timeout_no_retry(self):
        def run(argv, **kwargs):
            value = self.process(argv, **kwargs)
            if argv[-2:] == ["pip", "check"]:
                value.update(returncode=124, timeout=True)
            return value
        result = self.run_health(run)
        self.assertFalse(result["status_ok"])
        self.assertEqual(len(result["steps"]), 2)

    def test_source_changed_during_check_is_rejected(self):
        def run(argv, **kwargs):
            value = self.process(argv, **kwargs)
            if argv[-2:] == ["freeze", "--all"]:
                source = self.fixture.candidate / "repo/freqtrade/__init__.py"
                source.write_bytes(b"x" * source.stat().st_size)
            return value
        result = self.run_health(run)
        self.assertEqual(result["failure_reason"], "file_hash_mismatch")

    def test_oversized_child_response_is_rejected(self):
        def run(argv, **kwargs):
            value = self.process(argv, **kwargs)
            if argv[-2:] == ["pip", "check"]:
                value["_stdout_full"] = "X" * (health.MAX_CHILD_OUTPUT_BYTES + 1)
            return value
        self.assertEqual(self.run_health(run)["failure_reason"], "child_output_bound")

    def test_environment_link_cannot_escape_candidate(self):
        target = self.fixture.candidate / "home"
        target.rmdir()
        target.symlink_to(self.fixture.base, target_is_directory=True)
        self.assertFalse(self.run_health()["status_ok"])
        self.assertFalse(any("-I" in argv for argv, _ in self.commands))

    def test_interpreter_changed_after_first_probe_is_rejected(self):
        def run(argv, **kwargs):
            value = self.process(argv, **kwargs)
            if argv[-2:] == ["-c", staged._LOAD_PROBE]:
                (self.fixture.candidate / ".venv/Scripts/python.exe").write_bytes(b"replaced\n")
            return value
        result = self.run_health(run)
        self.assertFalse(result["status_ok"])
        self.assertEqual(len(result["steps"]), 1)

    def test_actual_pipe_limit_kills_and_confirms_child(self):
        with self.assertRaisesRegex(observation.ObservationError, "child_output_bound"):
            health.bounded_process([REAL_PYTHON, "-c",
                "import sys,time;sys.stdout.write('X'*400000);sys.stdout.flush();time.sleep(5)"],
                cwd=self.fixture.base, env=None, timeout=2)

    def test_inherited_pipe_does_not_extend_deadline(self):
        started = time.monotonic()
        command = "import subprocess,sys; subprocess.Popen([sys.executable,'-c','import time;time.sleep(12)'])"
        with self.assertRaisesRegex(observation.ObservationError, "health_descendant_or_pipe_unconfirmed"):
            health.bounded_process([REAL_PYTHON, "-c", command], cwd=self.fixture.base,
                                   env=None, timeout=.2)
        self.assertLess(time.monotonic() - started, 4)

    def test_untrusted_paths_and_false_guards_never_run(self):
        for extra in ({"install_path": "C:\\bad"}, {"live_forbidden": False}):
            with self.subTest(extra=extra):
                self.params.update(extra)
                process = mock.Mock()
                self.assertFalse(self.run_health(process)["status_ok"])
                process.assert_not_called()
                self.params = {"candidate_health": health.CONTRACT, "live_forbidden": True}


if __name__ == "__main__":
    unittest.main()
