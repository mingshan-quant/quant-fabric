"""Downstream release contract against REAL isolated Git trees, no adoption.

Private review runs may set QF_COMPONENT_BUILDER to the exact read-only builder.
In the repository the default is its ordinary tools/ source. No target source
is imported, evaluated, installed or contacted. All repository data is synthetic.
"""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
BUILDER = Path(os.environ.get("QF_COMPONENT_BUILDER", ROOT/"tools/build_engineering_delivery.py"))
spec = importlib.util.spec_from_file_location("reviewed_downstream_component_builder", BUILDER)
B = importlib.util.module_from_spec(spec)
spec.loader.exec_module(B)

EXPECTED_BASE = "d1fcf7eb3272a1682fc969bea0921bdf2114e726"
TARGETS = {
    "producer/continuing_l0.py": "producer/windows_runtime/producer/continuing_l0.py",
    "producer/l0_downstream_selector_v2.py": "producer/l0_downstream_selector_v2.py",
}
# This list is the release's independently asserted consumer contract, not a
# reflection of the builder's dictionaries. Missing or extra consumers fail.
DEPENDENCIES = {
    "producer/historical_research_v1.py": "producer/windows_runtime/producer/historical_research_v1.py",
    "producer/throughput.py": "producer/windows_runtime/producer/throughput.py",
    "producer/continuing_plan.py": "producer/windows_runtime/producer/continuing_plan.py",
    "producer/input_versions.py": "producer/windows_runtime/producer/input_versions.py",
    "producer/history_runtime.py": "producer/windows_runtime/producer/history_runtime.py",
    "producer/feedback_state.py": "producer/windows_runtime/producer/feedback_state.py",
    "producer/contract_v1.py": "producer/windows_runtime/producer/contract_v1.py",
    "producer/consume_feedback.py": "producer/windows_runtime/producer/consume_feedback.py",
    "producer/refresh_hub_status.py": "producer/windows_runtime/producer/refresh_hub_status.py",
    "producer/pack_new.py": "producer/windows_runtime/producer/pack_new.py",
    "producer/result_delivery.py": "producer/windows_runtime/producer/result_delivery.py",
    "producer/l0_vectorized_v1.py": "producer/l0_vectorized_v1.py",
    "runner/research_item.py": "producer/windows_runtime/runner/research_item.py",
    "producer/supply_core.py": "producer/windows_runtime/producer/supply_core.py",
    "producer/closed_jobs_v1.py": "producer/closed_jobs_v1.py",
    "producer/l0_refinement_v1.py": "producer/l0_refinement_v1.py",
    "producer/l0_run_files_v1.py": "producer/l0_run_files_v1.py",
    "producer/loop.py": "producer/windows_runtime/producer/loop.py",
}
NEW = "producer/l0_downstream_selector_v2.py"
CL0 = "producer/continuing_l0.py"


def digest(value):
    return hashlib.sha256(value).hexdigest()


