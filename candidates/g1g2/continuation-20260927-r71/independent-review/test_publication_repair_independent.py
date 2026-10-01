"""Inert independent review regressions; no production or network access."""
import ast
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

REVIEW = Path(__file__).resolve().parent
ROOT = REVIEW.parent
sys.dont_write_bytecode = True


def guard(event, args):
    if event in {"socket.connect", "socket.bind", "socket.getaddrinfo",
                 "subprocess.Popen", "os.system", "os.posix_spawn"}:
        raise AssertionError("real external action forbidden: " + event)
    if event == "open" and isinstance(args[0], (str, bytes)):
        path = Path(args[0]).resolve()
        if str(path).startswith("/opt/quant-fabric"):
            raise AssertionError("production read/write forbidden")
        mode, flags = args[1], args[2]
        writing = (isinstance(mode, str) and any(x in mode for x in "wax+"))
        writing = writing or (isinstance(flags, int) and bool(flags & 3))
        if writing and not path.is_relative_to(REVIEW):
            raise AssertionError("write outside independent-review forbidden")


sys.addaudithook(guard)
sys.path.insert(0, str(ROOT / "candidate"))
from qf_knowledge_publication import consumer, runtime
import google_oauth_loopback_receiver as receiver


class IndependentPublicationReview(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.temp = self.stack.enter_context(tempfile.TemporaryDirectory(dir=REVIEW))
        self.directory = Path(self.temp).resolve()
        self.api = Mock()
        self.generation = [1, 2, 3]
        self.probe = Mock(return_value={"fingerprint": "healthy", "unavailable": []})
        self.stack.enter_context(patch.object(
            consumer, "load_projection", return_value=(
                {"revision": 7}, [{"drive_file_id": "1XtFlLIr4elEgUe5KXTqlqqZ64qwYvBNg"}])))
        self.stack.enter_context(patch.object(consumer.publisher, "authenticated_preflight"))
        self.stack.enter_context(patch.object(
            consumer.publisher, "publish_projection", return_value={
                "documents": [{"outcome": "DEDUP_NOOP"}]}))
        self.stack.enter_context(patch.object(consumer, "_credential_age_days", return_value=7))
        self.stack.enter_context(patch.object(consumer, "_issuance_key", return_value="fixture-issuance"))
        self.stack.enter_context(patch.object(
            consumer, "_send_notice", side_effect=AssertionError("send forbidden")))
        self.stack.enter_context(patch.object(
            consumer, "_confirm_auth_failure", side_effect=AssertionError("refresh forbidden")))

    def seed(self, status="VERIFIED", **extra):
        value = {"schema": "knowledge-consumer/v1", "mission": consumer.MISSION,
                 "status": status, "credential_generation": [1, 2, 3],
                 "attempts": 2, "failures": 0,
                 "runtime": {"fingerprint": "healthy", "unavailable": []}}
        value.update(extra)
        (self.directory / "consumer-state.json").write_text(json.dumps(value))
        return value

    def tick(self, now=1000):
        return consumer.tick(
            directory=self.directory, now=now, generation=lambda: self.generation,
            api_factory=self.api, environment_probe=self.probe, allow_send=False)

    def blocked(self):
        self.probe.return_value = {"fingerprint": "missing", "unavailable": ["httplib2"]}
        return self.tick()

    def test_dependency_gate_preserves_confirmed_notice_dedup(self):
        marker = {"renewal_reminder_for": "fixture-issuance"}
        self.seed(notices=marker)
        self.assertEqual(self.blocked()["status"], "DEPENDENCY_BLOCKED")
        self.probe.return_value = {"fingerprint": "repaired", "unavailable": []}
        result = self.tick(1600)
        self.assertEqual(result["status"], "VERIFIED")
        self.assertEqual(result["notices"].get("renewal_reminder_for"), "fixture-issuance",
                         "same-issuance renewal becomes due again after dependency repair")

    def test_dependency_gate_preserves_prior_suspension_recovery_marker(self):
        marker = {"suspended_gen": str([1, 2, 3]), "auth_notice_confirmed_for": str([1, 2, 3])}
        self.seed(status="AUTH_SUSPENDED_CREDENTIAL_UNCHANGED", notices=marker)
        self.generation = [4, 5, 6]
        result = self.blocked()
        self.assertEqual(result["status"], "DEPENDENCY_BLOCKED")
        self.assertEqual(result.get("notices", {}).get("suspended_gen"), str([1, 2, 3]),
                         "successful new-credential recovery loses its pending notice evidence")

    def test_same_credential_suspension_survives_outage_and_repair(self):
        original = self.seed(status="AUTH_SUSPENDED_CREDENTIAL_UNCHANGED",
                             notices={"suspended_gen": str([1, 2, 3])})
        self.assertEqual(self.blocked()["status"], original["status"])
        self.probe.return_value = {"fingerprint": "repaired", "unavailable": []}
        self.assertEqual(self.tick(1600)["status"], original["status"])
        self.api.assert_not_called()

    def test_missing_dependencies_never_construct_api(self):
        self.assertEqual(self.blocked()["status"], "DEPENDENCY_BLOCKED")
        self.assertEqual(self.tick(1600)["status"], "DEPENDENCY_BLOCKED")
        self.api.assert_not_called()

    def test_runtime_change_does_not_swallow_new_auth_failure(self):
        self.seed(status="PUBLISH_FAILED", runtime={"fingerprint": "older"}, retry_after=9999)
        with patch.object(consumer.publisher, "authenticated_preflight",
                          side_effect=consumer.native.Gap("NATIVE_OFFLINE_REFRESH_FAILED")):
            first = self.tick()
        self.assertEqual(first["status"], "AUTH_SUSPENDED_CREDENTIAL_UNCHANGED")
        self.assertEqual(self.tick(1600)["status"], first["status"])
        self.assertEqual(self.api.call_count, 1)

    def test_callback_requires_success_payload_and_zero_returncode(self):
        valid = [{"status": "VERIFIED", "readback_verified": True},
                 {"outcome": "DEDUP_NOOP", "readback_verified": True},
                 {"status": "DRIVE_SCOPE_VERIFIED", "read_verified": True}]
        for bad in ({"status": "VERIFIED", "readback_verified": False},
                    {"status": "BACKOFF", "readback_verified": True}, [], None):
            payloads = [bad] + valid[1:]
            runner = Mock(side_effect=[
                subprocess.CompletedProcess([], 0, json.dumps(x)) for x in payloads])
            result = receiver.run_post_auth_chain(runner, self.directory / "receipt.json")
            self.assertEqual(result["status"], "PARTIAL")
        runner = Mock(side_effect=[
            subprocess.CompletedProcess([], 0, json.dumps(x)) for x in valid])
        self.assertEqual(receiver.run_post_auth_chain(
            runner, self.directory / "receipt.json")["status"], "COMPLETED")

    def test_publication_interpreters_do_not_follow_hermes_runtime(self):
        expected = "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python"
        self.assertEqual(runtime.PYTHON, expected)
        for command in (receiver.CONSUMER_CMD, receiver.PUBLISH_CMD, receiver.VERIFY_CMD):
            self.assertEqual(command[0], expected)
        tree = ast.parse((ROOT / "candidate/observer_candidate_bridge.py").read_text())
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call)
                 and isinstance(node.func, ast.Attribute) and node.func.attr == "run"
                 and node.args and isinstance(node.args[0], ast.List)]
        selected = [node for node in calls if any(
            isinstance(arg, ast.Constant) and arg.value == "qf_knowledge_publication.consumer"
            for arg in node.args[0].elts)]
        self.assertEqual(len(selected), 1)
        self.assertIsInstance(selected[0].args[0].elts[0], ast.Name)
        self.assertEqual(selected[0].args[0].elts[0].id, "publication_python")


if __name__ == "__main__":
    unittest.main(verbosity=2)

