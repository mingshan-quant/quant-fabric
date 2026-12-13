"""Validate the read-only audit command against one selected service and one manifest."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from tools import claude_field_live_release as probe


class FieldLiveRelease(unittest.TestCase):
    def setUp(self):
        sandbox = TemporaryDirectory()
        self.addCleanup(sandbox.cleanup)
        self.releases = Path(sandbox.name).resolve() / "releases"
        self.tag = "r55-hub-selected-audit"
        self.release = self.releases / self.tag
        self.release.mkdir(parents=True)
        self.run = "live-" + "a" * 32
        self.status = {"actual_loaded_live": True, "run_id": self.run, "source_commit": "b" * 40}
        self.service = {
            "MainPID": "521",
            "ActiveState": "active",
            "ExecStart": f"{{ path=/usr/local/bin/python ; argv[]=/usr/local/bin/python {self.release}/executor/runner.py ; }}",
        }
        self.manifest = {"tag": self.tag, "source_commit": "c" * 40, "execution_source_commit": "b" * 40,
                         "files": {"executor/runner.py": "fixture"}}
        self.path = self.release / "SOURCE_MANIFEST.json"
        self.write_manifest()

    def write_manifest(self):
        self.path.write_text(json.dumps(self.manifest))

    def observe(self, status=None, service=None):
        def selected_service(run):
            self.assertEqual(run, self.run)
            return self.service
        return probe.observe(status or (lambda: self.status), service or selected_service, self.releases)

    def test_live_source_matches_the_actual_selected_service(self):
        evidence = self.observe()
        self.assertEqual(evidence["tag"], self.tag)
        self.assertEqual(evidence["pid"], 521)
        self.assertEqual(evidence["source_commit"], "b" * 40)
        self.assertEqual(evidence["release_source_commit"], "c" * 40)
        self.assertEqual(evidence["manifest_files"], 1)
        self.assertEqual(evidence["manifest_path"], str(self.path))
        self.assertEqual(evidence["manifest_sha256"], sha256(self.path.read_bytes()).hexdigest())
        self.service["ExecStart"] = f"{{ path=/usr/bin/env ; argv[]=/usr/bin/env PYTHONPATH={self.release} /bin/python ; }}"
        self.assertEqual(self.observe()["manifest_path"], str(self.path))
        self.manifest["execution_source_commit"] = "d" * 40
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "LIVE_RELEASE_SOURCE_MISMATCH"):
            self.observe()

    def test_execution_release_cannot_be_ambiguous_or_alias_another_path(self):
        raw = self.service["ExecStart"]
        self.service["ExecStart"] += f" {self.releases}/r55-hub-other/executor/runner.py"
        with self.assertRaisesRegex(ValueError, "LIVE_RELEASE_EXECSTART_UNBOUND"):
            self.observe()
        self.service["ExecStart"] = raw.replace(str(self.releases), "/other" + str(self.releases))
        with self.assertRaisesRegex(ValueError, "LIVE_RELEASE_EXECSTART_UNBOUND"):
            self.observe()
        self.service["ExecStart"] = raw
        moved = self.release / "actual.json"
        self.path.rename(moved)
        self.path.symlink_to(moved)
        with self.assertRaisesRegex(ValueError, "LIVE_RELEASE_MANIFEST_ALIAS"):
            self.observe()

    def test_replaced_selection_or_pid_is_not_reported_as_current(self):
        snapshots = iter([self.status, {**self.status, "run_id": "live-" + "e" * 32}])
        with self.assertRaisesRegex(ValueError, "LIVE_RELEASE_SELECTION_CHANGED"):
            self.observe(status=lambda: next(snapshots))
        services = iter([self.service, {**self.service, "MainPID": "522"}])
        with self.assertRaisesRegex(ValueError, "LIVE_RELEASE_SERVICE_CHANGED"):
            self.observe(service=lambda _: next(services))
        self.service["ActiveState"] = "failed"
        with self.assertRaisesRegex(ValueError, "LIVE_RELEASE_SERVICE_INACTIVE"):
            self.observe()

    def test_valid_legacy_release_and_no_active_selection(self):
        self.manifest.pop("execution_source_commit")
        self.manifest["source_commit"] = self.status["source_commit"]
        self.write_manifest()
        self.assertEqual(self.observe()["state"], "ACTIVE_LIVE_RELEASE_READ_ONLY")
        self.status["actual_loaded_live"] = False
        self.assertEqual(self.observe()["state"], "NO_ACTIVE_LIVE_RELEASE")

    def test_audit_permissions_remove_all_release_globs(self):
        root = next(path for path in Path(__file__).resolve().parents if (path / "AGENTS.md").is_file())
        # New layout first, then the old-layout compatibility view (#1220).
        policy = next(root / name for name in ("deploy/mini/claude-field-permissions.json",
                                               "tools/macos_claude_field_permissions.json") if (root / name).is_file())
        rules = json.loads(policy.read_bytes())["permissions"]["allow"]
        self.assertFalse(any("/releases/*/SOURCE_MANIFEST.json" in rule for rule in rules))
        exact = [rule for rule in rules if "readonly-tools/claude_field_live_release.py" in rule]
        self.assertEqual(len(exact), 2)
        self.assertTrue(all("*" not in rule and rule.endswith("claude_field_live_release.py')") for rule in exact))