class DownstreamComponentBuild(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="qf-synthetic-downstream-")
        self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)/"repo"
        self.repo.mkdir()
        self.git("init", "-q", "--object-format=sha1")
        for key, value in (("user.name", "Synthetic Test"),
            ("user.email", "synthetic@example.invalid"), ("gc.auto", "0"),
            ("maintenance.auto", "false"), ("core.autocrlf", "false")):
            self.git("config", key, value)
        self.marker = self.repo/"MUST_NEVER_EXECUTE"
        self.old_cl0 = b"# original synthetic CL0\nraise RuntimeError('must not import')\n"
        self.dependencies = {target:("# frozen dependency "+target+"\n").encode()
                             for target in DEPENDENCIES}
        self.write(TARGETS[CL0], self.old_cl0)
        for target, raw in self.dependencies.items():
            self.write(DEPENDENCIES[target], raw)
        self.base = self.save("synthetic exact original source")
        self.current = {target:("from pathlib import Path\nPath("+repr(str(self.marker))+
            ").write_text('UNAUTHORIZED_SOURCE_EXECUTION')\n# "+target+"\n").encode()
            for target in TARGETS}
        for target, raw in self.current.items():
            self.write(TARGETS[target], raw)
        self.commit = self.save("synthetic fixed downstream release")

    def git(self, *args, input=None):
        env = dict(os.environ, GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",
                   GIT_COMMITTER_DATE="2026-01-01T00:00:00Z")
        return subprocess.check_output(["git", *args], cwd=self.repo, input=input,
                                       stderr=subprocess.PIPE, env=env).decode().strip()

    def write(self, path, raw):
        target = self.repo/path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)

    def save(self, label):
        self.git("add", "-A")
        self.git("commit", "-qm", label)
        return self.git("rev-parse", "HEAD")

    def build(self, commit=None, *, base=None):
        with patch.object(B, "L0_DOWNSTREAM_RUNTIME_BASE", self.base if base is None else base):
            return B.l0_downstream_runtime_component(self.repo, self.commit if commit is None else commit)

    def manifest(self, raw):
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            return json.loads(archive.read("COMPONENT_MANIFEST.json"))

    def test_01_fixed_contract_and_complete_member_inventory(self):
        self.assertEqual(B.L0_DOWNSTREAM_RUNTIME_BASE, EXPECTED_BASE)
        self.assertEqual(B.L0_DOWNSTREAM_RUNTIME_FILES, TARGETS)
        self.assertEqual(B.L0_DOWNSTREAM_RUNTIME_ARTIFACT, "l0_downstream_runtime_v1.zip")
        raw = self.build()
        self.assertLessEqual(len(raw), 50000)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            self.assertEqual(set(archive.namelist()), set(TARGETS)|{"COMPONENT_MANIFEST.json"})
            self.assertEqual(len(archive.infolist()), 3)
            for target in TARGETS:
                self.assertEqual(archive.read(target), self.current[target])
            m = json.loads(archive.read("COMPONENT_MANIFEST.json"))
            self.assertEqual((m["source_commit"], m["previous_source_commit"]), (self.commit, self.base))
            self.assertEqual(m["component_id"], "l0_downstream_runtime_v1")
            self.assertEqual(m["artifact_name"], "l0_downstream_runtime_v1.zip")
            self.assertEqual(m["schema_version"], 1)
            self.assertEqual(m["stage"], "FIXED_COMPONENT_NOT_FIELD_ADOPTION")
            self.assertEqual(m["default_runtime_effect"], "NONE_BUILD_ONLY_NO_AUTOINSTALL")
            self.assertEqual(m["adoption"], "ORIGINAL_SINGLE_WRITER_NO_CHILD_ALL_PINS_CAS")
            self.assertEqual(m["required_companion_dependencies"], {})
            self.assertIn("LAYOUT_AWARE_CODE_ONLY", m["rollback"])
            self.assertIn("charges/outbox", m["rollback"])
            self.assertEqual(set(m["protected"]), {"214", "Host", "Guard", "native_bot", "all_financial_switches"})
            for info in archive.infolist():
                self.assertEqual((info.date_time, info.create_system, info.external_attr>>16, info.compress_type),
                    ((1980, 1, 1, 0, 0, 0), 3, 0o100600, zipfile.ZIP_DEFLATED))
        self.assertFalse(self.marker.exists(), "release construction evaluated an untrusted source")

    def test_02_cl0_exact_old_cas_selector_create_and_all18_pins(self):
        m = self.manifest(self.build())
        self.assertEqual(set(m["files"]), set(TARGETS))
        for target, path in TARGETS.items():
            new = self.current[target]
            expected = {"git_relative_path":path, "bytes":len(new), "sha256":digest(new), "allow_same_bytes":True,
                "operation":"create_if_absent" if target == NEW else "replace_cas",
                "old_bytes":None if target == NEW else len(self.old_cl0),
                "old_sha256":None if target == NEW else digest(self.old_cl0)}
            self.assertEqual(m["files"][target], expected)
        self.assertEqual(len(DEPENDENCIES),18)
        expected = {target:{"git_relative_path":path, "bytes":len(self.dependencies[target]),
            "sha256":digest(self.dependencies[target])} for target,path in DEPENDENCIES.items()}
        self.assertEqual(m["unchanged_dependencies"], expected)
        self.assertFalse(set(m["unchanged_dependencies"]) & set(TARGETS))

    def test_03_deterministic_fixed_tree_ignores_dirty_later_head_and_untracked_secrets(self):
        expected = self.build()
        self.write(TARGETS[CL0], b"# different later committed CL0\n")
        self.save("later head must not be built")
        for name in ("keys/DO_NOT_PACKAGE", "state/continuation.json", "extra.py", ".gitignore"):
            self.write(name, b"keys/\nstate/\n")
        path = self.repo/TARGETS[NEW]
        path.unlink()
        path.symlink_to("missing.synthetic")
        self.assertEqual(self.build(), expected)
        self.assertEqual(self.build(), expected)
        self.assertFalse(self.marker.exists())

    def test_04_bad_commit_or_base_syntax_rejects_before_any_git(self):
        for bad in ("main", "HEAD", self.commit[:12], "F"*40, "", True, None, 1, b"a"*40):
            with self.subTest(commit=bad), patch.object(B.subprocess,"check_output") as child:
                with self.assertRaisesRegex(ValueError,"fixed_commit_required"):
                    B.l0_downstream_runtime_component(self.repo,bad)
                child.assert_not_called()
        for bad in ("main", "", True, "A"*40):
            with self.subTest(base=bad), patch.object(B.subprocess,"check_output") as child:
                with self.assertRaisesRegex(ValueError,"fixed_base_commit_required"):
                    self.build(base=bad)
                child.assert_not_called()

    def test_05_tree_blob_tag_and_unknown_oid_do_not_dereference_to_commit(self):
        self.git("tag","-a","synthetic","-m","synthetic")
        invalid = [self.git("rev-parse",self.commit+"^{tree}"),
            self.git("rev-parse",self.commit+":"+TARGETS[CL0]),
            self.git("rev-parse","refs/tags/synthetic")]
        for oid in invalid:
            with self.subTest(oid=oid), self.assertRaisesRegex(ValueError,"commit_required"):
                self.build(oid)
        with self.assertRaises(subprocess.CalledProcessError):
            self.build("f"*40)

    def test_06_unrelated_commit_and_replace_ref_cannot_fake_ancestry(self):
        tree = self.git("rev-parse", self.commit+"^{tree}")
        unrelated = self.git("commit-tree", tree, input=b"unrelated root\n")
        related = self.git("commit-tree", tree, "-p", self.base, input=b"replacement ancestor\n")
        self.git("replace", unrelated, related)
        with self.assertRaisesRegex(ValueError,"base_not_ancestor"):
            self.build(unrelated)

    def test_07_replace_ref_cannot_substitute_fixed_source(self):
        expected = self.build()
        self.write(TARGETS[NEW], b"# substituted selector must not leak into original\n")
        substitute = self.save("substitute source")
        self.git("replace", self.commit, substitute)
        self.assertEqual(self.build(), expected)

    def test_08_each_target_missing_symlink_or_tree_is_rejected(self):
        for target,path in TARGETS.items():
            physical=self.repo/path
            physical.unlink()
            missing=self.save("missing target "+target)
            with self.subTest(target=target,kind="missing"), self.assertRaisesRegex(ValueError,"regular_blob"):
                self.build(missing)
            physical.symlink_to("missing.synthetic")
            linked=self.save("symlink target "+target)
            with self.subTest(target=target,kind="symlink"), self.assertRaisesRegex(ValueError,"regular_blob"):
                self.build(linked)
            physical.unlink();physical.mkdir();(physical/"child").write_bytes(b"tree not source")
            tree=self.save("tree target "+target)
            with self.subTest(target=target,kind="tree"), self.assertRaisesRegex(ValueError,"regular_blob"):
                self.build(tree)
            (physical/"child").unlink();physical.rmdir();self.write(path,self.current[target]);self.save("restore target")

    def test_09_existing_selector_at_base_cannot_be_reclassified_create(self):
        with self.assertRaisesRegex(ValueError,"new_path_already_exists"):
            self.build(base=self.commit)

    def test_10_every_frozen_dependency_drift_is_rejected(self):
        for target,path in DEPENDENCIES.items():
            self.write(path,b"# incompatible dependency\n")
            changed=self.save("change frozen dependency "+target)
            with self.subTest(dependency=target), self.assertRaisesRegex(ValueError,"dependency_changed"):
                self.build(changed)
            self.write(path,self.dependencies[target]);self.save("restore dependency "+target)

    def test_11_missing_or_nonregular_dependency_cannot_be_silently_omitted(self):
        path=DEPENDENCIES["producer/closed_jobs_v1.py"]
        physical=self.repo/path;physical.unlink();missing=self.save("missing closed reader")
        with self.assertRaisesRegex(ValueError,"regular_blob"):
            self.build(missing)
        physical.symlink_to("missing.synthetic");linked=self.save("linked closed reader")
        with self.assertRaisesRegex(ValueError,"regular_blob"):
            self.build(linked)

    def test_12_each_source_accepts_50000_but_rejects_empty_and_50001(self):
        for target,path in TARGETS.items():
            accepted=b"#"+b"x"*49998+b"\n"
            self.write(path,accepted);at=self.save("source exactly50000 "+target)
            with zipfile.ZipFile(io.BytesIO(self.build(at))) as archive:
                self.assertEqual(archive.read(target),accepted)
            for raw in (b"",b"x"*50001):
                self.write(path,raw);outside=self.save("outside source size "+target)
                with self.subTest(target=target,size=len(raw)), self.assertRaisesRegex(ValueError,"source_bound"):
                    self.build(outside)
            self.write(path,self.current[target]);self.save("restore bounded source")

    def test_13_combined_incompressible_archive_is_rejected_without_truncation(self):
        for target,path in TARGETS.items():
            self.write(path,hashlib.shake_256(target.encode()).digest(40000))
        commit=self.save("each source fits but combined zip exceeds50000")
        with self.assertRaisesRegex(ValueError,"artifact_bound"):
            self.build(commit)

    def test_14_git_blob_identity_is_checked_against_returned_bytes(self):
        original=B.subprocess.check_output
        def corrupt(command,*args,**kwargs):
            raw=original(command,*args,**kwargs)
            return raw+b"tampered" if command[2:4] == ["cat-file","blob"] else raw
        with patch.object(B.subprocess,"check_output",side_effect=corrupt):
            with self.assertRaisesRegex(ValueError,"source_identity"):
                self.build()

    def test_15_no_arbitrary_files_installer_or_override_api(self):
        with self.assertRaises(TypeError):
            B.l0_downstream_runtime_component(self.repo,self.commit,files={"evil.py":"unrelated"})
        self.assertFalse(self.marker.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
