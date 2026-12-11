from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory
import unittest

from tools import hub_release_source as hub
from tools.repository_layout import GitSource, LayoutError, apply


class HubSourceRelease(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q")
        self.git("config", "user.email", "hub-source@example.invalid")
        self.git("config", "user.name", "Hub source fixture")
        self.logical = "executor/live_ctl.py"
        self.physical = "qf/execution/live_ctl.py"
        file = self.repo / self.logical
        file.parent.mkdir()
        self.body = b"# pinned release input\n"
        file.write_bytes(self.body)
        file.chmod(0o755)
        self.git("add", ".")
        self.git("commit", "-qm", "original layout")
        self.parent = self.git("rev-parse", "HEAD")
        self.rules = [(self.logical, self.physical)]
        apply(self.repo, self.rules)
        self.git("commit", "-qm", "relocated layout")
        self.relocated = self.git("rev-parse", "HEAD")
        self.financial_source = "f" * 40
        self.profile_pin = "b" * 64
        self.template = json.dumps({
            "tag": "existing-release",
            "source_commit": self.financial_source,
            "execution_source_commit": self.parent,
            "runtime_financial_profile_separate": True,
            "live_prepare_profile_sha256": self.profile_pin,
            "files": {self.logical: sha256(self.body).hexdigest(), hub.PROFILE: self.profile_pin},
            "component_sources": {self.logical: self.parent},
        }).encode()
        self.pin = sha256(self.template).hexdigest()

    def git(self, *args):
        return subprocess.check_output(["git", "-C", str(self.repo), *args], text=True).strip()

    def test_relocated_hub_build_retains_installer_members_and_binds_the_actual_commit(self):
        original, relocated = self.root / "original", self.root / "relocated"
        hub.build(GitSource(self.repo, self.parent, ()), self.template, self.pin, "first", original)
        # Git objects, not uncommitted data in an old-layout view, supply the archive.
        (self.repo / self.physical).write_bytes(b"uncommitted")
        hub.build(GitSource(self.repo, self.relocated, self.rules), self.template, self.pin, "second", relocated)
        self.assertEqual((original / "source.tar").read_bytes(), (relocated / "source.tar").read_bytes())
        with tarfile.open(relocated / "source.tar") as archive:
            member, = archive.getmembers()
            self.assertEqual((member.name, member.mode), (self.logical, 0o755))
            self.assertEqual(archive.extractfile(member).read(), self.body)
        expected = json.loads((original / hub.MANIFEST).read_bytes())
        manifest = json.loads((relocated / hub.MANIFEST).read_bytes())
        self.assertEqual(manifest["files"], expected["files"])
        self.assertEqual(expected["execution_source_commit"], self.parent)
        self.assertEqual(manifest["execution_source_commit"], self.relocated)
        self.assertEqual(manifest["source_commit"], self.financial_source)
        self.assertEqual(manifest["files"][hub.PROFILE], self.profile_pin)
        self.assertEqual(manifest["component_sources"], {self.logical: self.relocated})
        origins = json.loads((relocated / "SOURCE_ORIGINS.json").read_bytes())
        self.assertEqual(origins["files"][self.logical]["git_path"], self.physical)

    def test_wrong_baseline_pin_and_missing_map_leave_no_release(self):
        output = self.root / "output"
        relocated = GitSource(self.repo, self.relocated, self.rules)
        with self.assertRaisesRegex(ValueError, "baseline manifest hash mismatch"):
            hub.build(relocated, self.template, "0" * 64, "release", output)
        with self.assertRaisesRegex(LayoutError, "no Git source"):
            hub.build(GitSource(self.repo, self.relocated, ()), self.template, self.pin, "release", output)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
