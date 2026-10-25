"""Provenance and size boundaries of the nonsecret fixed client build."""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("build_delivery", ROOT / "tools/build_engineering_delivery.py")
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)


class Build(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve(); self.repo = self.root / "repo"; self.repo.mkdir()
        self.git("init", "-q"); self.git("config", "user.name", "Synthetic")
        self.git("config", "user.email", "synthetic@example.invalid")
        # This disposable fixture must not leave background Git maintenance
        # writing objects while TemporaryDirectory performs its final cleanup.
        self.git("config", "gc.auto", "0")
        self.git("config", "maintenance.auto", "false")
        for name in module.CLIENT_FILES:
            p = self.repo / name; p.parent.mkdir(parents=True, exist_ok=True); p.write_text("# SYNTHETIC\n")
        p = self.repo / "producer/source_file_policy.template.json"
        p.write_text(json.dumps({"source_commit": "BUILD", "policy_state": "AWAITING_INVENTORY"}))
        self.git("add", "."); self.git("commit", "-qm", "SYNTHETIC")
        self.commit = self.git("rev-parse", "HEAD").strip()
        self.compat = b'{"schema_version":1,"no_order_sent":true}'

    def git(self, *args):
        return subprocess.check_output(["git", *args], cwd=self.repo, text=True)

    def build(self, name="out"):
        return module.build(self.repo, self.root / name, self.commit, self.compat)

    def test_reproducible_exact_commit_not_dirty_worktree(self):
        a = self.build("a")
        (self.repo / module.CLIENT_FILES[1]).write_text("different uncommitted bytes")
        b = self.build("b"); self.assertEqual(a, b)
        self.assertEqual((self.root / "a/engineering_client_v1.zip").read_bytes(),
                         (self.root / "b/engineering_client_v1.zip").read_bytes())
        with zipfile.ZipFile(self.root / "b/engineering_client_v1.zip") as z:
            self.assertEqual(z.read(module.CLIENT_FILES[1]), b"# SYNTHETIC\n")
            m = json.loads(z.read("CLIENT_MANIFEST.json")); self.assertEqual(m["source_commit"], self.commit)
            self.assertEqual(set(m["files"]), set(module.CLIENT_FILES))
        self.assertEqual(json.loads((self.root / "a/source_file_policy.json").read_bytes())["source_commit"], self.commit)

    def test_create_only_no_overwrite(self):
        self.build()
        with self.assertRaisesRegex(ValueError, "create_only"):
            self.build()

    def test_floating_or_unknown_commit_refused(self):
        with self.assertRaisesRegex(ValueError, "fixed_commit"):
            module.build(self.repo, self.root / "out", "main", self.compat)
        with self.assertRaises(subprocess.CalledProcessError):
            module.build(self.repo, self.root / "out", "a" * 40, self.compat)
        self.assertFalse((self.root / "out").exists())

    def test_unverified_or_ordering_compatibility_refused(self):
        for body in (b'{}', b'{"schema_version":1,"no_order_sent":false}'):
            with self.assertRaisesRegex(ValueError, "compatibility"):
                module.build(self.repo, self.root / "out", self.commit, body)

    def test_per_artifact_limit_refuses_complete_build(self):
        (self.repo / module.CLIENT_FILES[1]).write_bytes(b"x" * 50001)
        self.git("add", "."); self.git("commit", "-qm", "oversized")
        with self.assertRaisesRegex(ValueError, "byte_limit"):
            module.build(self.repo, self.root / "out", self.git("rev-parse", "HEAD").strip(), self.compat)
        self.assertFalse((self.root / "out").exists())


class ProducerCoreBuild(unittest.TestCase):
    setUp = Build.setUp
    git = Build.git

    def core_fixture(self):
        import hashlib
        names = ("producer/loop.py", "producer/consume_feedback.py", "producer/pack_new.py",
                 "producer/refresh_hub_status.py", "producer/supply_core.py", "runner/research_item.py",
                 "runner/loop_once.cmd", "runner/run-loop-hidden.vbs")
        rows = []
        for name in names:
            raw = ("# SYNTHETIC " + name + "\n").encode()
            path = "producer/windows_runtime/" + name
            dest = self.repo / path; dest.parent.mkdir(parents=True, exist_ok=True); dest.write_bytes(raw)
            create = name == "producer/supply_core.py"
            rows.append({"deployment_relative_path": name, "git_relative_path": path,
                         "new_bytes": len(raw), "new_sha256": hashlib.sha256(raw).hexdigest(),
                         "old_bytes": None if create else 1, "old_sha256": None if create else "a"*64,
                         "operation": "create_if_absent" if create else "replace_cas"})
        base = self.repo / "producer/windows_runtime"
        (base / "STARTUP_ADOPTION.json").write_text("{}")
        (base / "README.md").write_text("# SYNTHETIC adoption\n")
        return {"schema_version": 1, "runtime_files": rows}, set(names)

    def commit_manifest(self, manifest):
        (self.repo / "producer/windows_runtime/release_template.json").write_text(json.dumps(manifest))
        self.git("add", "."); self.git("commit", "-qm", "SYNTHETIC core", "--allow-empty")
        return self.git("rev-parse", "HEAD").strip()

    def test_core_exact_commit_eight_members_and_reproducibility(self):
        import hashlib
        manifest, names = self.core_fixture(); commit = self.commit_manifest(manifest)
        first = module.producer_core(self.repo, commit)
        (self.repo / manifest["runtime_files"][0]["git_relative_path"]).write_text("DIRTY NOT RELEASED")
        self.assertEqual(first, module.producer_core(self.repo, commit))
        self.assertLessEqual(len(first), 50000)
        with zipfile.ZipFile(io.BytesIO(first)) as z:
            self.assertEqual(set(z.namelist()), names | {"CORE_MANIFEST.json", "STARTUP_ADOPTION.json", "ADOPTION.md"})
            frozen = json.loads(z.read("CORE_MANIFEST.json"))
            self.assertEqual(frozen["source_commit"], commit)
            self.assertEqual(frozen["stage"], "FIXED_RELEASE_NOT_FIELD_ADOPTION")
            for row in manifest["runtime_files"]:
                self.assertEqual(hashlib.sha256(z.read(row["deployment_relative_path"])).hexdigest(), row["new_sha256"])

    def test_input_helper_is_the_only_allowed_ninth_member(self):
        import copy, hashlib
        manifest, names = self.core_fixture()
        name = "producer/input_versions.py"
        raw = b"# SYNTHETIC bounded input helper\n"
        path = "producer/windows_runtime/" + name
        (self.repo / path).write_bytes(raw)
        row = {"deployment_relative_path": name, "git_relative_path": path,
               "new_bytes": len(raw), "new_sha256": hashlib.sha256(raw).hexdigest(),
               "old_bytes": None, "old_sha256": None, "operation": "create_if_absent"}
        manifest["runtime_files"].append(row)
        commit = self.commit_manifest(manifest)
        with zipfile.ZipFile(io.BytesIO(module.producer_core(self.repo, commit))) as z:
            self.assertEqual(set(z.namelist()), names | {name, "CORE_MANIFEST.json", "STARTUP_ADOPTION.json", "ADOPTION.md"})
            self.assertEqual(z.read(name), raw)
        for extra in (row, dict(row, deployment_relative_path="producer/extra.py")):
            changed = copy.deepcopy(manifest); changed["runtime_files"].append(extra)
            with self.assertRaisesRegex(ValueError, "core_exact_paths"):
                module.producer_core(self.repo, self.commit_manifest(changed))
        row["old_sha256"] = "f"*64
        with self.assertRaisesRegex(ValueError, "core_cas_operation"):
            module.producer_core(self.repo, self.commit_manifest(manifest))

    def test_core_tree_object_and_floating_ref_refused(self):
        manifest, _ = self.core_fixture(); commit = self.commit_manifest(manifest)
        tree = self.git("rev-parse", commit + "^{tree}").strip()
        with self.assertRaisesRegex(ValueError, "commit_object_required"):
            module.producer_core(self.repo, tree)
        with self.assertRaisesRegex(ValueError, "fixed_commit_required"):
            module.producer_core(self.repo, "main")

    def test_named_result_helper_and_unchanged_input_dependency(self):
        import hashlib
        manifest, names = self.core_fixture()
        name = "producer/result_delivery.py"
        raw = b"# SYNTHETIC finite result transport\n"
        path = "producer/windows_runtime/" + name
        (self.repo / path).write_bytes(raw)
        manifest["runtime_files"].append({"deployment_relative_path": name,
            "git_relative_path": path, "new_bytes": len(raw),
            "new_sha256": hashlib.sha256(raw).hexdigest(), "old_bytes": None,
            "old_sha256": None, "operation": "create_if_absent"})
        manifest["unchanged_required_dependencies"] = [{"path": "producer/input_versions.py",
            "bytes": 42, "sha256": "b"*64}]
        commit = self.commit_manifest(manifest)
        with zipfile.ZipFile(io.BytesIO(module.producer_core(self.repo, commit))) as z:
            self.assertEqual(set(z.namelist()), names | {name, "CORE_MANIFEST.json",
                "STARTUP_ADOPTION.json", "ADOPTION.md"})
            frozen = json.loads(z.read("CORE_MANIFEST.json"))
            self.assertEqual(frozen["unchanged_required_dependencies"],
                             manifest["unchanged_required_dependencies"])

    def test_core_missing_ninth_duplicate_and_outside_path_refused(self):
        import copy
        manifest, _ = self.core_fixture()
        variants = []
        missing = copy.deepcopy(manifest); missing["runtime_files"].pop(); variants.append(missing)
        ninth = copy.deepcopy(manifest); extra = dict(ninth["runtime_files"][0],
            deployment_relative_path="state/research_control.json",
            git_relative_path="producer/windows_runtime/state/research_control.json")
        ninth["runtime_files"].append(extra); variants.append(ninth)
        duplicate = copy.deepcopy(manifest); duplicate["runtime_files"][-1] = duplicate["runtime_files"][0]; variants.append(duplicate)
        outside = copy.deepcopy(manifest); outside["runtime_files"][0]["deployment_relative_path"] = "../outside.py"; variants.append(outside)
        for changed in variants:
            with self.subTest(paths=[r["deployment_relative_path"] for r in changed["runtime_files"]]):
                commit = self.commit_manifest(changed)
                with self.assertRaisesRegex(ValueError, "core_exact_paths"):
                    module.producer_core(self.repo, commit)

    def test_core_cas_operations_and_old_identity_required(self):
        import copy
        manifest, _ = self.core_fixture()
        for index, changes in ((0, {"operation":"overwrite"}), (0, {"old_sha256":None}),
                               (0, {"old_bytes":True}), (0, {"old_bytes":0}),
                               (4, {"operation":"replace_cas"}), (4, {"old_bytes":1})):
            changed=copy.deepcopy(manifest);changed["runtime_files"][index].update(changes)
            commit=self.commit_manifest(changed)
            with self.subTest(changes=changes), self.assertRaisesRegex(ValueError, "core_cas_operation"):
                module.producer_core(self.repo,commit)

    def test_core_wrong_git_mapping_or_source_hash_refused(self):
        import copy
        manifest,_=self.core_fixture()
        for key,value,code in (("git_relative_path","tools/other.py","core_fixed_path"),
                               ("new_sha256","f"*64,"core_source_hash"),("new_bytes",999,"core_source_hash")):
            changed=copy.deepcopy(manifest);changed["runtime_files"][0][key]=value
            commit=self.commit_manifest(changed)
            with self.subTest(key=key),self.assertRaisesRegex(ValueError,code):
                module.producer_core(self.repo,commit)

    def test_adopted_supply_core_can_use_explicit_replace_cas(self):
        manifest, _ = self.core_fixture()
        row = next(r for r in manifest["runtime_files"]
                   if r["deployment_relative_path"] == "producer/supply_core.py")
        row.update(operation="replace_cas", old_bytes=21857, old_sha256="b"*64)
        commit = self.commit_manifest(manifest)
        with zipfile.ZipFile(io.BytesIO(module.producer_core(self.repo, commit))) as z:
            frozen = json.loads(z.read("CORE_MANIFEST.json"))
        self.assertEqual(frozen["runtime_files"], manifest["runtime_files"])
        self.assertEqual(frozen["source_commit"], commit)

    def test_same_pins_keep_verified_for_only_the_fixed_eight_paths(self):
        manifest, names = self.core_fixture()
        for row in manifest["runtime_files"]:
            row.update(operation="keep_verified", old_bytes=row["new_bytes"],
                       old_sha256=row["new_sha256"])
        commit = self.commit_manifest(manifest)
        with zipfile.ZipFile(io.BytesIO(module.producer_core(self.repo, commit))) as z:
            frozen = json.loads(z.read("CORE_MANIFEST.json"))
            self.assertEqual(frozen["runtime_files"], manifest["runtime_files"])
            self.assertEqual(set(z.namelist()), names | {
                "CORE_MANIFEST.json", "STARTUP_ADOPTION.json", "ADOPTION.md"})

    def test_keep_requires_equal_byte_and_hash_pins_and_replace_requires_old_pin(self):
        import copy
        manifest, _ = self.core_fixture()
        row = manifest["runtime_files"][4]
        row.update(operation="keep_verified", old_bytes=row["new_bytes"],
                   old_sha256=row["new_sha256"])
        for changed_values in (
                {"old_bytes": row["new_bytes"] + 1}, {"old_sha256": "f"*64},
                {"old_bytes": None}, {"old_sha256": None},
                {"old_sha256": int("1"*64)}, {"old_bytes": True},
                {"operation": "replace_cas", "old_bytes": None},
                {"operation": "create_if_absent"}, {"operation": "overwrite"}):
            changed = copy.deepcopy(manifest)
            changed["runtime_files"][4].update(changed_values)
            commit = self.commit_manifest(changed)
            with self.subTest(changed_values=changed_values), self.assertRaisesRegex(
                    ValueError, "core_cas_operation"):
                module.producer_core(self.repo, commit)

    def test_new_pins_require_strict_types_before_build(self):
        import copy
        manifest, _ = self.core_fixture()
        for changed_values in ({"new_bytes": True}, {"new_bytes": 0},
                               {"new_bytes": "50"}, {"new_sha256": int("1"*64)},
                               {"new_sha256": None}, {"new_sha256": "A"*64}):
            changed = copy.deepcopy(manifest)
            changed["runtime_files"][4].update(changed_values)
            commit = self.commit_manifest(changed)
            with self.subTest(changed_values=changed_values), self.assertRaisesRegex(
                    ValueError, "core_source_hash"):
                module.producer_core(self.repo, commit)

    def test_create_if_absent_remains_supply_only_and_cannot_map_to_state(self):
        manifest, _ = self.core_fixture()
        row = manifest["runtime_files"][0]
        row.update(operation="create_if_absent", old_bytes=None, old_sha256=None)
        commit = self.commit_manifest(manifest)
        with self.assertRaisesRegex(ValueError, "core_cas_operation"):
            module.producer_core(self.repo, commit)
        row.update(operation="keep_verified", old_bytes=row["new_bytes"],
                   old_sha256=row["new_sha256"],
                   git_relative_path="producer/windows_runtime/state/research_control.json")
        commit = self.commit_manifest(manifest)
        with self.assertRaisesRegex(ValueError, "core_fixed_path"):
            module.producer_core(self.repo, commit)

    def test_core_compressed_artifact_cap(self):
        import hashlib,random
        manifest,_=self.core_fixture()
        raw=random.Random(9040).randbytes(60000)
        row=manifest["runtime_files"][0];row.update(new_bytes=len(raw),new_sha256=hashlib.sha256(raw).hexdigest())
        (self.repo/row["git_relative_path"]).write_bytes(raw)
        commit=self.commit_manifest(manifest)
        with self.assertRaisesRegex(ValueError,"core_artifact_byte_limit"):
            module.producer_core(self.repo,commit)

    def test_explicit_overlay_retains_exact_base_core_identity(self):
        manifest,_=self.core_fixture();base=self.commit_manifest(manifest)
        original=module.producer_core(self.repo,base)
        manifest["core_base_source_commit"]=base
        (self.repo/manifest["runtime_files"][0]["git_relative_path"]).write_bytes(b"NEW OVERLAY ONLY")
        overlay=self.commit_manifest(manifest)
        self.assertEqual(original,module.producer_core(self.repo,overlay))
        with zipfile.ZipFile(io.BytesIO(module.producer_core(self.repo,overlay)))as archive:
            self.assertEqual(json.loads(archive.read("CORE_MANIFEST.json"))["source_commit"],base)
        manifest["core_base_source_commit"]="main"
        with self.assertRaisesRegex(ValueError,"core_base_reference"):
            module.producer_core(self.repo,self.commit_manifest(manifest))


if __name__ == "__main__": unittest.main()
