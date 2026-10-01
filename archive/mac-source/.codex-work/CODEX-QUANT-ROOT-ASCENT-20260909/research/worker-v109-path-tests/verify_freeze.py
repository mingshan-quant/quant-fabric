"""Independent readback of local package bytes and advertised runtime identity."""
import ast
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
BASE = HERE.parent.parent
NEW = BASE / "worker-v109"
OLD = BASE / "worker-v108"
NAME = "local-worker-client_windows_v1_v109"
CAP = "research_artifact_compact_workspace_v1"
sys.path.insert(0, str(NEW))
import local_worker_client as worker


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class FrozenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt = json.loads((NEW / "CAS_RECEIPT.json").read_bytes())
        cls.raw_manifest = (NEW / (NAME + "_manifest.json")).read_bytes()
        cls.manifest = json.loads(cls.raw_manifest)
        cls.archive = (NEW / (NAME + ".zip")).read_bytes()
        cls.original = json.loads((OLD / "local-worker-client_windows_v1_v108_manifest.json").read_bytes())

    def test_exact_22_member_package_and_all_four_identity_hashes(self):
        self.assertEqual(self.receipt["package_members"], 22)
        self.assertEqual(sha((NEW / "local_worker_client.py").read_bytes()), self.receipt["source_sha256"])
        self.assertEqual(sha(self.archive), self.receipt["package_sha256"])
        self.assertEqual(sha(self.raw_manifest), self.receipt["manifest_sha256"])
        canonical = json.dumps(self.manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        self.assertEqual(sha(canonical), self.receipt["manifest_identity_sha256"])
        self.assertEqual(self.manifest["source_hash"], self.receipt["source_sha256"])
        self.assertEqual(self.manifest["package_hash"], self.manifest["zip_sha256"])
        self.assertEqual(self.manifest["package_hash"], self.receipt["package_sha256"])
        self.assertEqual(self.manifest["package_size_bytes"], len(self.archive))
        expected = {item["path"]: item["sha256"] for item in self.manifest["files"]}
        self.assertEqual(len(expected), 22)
        self.assertEqual(set(expected), {item["path"] for item in self.original["files"]})
        with zipfile.ZipFile(io.BytesIO(self.archive)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertEqual(len(archive.namelist()), 22)
            self.assertEqual(set(archive.namelist()), set(expected))
            for name, expected_hash in expected.items():
                raw = archive.read(name)
                self.assertEqual(sha(raw), expected_hash)
                self.assertEqual(raw, (NEW / name).read_bytes())
                if name.endswith(".py"):
                    compile(raw, name, "exec")
                    ast.parse(raw, feature_version=(3, 11))

    def test_runtime_exact_new_capability_only_and_version109(self):
        spec = importlib.util.spec_from_file_location("frozen_old108", OLD / "local_worker_client.py")
        old = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(old)
        current = worker.LocalWorker.__new__(worker.LocalWorker)
        previous = old.LocalWorker.__new__(old.LocalWorker)
        self.assertEqual(worker.VERSION, "1.1.23.109")
        self.assertEqual(set(current.capabilities()) - set(previous.capabilities()), {CAP})
        self.assertEqual(set(previous.capabilities()) - set(current.capabilities()), set())
        self.assertEqual(current.supported_task_types(), previous.supported_task_types())
        for key in ("capabilities", "required_capabilities", "routing_capabilities", "runtime_capabilities"):
            self.assertEqual(self.manifest[key], [*self.original[key], CAP])

    def test_python311_ntpath_missing_isreserved_fallback(self):
        # Python 3.11 actually takes this branch; also force it on newer Python.
        with patch.dict(worker.ntpath.__dict__):
            worker.ntpath.__dict__.pop("isreserved", None)
            self.assertFalse(hasattr(worker.ntpath, "isreserved"))
            for name in ("data/CON.json", "data/AUX", "data/COM1.txt", "data/NUL", "data/LPT9.json",
                         "data/../escape", "data/a:stream", "C:/escape"):
                self.assertEqual(worker.LocalWorker._research_artifact_member_name(name), "", name)
            self.assertEqual(worker.LocalWorker._research_artifact_member_name("data/futures/BNB.json"), "data/futures/BNB.json")

    def test_v108_rollback_no_inherited_v106_role_claims_or_economic_delta(self):
        for key in ("based_on_staged_release", "supersedes_published_release", "inherited_release_history"):
            self.assertNotIn(key, self.manifest)
        self.assertEqual(self.manifest["rollback"]["restores_worker_version"], "V1.1.23.108")
        self.assertEqual(self.receipt["rollback"], self.manifest["rollback"])
        for key, path in (("source_sha256", "local_worker_client.py"),
                          ("package_sha256", "local-worker-client_windows_v1_v108.zip"),
                          ("manifest_sha256", "local-worker-client_windows_v1_v108_manifest.json")):
            self.assertEqual(self.manifest["rollback"][key], sha((OLD / path).read_bytes()))
        allowed = {"capabilities", "required_capabilities", "routing_capabilities", "runtime_capabilities",
                   "based_on_staged_release", "supersedes_published_release", "rollback", "worker_version",
                   "current_worker_version", "manifest_id", "generated_at", "updated_at", "source_hash",
                   "package_hash", "zip_sha256", "package_size_bytes", "files"}
        for key, value in self.original.items():
            if key not in allowed:
                self.assertEqual(self.manifest[key], value, key)
        self.assertFalse(self.receipt["published"])
        self.assertFalse(self.receipt["independent_acceptance"])

    def test_reverse_inventory_original108_unchanged_and_only_two_members_changed(self):
        pins = json.loads((HERE / "BASE_PINS.json").read_bytes())
        old_files = {str(path.relative_to(BASE)) for path in OLD.rglob("*") if path.is_file()}
        self.assertEqual(old_files, {key for key in pins if key.startswith("worker-v108/")})
        for name, expected in pins.items():
            self.assertEqual(sha((BASE / name).read_bytes()), expected, name)
        changed = [item["path"] for item in self.original["files"]
                   if (NEW / item["path"]).read_bytes() != (OLD / item["path"]).read_bytes()]
        self.assertEqual(sorted(changed), ["local_worker_client.py", "qf_research_artifact_transport.py"])


def main():
    output = io.StringIO()
    result = unittest.TextTestRunner(stream=output, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(FrozenTests))
    log = output.getvalue()
    (HERE / "package-TEST_OUTPUT.txt").write_text(log)
    receipt = dict(passed=result.wasSuccessful(), tests=result.testsRun, failures=len(result.failures),
                   errors=len(result.errors), python=sys.version, output_sha256=sha(log.encode()),
                   cas_receipt_sha256=sha((NEW / "CAS_RECEIPT.json").read_bytes()),
                   independent_acceptance=False, published=False)
    (HERE / "package-verification.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(log)
    print(json.dumps(receipt, indent=2))
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
