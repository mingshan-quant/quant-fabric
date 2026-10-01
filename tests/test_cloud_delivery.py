"""Offline synthetic packets and temporary Git only; no Hub or production imports."""
from contextlib import redirect_stdout
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location("cloud_delivery",
    Path(__file__).resolve().parents[1] / "tools/cloud_delivery.py")
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)


class PacketTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.packet = self.base / "packet"
        self.packet.mkdir()
        self.task = "cloud-step4-fixture"
        self.commit = "a" * 40
        self.manifest = {"schema": C.SCHEMA, "repository": C.REPOSITORY,
                         "repository_id": C.REPOSITORY_ID, "task_id": self.task,
                         "commit": self.commit, "tree": "b" * 40,
                         "scope": "engineering_custody_only", "production_execution": False,
                         "files": []}
        for name in C.PATHS:
            target = self.packet / name
            target.parent.mkdir(parents=True, exist_ok=True)
            body = b"synthetic offline input\n"
            target.write_bytes(body)
            self.manifest["files"].append({"path": name, "sha256": C.sha(body), "size_bytes": len(body)})
        self.save()

    def save(self):
        raw = json.dumps(self.manifest).encode()
        (self.packet / "manifest.json").write_bytes(raw)
        self.digest = hashlib.sha256(raw).hexdigest()

    def verify(self):
        return C.verify(self.packet, self.task, self.commit, self.digest)

    def test_valid_packet_is_custody_only(self):
        result = self.verify()
        self.assertEqual(result["verified_files"], len(C.PATHS))
        for key in ("hub_receipt", "production_execution", "independent_acceptance"):
            self.assertIs(result[key], False)

    def test_same_size_mutation_fails(self):
        (self.packet / C.PATHS[0]).write_bytes(b"Synthetic offline input\n")
        with self.assertRaisesRegex(ValueError, "FILE_HASH_MISMATCH"):
            self.verify()

    def test_manifest_needs_external_pin(self):
        self.manifest["task_id"] = "other"
        old_pin = self.digest
        self.save()
        with self.assertRaisesRegex(ValueError, "MANIFEST_HASH_MISMATCH"):
            C.verify(self.packet, self.task, self.commit, old_pin)

    def test_wrong_task_commit_and_repository_rejected(self):
        for key, value in (("task_id", "other"), ("commit", "c" * 40),
                           ("repository_id", 1400610610)):
            old = self.manifest[key]
            self.manifest[key] = value
            self.save()
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.verify()
            self.manifest[key] = old

    def test_paths_traversal_absolute_duplicates_and_added_files_rejected(self):
        for path in ("../outside", "/etc/passwd", C.PATHS[1]):
            self.manifest["files"][0]["path"] = path
            self.save()
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "FILE_SET_MISMATCH"):
                self.verify()

    def test_symlink_file_and_directory_rejected(self):
        target = self.packet / C.PATHS[0]
        outside = self.base / "outside"
        outside.write_bytes(target.read_bytes())
        target.unlink()
        target.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "SYMLINK_PATH"):
            self.verify()
        target.unlink()
        target.write_bytes(outside.read_bytes())
        (self.packet / "extra-dir").symlink_to(self.base, target_is_directory=True)
        with self.assertRaisesRegex(ValueError, "SYMLINK_PATH"):
            self.verify()

    def test_missing_and_unexpected_file_rejected(self):
        target = self.packet / C.PATHS[0]
        body = target.read_bytes()
        target.unlink()
        with self.assertRaises(FileNotFoundError):
            self.verify()
        target.write_bytes(body)
        (self.packet / "unexpected").write_bytes(b"extra")
        with self.assertRaisesRegex(ValueError, "UNEXPECTED_PACKET_FILES"):
            self.verify()

    def test_size_bool_and_production_scope_rejected(self):
        self.manifest["files"][0]["size_bytes"] = True
        self.save()
        with self.assertRaisesRegex(ValueError, "INVALID_FILE_SIZE"):
            self.verify()
        self.manifest["files"][0]["size_bytes"] = 23
        self.manifest["production_execution"] = True
        self.save()
        with self.assertRaisesRegex(ValueError, "SCOPE_MISMATCH"):
            self.verify()

    def test_cli_failure_nonzero_and_no_untrusted_content_echo(self):
        self.manifest["task_id"] = "untrusted-sensitive-value"
        self.save()
        output = io.StringIO()
        with redirect_stdout(output):
            code = C.main(["verify", "--packet", str(self.packet), "--task", self.task,
                           "--commit", self.commit, "--manifest-sha256", self.digest])
        self.assertEqual(code, 1)
        self.assertNotIn("untrusted-sensitive-value", output.getvalue())


class CommittedPacketTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.repo = self.base / "clone"
        self.repo.mkdir()
        self.git("init", "-q")
        for name in C.PATHS:
            target = self.repo / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(b"committed bytes\n")
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "-qm", "offline fixture")
        self.commit = self.git("rev-parse", "HEAD").decode().strip()

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], stderr=subprocess.DEVNULL)

    def test_pack_uses_commit_not_dirty_files_and_is_reproducible(self):
        (self.repo / C.PATHS[0]).write_bytes(b"dirty input is excluded\n")
        out1, out2 = [self.base / ".work" / name for name in ("one", "two")]
        one = C.pack(self.repo, self.commit, "fixture", out1)
        two = C.pack(self.repo, self.commit, "fixture", out2)
        self.assertEqual(one["manifest_sha256"], two["manifest_sha256"])
        self.assertEqual((out1 / C.PATHS[0]).read_bytes(), b"committed bytes\n")

    def test_existing_output_and_outside_scope_refused_without_write(self):
        out = self.base / ".work" / "one"
        C.pack(self.repo, self.commit, "fixture", out)
        with self.assertRaisesRegex(ValueError, "OUTPUT_ALREADY_EXISTS"):
            C.pack(self.repo, self.commit, "fixture", out)
        outside = self.base / "production"
        with self.assertRaisesRegex(ValueError, "OUTPUT_OUTSIDE_WORKSPACE"):
            C.pack(self.repo, self.commit, "fixture", outside)
        self.assertFalse(outside.exists())

    def test_committed_symlink_refused_before_output(self):
        target = self.repo / C.PATHS[0]
        target.unlink()
        target.symlink_to("outside")
        self.git("add", ".")
        self.git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                 "commit", "-qm", "symlink fixture")
        out = self.base / ".work" / "one"
        with self.assertRaisesRegex(ValueError, "COMMITTED_FILE_MISSING_OR_UNSAFE"):
            C.pack(self.repo, "HEAD", "fixture", out)
        self.assertFalse(out.exists())


if __name__ == "__main__":
    unittest.main()
