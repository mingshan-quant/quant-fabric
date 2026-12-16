import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
SOURCES = (ROOT / "runtime/hub", ROOT / "deploy/hub/bin")
BOOTSTRAP, = [p for p in (d / "qf_live_development.py" for d in SOURCES) if p.is_file()]
PUBLISHER = "a" * 40
FINANCIAL = "b" * 40
DIGEST = "c" * 64
EXECUTOR = """DEVELOPMENT = 'development'

class Controller:
    def __init__(self, *, root):
        self.root = root

    def register_holdout(self, source, freeze, *, kind):
        return dict(action='register', source=source, freeze=freeze, kind=kind, **self.deployment())

    def holdout_receipt(self, source, digest, evaluation, *, kind):
        return dict(action='receipt', source=source, digest=digest, evaluation=evaluation,
                    kind=kind, **self.deployment())
"""
HARNESS = """import functools, json, os, runpy, sys
from pathlib import Path
entry = runpy.run_path(sys.argv[1])
run = entry['run']
run.__globals__['checked_release'] = functools.partial(entry['checked_release'], owner=os.geteuid())
print(json.dumps(run(sys.argv[3:], root=Path(sys.argv[2]))))
"""


def hashed(raw):
    return hashlib.sha256(raw).hexdigest()


class DevelopmentPublisher(unittest.TestCase):
    def setUp(self):
        self.bootstrap = runpy.run_path(str(BOOTSTRAP))
        temporary = tempfile.TemporaryDirectory(dir=Path.home().resolve())
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.release = self.root / self.bootstrap["RELEASES"] / "candidate"
        self.pointer = self.root / self.bootstrap["CONFIG"]
        self.pointer.parent.mkdir(parents=True)
        self.manifest = self.release / self.bootstrap["MANIFEST"]
        self.files = {
            "executor/__init__.py": b"\n",
            "executor/live_ctl.py": EXECUTOR.encode(),
            "executor/freqtrade_consumer.py": b"\n",
            "executor/live_first_entry_v1.py": b"\n",
            "executor/engineering_source_v1.py": b"\n",
            "producer/__init__.py": b"\n",
            "tools/build_input_support.py": b"\n",
            "live-profile.json": json.dumps({"source_commit": FINANCIAL}).encode(),
        }
        for name, raw in self.files.items():
            target = self.release / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
        self.manifest_doc = {
            "files": {name: hashed(raw) for name, raw in self.files.items()},
            "component_sources": {name: PUBLISHER for name in self.files if name.endswith(".py")},
            "source_commit": FINANCIAL,
            "execution_source_commit": PUBLISHER,
            "runtime_financial_profile_separate": True,
        }
        self.publish_fixture()

    def publish_fixture(self):
        raw = json.dumps(self.manifest_doc).encode()
        self.manifest.write_bytes(raw)
        self.pointer.write_text(json.dumps({"release": self.release.name, "manifest_sha256": hashed(raw)}))

    def checked(self):
        return self.bootstrap["checked_release"](self.root, owner=os.geteuid())

    def invoke(self, script, *args):
        return subprocess.run([sys.executable, "-I", "-B", "-c", script,
                               str(BOOTSTRAP), str(self.root), *args], text=True, capture_output=True)

    def test_two_commands_do_not_use_shared_deployment(self):
        shared = self.pointer.with_name("live_deployment.json")
        shared.write_bytes(b"shared declaration deliberately outside this contract")
        for args in (("check",), ("register", DIGEST), ("receipt", DIGEST, DIGEST)):
            with self.subTest(command=args[0]):
                result = self.invoke(HARNESS, *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                data = json.loads(result.stdout)
                if args[0] == "check":
                    self.assertEqual(data["publisher_source"], PUBLISHER)
                else:
                    self.assertEqual(data["action"], args[0])
                    self.assertEqual(data["source"], PUBLISHER)
                    self.assertEqual(data["source_commit"], FINANCIAL)
                    self.assertEqual(data["release_root"], str(self.release))
                self.assertEqual(shared.read_bytes(), b"shared declaration deliberately outside this contract")

    def test_rejects_other_command_and_digest_before_reading_files(self):
        self.pointer.unlink()
        for args in ([], ["off"], ["register", "../object"], ["receipt", DIGEST]):
            with self.subTest(args=args), self.assertRaisesRegex(ValueError, "publisher_arguments"):
                self.bootstrap["run"](args, root=self.root)

    def test_rejects_changed_file_and_unlisted_module(self):
        path = self.release / "executor/live_ctl.py"
        path.write_bytes(b"new bytes")
        with self.assertRaisesRegex(ValueError, "publisher_member_pin"):
            self.checked()
        path.write_bytes(self.files["executor/live_ctl.py"])
        (path.parent / "unlisted.py").write_bytes(b"\n")
        with self.assertRaisesRegex(ValueError, "publisher_unlisted_file"):
            self.checked()

    def test_rejects_manifest_replacement_before_load(self):
        self.manifest.write_bytes(self.manifest.read_bytes() + b" ")
        with self.assertRaisesRegex(ValueError, "publisher_manifest_pin"):
            self.checked()

    def test_rejects_linked_source_and_writable_parent(self):
        path = self.release / "executor/live_ctl.py"
        original = self.root / "original.py"
        original.write_bytes(path.read_bytes())
        path.unlink()
        path.symlink_to(original)
        with self.assertRaises(OSError):
            self.checked()
        path.unlink()
        path.write_bytes(original.read_bytes())
        path.parent.chmod(0o775)
        with self.assertRaisesRegex(ValueError, "publisher_parent"):
            self.checked()

    def test_rejects_mixed_source_and_financial_profile(self):
        self.manifest_doc["component_sources"]["executor/live_ctl.py"] = "d" * 40
        self.publish_fixture()
        with self.assertRaisesRegex(ValueError, "publisher_sources"):
            self.checked()
        self.manifest_doc["component_sources"]["executor/live_ctl.py"] = PUBLISHER
        self.manifest_doc["source_commit"] = "e" * 40
        self.publish_fixture()
        with self.assertRaisesRegex(ValueError, "publisher_financial_profile"):
            self.checked()

    def test_rejects_changed_selection_after_loading_code(self):
        harness = """import functools, hashlib, json, os, runpy, sys
from pathlib import Path
entry = runpy.run_path(sys.argv[1])
root = Path(sys.argv[2])
checked = functools.partial(entry['checked_release'], owner=os.geteuid())
entry['run'].__globals__['checked_release'] = checked
selected = checked(root)
with entry['_controller'](root, selected) as (controller, _):
    manifest = selected[0] / entry['MANIFEST']
    updated = manifest.read_bytes() + b' '
    manifest.write_bytes(updated)
    pointer = root / entry['CONFIG']
    value = json.loads(pointer.read_bytes())
    value['manifest_sha256'] = hashlib.sha256(updated).hexdigest()
    pointer.write_text(json.dumps(value))
    controller.deployment()
"""
        result = self.invoke(harness)
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertTrue(result.stderr.rstrip().endswith("ValueError: publisher_selection_changed"), result.stderr)
