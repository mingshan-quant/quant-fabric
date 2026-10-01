"""Local preparation tests; synthetic v9001 is never a deployment candidate."""
import copy
import fcntl
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import prepare_publication as prep

HERE = Path(__file__).resolve().parent
SYNTHETIC_TARGET = 9001


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix=".fixture-", dir=HERE)
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.out = self.home / "worker-publication"
        self.out.mkdir()
        self.parity = self.home / "worker-proposal-parity"
        shutil.copytree(prep.PARITY / "release120", self.parity / "release120")
        self.candidate = self.parity / "release9001"
        self.candidate.mkdir()
        old = json.loads((self.parity / "release120/manifest.json").read_bytes())
        with zipfile.ZipFile(self.parity / "release120/package.zip") as stream:
            self.members = {name: stream.read(name) for name in stream.namelist()}
        # Change only the two permitted members, using inert fixture comments.
        for name in ("local_worker_client.py", "deepseek_harness_canary.py"):
            self.members[name] += b"\n# Synthetic publication fixture, not a runtime release.\n"
        self.members["qf_research_profile_guard.mjs"] = b"// Synthetic fixture, not a profile guard.\n"
        self.members["qf_research_profile_pins.json"] = b'{"synthetic_fixture":true}\n'
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as stream:
            for name, raw in sorted(self.members.items()):
                info = zipfile.ZipInfo(name, date_time=(2026, 9, 19, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                stream.writestr(info, raw)
        archive = buf.getvalue()
        self.manifest = copy.deepcopy(old)
        self.manifest.update(
            worker_version="V1.1.23.9001", published=False,
            candidate_status="LOCAL_SYNTHETIC_FIXTURE_NEVER_PUBLISH",
            source_hash=prep.sha(self.members["local_worker_client.py"]),
            package_hash=prep.sha(archive), zip_sha256=prep.sha(archive),
            files=[{"path": n, "sha256": prep.sha(b)} for n, b in sorted(self.members.items())],
        )
        manifest = prep.enc(self.manifest) + b"\n"
        (self.candidate / (prep.NAME + "_v9001.zip")).write_bytes(archive)
        (self.candidate / (prep.NAME + "_v9001_manifest.json")).write_bytes(manifest)
        self.receipt = {
            "state": "LOCAL_CANDIDATE_READY_FOR_MAIN_INTEGRATION_NOT_PUBLISHED",
            "target_version": "1.1.23.9001", "base": {**prep.BASE_PINS, "version": "1.1.23.120"},
            "target": {"archive": prep.sha(archive), "manifest": prep.sha(manifest),
                       "source": self.manifest["source_hash"]},
            "manifest_identity_sha256": prep.sha(prep.enc(self.manifest)),
            "changed_members": ["deepseek_harness_canary.py", "local_worker_client.py"],
            "added_members": sorted(prep.VETTED_ADDITIONS[122]),
            "package_published": False, "worker_updated": False,
        }
        self.set_receipt()
        shutil.copyfile(HERE / "publication_addition_tests.txt", self.out / "publication_addition_tests.txt")
        for name, value in (("HERE", self.out), ("PARITY", self.parity),
                            ("VETTED_ADDITIONS", {**prep.VETTED_ADDITIONS, SYNTHETIC_TARGET: prep.VETTED_ADDITIONS[122]})):
            p = patch.object(prep, name, value)
            p.start()
            self.addCleanup(p.stop)

    def set_receipt(self):
        raw = prep.enc(self.receipt) + b"\n"
        (self.candidate / "RECEIPT.json").write_bytes(raw)
        self.pin = prep.sha(raw)

    def prepare(self):
        return prep.prepare(SYNTHETIC_TARGET, self.candidate, self.pin)

    def snapshot(self):
        return {str(p.relative_to(self.out)): (p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.out.rglob("*") if p.is_file()}

    def test_01_explicit_target_repeat_exact_bytes_no_publication(self):
        before = {p.name: p.read_bytes() for p in self.candidate.iterdir()}
        first = self.prepare()
        snapshot = self.snapshot()
        self.assertEqual(self.prepare(), first)
        self.assertEqual(snapshot, self.snapshot())
        self.assertEqual(before, {p.name: p.read_bytes() for p in self.candidate.iterdir()})
        self.assertEqual(first["production_calls"], 0)
        self.assertEqual(first["tasks_created"], 0)
        self.assertEqual(first["package_members"], 28)
        self.assertEqual(first["added_members"], sorted(prep.VETTED_ADDITIONS[122]))
        stage = self.out / "targets/v9001/stage-v9001"
        formal = json.loads((stage / (prep.NAME + "_v9001_manifest.json")).read_bytes())
        self.assertNotIn("published", formal)
        self.assertNotIn("candidate_status", formal)
        self.assertTrue(formal["publication_artifact_provenance"]["package_bytes_unchanged"])
        self.assertEqual((stage / (prep.NAME + "_v9001.zip")).read_bytes(),
                         (self.candidate / (prep.NAME + "_v9001.zip")).read_bytes())
        preview = json.loads((stage.parent / "self-update-preview.json").read_bytes())
        self.assertNotIn("task_id", preview["task_template"])
        self.assertFalse(preview["manual_pointer_write"])

    def test_02_held121_rejected_before_input_or_output(self):
        with self.assertRaisesRegex(ValueError, "target_on_hold"):
            prep.prepare(121, self.parity / "release121", "f" * 64)
        self.assertEqual({p.name for p in self.out.iterdir()}, {"publication_addition_tests.txt"})

    def test_03_receipt_pin_required_and_exact(self):
        with self.assertRaisesRegex(ValueError, "receipt_pin_required"):
            prep.prepare(SYNTHETIC_TARGET, self.candidate, "")
        with self.assertRaisesRegex(ValueError, "candidate_receipt_drift"):
            prep.prepare(SYNTHETIC_TARGET, self.candidate, "f" * 64)
        self.assertFalse((self.out / "targets").exists())

    def test_04_wrong_target_identity_rejected(self):
        self.receipt["target_version"] = "1.1.23.122"
        self.set_receipt()
        with self.assertRaisesRegex(ValueError, "receipt_target_mismatch"):
            self.prepare()

    def test_05_receipt_cannot_redefine_base_pins(self):
        self.receipt["base"]["source"] = "0" * 64
        self.set_receipt()
        with self.assertRaisesRegex(ValueError, "receipt_base_pins_mismatch"):
            self.prepare()

    def test_06_archive_mutation_fail_closed(self):
        with (self.candidate / (prep.NAME + "_v9001.zip")).open("ab") as stream:
            stream.write(b"mutation")
        with self.assertRaisesRegex(Exception, "archive_CAS"):
            self.prepare()
        self.assertFalse((self.out / "targets").exists())

    def test_07_mutable_extraction_is_not_a_package_input(self):
        (self.parity / "release120/tree/foreign.py").write_text("raise RuntimeError()")
        self.prepare()
        self.assertFalse((self.out / "targets/v9001/base-v120/foreign.py").exists())
        self.assertFalse((self.out / "targets/v9001/stage-v9001/foreign.py").exists())

    def test_08_collection_lock_contention(self):
        with prep.input_collection_lock():
            with self.assertRaises(BlockingIOError):
                self.prepare()
        self.assertFalse((self.out / "targets").exists())

    def test_09_foreign_symlink_or_shared_lock_not_replaced(self):
        foreign = self.home / "foreign"
        foreign.write_bytes(b"foreign")
        lock = self.out / ".input-collection.lock"
        lock.symlink_to(foreign)
        with self.assertRaises(OSError):
            self.prepare()
        lock.unlink()
        os.link(foreign, lock)
        with self.assertRaisesRegex(ValueError, "input_lock_foreign"):
            self.prepare()
        self.assertEqual(foreign.read_bytes(), b"foreign")

    def test_10_receipt_change_during_collection(self):
        original = prep.read
        count = 0

        def mutated_read(path):
            nonlocal count
            raw = original(path)
            if path == self.candidate / "RECEIPT.json":
                count += 1
                if count == 2:
                    return raw + b" "
            return raw
        with patch.object(prep, "read", side_effect=mutated_read):
            with self.assertRaisesRegex(ValueError, "receipt_changed_during_collection"):
                self.prepare()
        self.assertFalse((self.out / "targets").exists())

    def test_11_partial_preparation_has_no_terminal_receipt_then_replays(self):
        original = prep.freeze
        count = 0

        def fail_after_file(path, raw):
            nonlocal count
            original(path, raw)
            count += 1
            if count == 5:
                raise OSError("injected_storage_failure")
        with patch.object(prep, "freeze", side_effect=fail_after_file):
            with self.assertRaisesRegex(OSError, "injected_storage_failure"):
                self.prepare()
        terminal = self.out / "targets/v9001/preparation-receipt.json"
        self.assertFalse(terminal.exists())
        self.prepare()
        self.assertTrue(terminal.exists())

    def test_12_atomic_kill_before_link_not_truncated_final(self):
        target = self.out / "atomic.bin"
        script = """import os,sys
from pathlib import Path
sys.path.insert(0,sys.argv[1])
import prepare_publication as p
p.os.link=lambda *args: os._exit(29)
p.freeze(Path(sys.argv[2]),b'complete')
"""
        result = subprocess.run([sys.executable, "-B", "-c", script, str(HERE), str(target)],
                                capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 29, result.stderr)
        self.assertFalse(target.exists())
        prep.freeze(target, b"complete")
        self.assertEqual(target.read_bytes(), b"complete")
        with self.assertRaisesRegex(ValueError, "immutable_output_conflict"):
            prep.freeze(target, b"replacement")

    def test_13_output_parent_symlink_rejected_without_external_writes(self):
        outside = self.home / "outside"
        outside.mkdir()
        (self.out / "targets").symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "output_symlink"):
            self.prepare()
        self.assertEqual(list(outside.iterdir()), [])

    def test_14_explicit_candidate_path_no_auto_latest(self):
        with self.assertRaisesRegex(ValueError, "candidate_scope_mismatch"):
            prep.prepare(SYNTHETIC_TARGET, self.parity / "release122", self.pin)

    def test_15_generated_generic_publisher_all_retained_behavior_tests(self):
        self.prepare()
        target = self.out / "targets/v9001"
        result = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "test_publication9001", "-v"],
            cwd=target, capture_output=True, text=True, timeout=120,
            env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Ran 36 tests", result.stderr)
        sys.stderr.write("\nRetained publisher tests (synthetic v9001):\n" + result.stderr)

    def repack_fixture(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as stream:
            for name, raw in sorted(self.members.items()):
                stream.writestr(name, raw)
        archive = buf.getvalue()
        self.manifest.update(package_hash=prep.sha(archive), zip_sha256=prep.sha(archive),
            files=[{"path": n, "sha256": prep.sha(b)} for n, b in sorted(self.members.items())])
        raw = prep.enc(self.manifest) + b"\n"
        (self.candidate / (prep.NAME + "_v9001.zip")).write_bytes(archive)
        (self.candidate / (prep.NAME + "_v9001_manifest.json")).write_bytes(raw)
        self.receipt["target"].update(archive=prep.sha(archive), manifest=prep.sha(raw))
        self.receipt["manifest_identity_sha256"] = prep.sha(prep.enc(self.manifest))
        self.set_receipt()

    def test_16_unknown_added_member_rejected_even_with_valid_hashes(self):
        self.members["foreign_extension.mjs"] = b"// Not vetted.\n"
        self.repack_fixture()
        with self.assertRaisesRegex(ValueError, "inventory_mismatch"):
            self.prepare()
        self.receipt["added_members"].append("foreign_extension.mjs")
        self.receipt["added_members"].sort()
        self.set_receipt()
        with self.assertRaisesRegex(ValueError, "added_members_not_vetted"):
            self.prepare()

    def test_17_missing_vetted_addition_rejected(self):
        del self.members["qf_research_profile_pins.json"]
        self.repack_fixture()
        with self.assertRaisesRegex(ValueError, "inventory_mismatch"):
            self.prepare()

    def test_18_third_original_member_change_rejected(self):
        self.members["qf_research_artifact_transport.py"] += b"\n# Foreign edit.\n"
        self.repack_fixture()
        with self.assertRaisesRegex(ValueError, "foreign_member_change"):
            self.prepare()

    def test_19_added_staged_bytes_mutation_rejected(self):
        self.prepare()
        target = self.out / "targets/v9001"
        pub = prep.module(target / "publish_worker_v9001.py")
        stage = target / "stage-v9001"
        (stage / "qf_research_profile_guard.mjs").write_bytes(b"foreign")
        with self.assertRaisesRegex(pub.Refused, "staged_source_zip_mismatch"):
            pub.staged_release(stage)


if __name__ == "__main__":
    unittest.main(verbosity=2)
