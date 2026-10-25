"""Two bounded fixed-source artifacts, real temporary Git only; no adoption."""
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
spec = importlib.util.spec_from_file_location("fixed_runtime_builder", ROOT/"tools/build_engineering_delivery.py")
B = importlib.util.module_from_spec(spec); spec.loader.exec_module(B)
STATE = {"producer/supply_core.py":"producer/windows_runtime/producer/supply_core.py",
    "producer/closed_jobs_v1.py":"producer/closed_jobs_v1.py",
    "producer/l0_refinement_v1.py":"producer/l0_refinement_v1.py",
    "producer/l0_run_files_v1.py":"producer/l0_run_files_v1.py",
    "producer/continuing_l0.py":"producer/windows_runtime/producer/continuing_l0.py"}
COST = {"producer/loop.py":"producer/windows_runtime/producer/loop.py",
    "producer/cost_feedback_v1.py":"producer/windows_runtime/producer/cost_feedback_v1.py",
    "producer/consume_cost_observation.py":"producer/windows_runtime/producer/consume_cost_observation.py"}
CREATES = {"producer/closed_jobs_v1.py", "producer/cost_feedback_v1.py", "producer/consume_cost_observation.py"}
FIXED = "71f60fd6518e446e675c2393dd81a8aa553638b7"


class FixedComponents(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.repo = Path(self.temp.name)/"repo"; self.repo.mkdir()
        self.git("init", "-q", "--object-format=sha1")
        for key, value in (("user.name","Synthetic"),("user.email","synthetic@example.invalid"),
                           ("gc.auto","0"),("maintenance.auto","false")):
            self.git("config", key, value)
        self.marker = self.repo/"SOURCE_MUST_NOT_EXECUTE"
        self.mapping = {**STATE, **COST}
        self.old = {target:("# original " + target + "\n").encode() for target in self.mapping if target not in CREATES}
        self.deps = {target:("# original dependency " + target + "\n").encode() for target in B._RUNTIME_SHARED_DEPS}
        for target, raw in self.old.items(): self.write(self.mapping[target], raw)
        for target, raw in self.deps.items(): self.write(B._RUNTIME_SHARED_DEPS[target], raw)
        self.base = self.save("original synthetic fixed base")
        self.current = {target:("# new " + target + "\nfrom pathlib import Path\nPath(" + repr(str(self.marker)) + ").write_text('executed')\n").encode()
                        for target in self.mapping}
        for target, raw in self.current.items(): self.write(self.mapping[target], raw)
        self.commit = self.save("synthetic component source")

    def git(self, *args, input=None):
        env = dict(os.environ, GIT_AUTHOR_DATE="2026-01-01T00:00:00Z", GIT_COMMITTER_DATE="2026-01-01T00:00:00Z")
        return subprocess.check_output(["git", *args], cwd=self.repo, input=input,
                                       stderr=subprocess.PIPE, env=env).decode().strip()

    def write(self, path, raw):
        target = self.repo/path; target.parent.mkdir(parents=True, exist_ok=True); target.write_bytes(raw)

    def save(self, label):
        self.git("add", "-A"); self.git("commit", "-qm", label); return self.git("rev-parse", "HEAD")

    def build(self, kind, commit=None, base=None):
        with patch.object(B, "STATE_RUNTIME_BASE", base or self.base), patch.object(B, "COST_RUNTIME_BASE", base or self.base):
            return getattr(B, kind + "_runtime_component")(self.repo, commit or self.commit)

    def test_exact_maps_base_component_defaults_and_whole_manifest(self):
        self.assertEqual((B.STATE_RUNTIME_BASE, B.COST_RUNTIME_BASE), (FIXED, FIXED))
        self.assertEqual(B.STATE_RUNTIME_FILES, STATE); self.assertEqual(B.COST_RUNTIME_FILES, COST)
        required = {"producer/l0_vectorized_v1.py", "runner/research_item.py", "producer/historical_research_v1.py",
                    "producer/throughput.py", "producer/continuing_plan.py"}
        self.assertTrue(required <= B._RUNTIME_SHARED_DEPS.keys())
        for kind, mapping in (("state", STATE), ("cost", COST)):
            raw = self.build(kind); self.assertLessEqual(len(raw), 50000)
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                self.assertEqual(set(z.namelist()), set(mapping) | {"COMPONENT_MANIFEST.json"})
                self.assertEqual(len(z.infolist()), len(mapping)+1)
                m = json.loads(z.read("COMPONENT_MANIFEST.json"))
                self.assertEqual((m["source_commit"], m["previous_source_commit"]), (self.commit, self.base))
                self.assertEqual(m["component_id"], kind+"_runtime_v1")
                self.assertEqual(m["artifact_name"], kind+"_runtime_v1.zip")
                self.assertEqual(m["stage"], "FIXED_COMPONENT_NOT_FIELD_ADOPTION")
                self.assertEqual(m["default_runtime_effect"], "NONE_BUILD_ONLY_NO_AUTOINSTALL")
                self.assertEqual(m["adoption"], "ORIGINAL_SINGLE_WRITER_NO_CHILD_ALL_PINS_CAS")
                self.assertIn("layout-unaware71", m["rollback"])
                self.assertIn("charges/outbox", m["rollback"])
                self.assertEqual(set(m["files"]), set(mapping))
                for target, source in mapping.items():
                    body = z.read(target); p = m["files"][target]
                    self.assertEqual(body, self.current[target])
                    self.assertEqual((p["git_relative_path"],p["bytes"],p["sha256"]),
                                     (source,len(body),hashlib.sha256(body).hexdigest()))
                    self.assertIs(p["allow_same_bytes"], True)
                    if target in CREATES:
                        self.assertEqual((p["operation"],p["old_bytes"],p["old_sha256"]), ("create_if_absent",None,None))
                    else:
                        old = self.old[target]
                        self.assertEqual((p["operation"],p["old_bytes"],p["old_sha256"]),
                            ("replace_cas",len(old),hashlib.sha256(old).hexdigest()))
                for target, p in m["unchanged_dependencies"].items():
                    raw = self.deps[target]
                    self.assertEqual(p, {"git_relative_path":B._RUNTIME_SHARED_DEPS[target],
                        "bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()})
                for info in z.infolist():
                    self.assertEqual((info.date_time,info.create_system,info.external_attr>>16,info.compress_type),
                        ((1980,1,1,0,0,0),3,0o100600,zipfile.ZIP_DEFLATED))
        self.assertFalse(self.marker.exists())

    def test_cost_requires_current_companion_s_not_old_or_packaged_s(self):
        with zipfile.ZipFile(io.BytesIO(self.build("cost"))) as z:
            m = json.loads(z.read("COMPONENT_MANIFEST.json")); p = m["required_companion_dependencies"]
            self.assertEqual(set(p), {"producer/supply_core.py"})
            self.assertNotIn("producer/supply_core.py", m["unchanged_dependencies"])
            self.assertNotIn("producer/supply_core.py", z.namelist())
            self.assertEqual(p["producer/supply_core.py"]["sha256"], hashlib.sha256(self.current["producer/supply_core.py"]).hexdigest())
            self.assertNotEqual(p["producer/supply_core.py"]["sha256"], hashlib.sha256(self.old["producer/supply_core.py"]).hexdigest())
        with zipfile.ZipFile(io.BytesIO(self.build("state"))) as z:
            self.assertEqual(json.loads(z.read("COMPONENT_MANIFEST.json"))["required_companion_dependencies"], {})

    def test_dirty_ignored_extra_and_later_head_do_not_change_fixed_bytes(self):
        expected = {kind:self.build(kind) for kind in ("state","cost")}
        self.write(STATE["producer/l0_refinement_v1.py"], b"# later HEAD\n"); self.save("later head")
        for name in ("state/continuation.json", "keys/PRIVATE_TEST_DO_NOT_PACKAGE", "extra.py", ".gitignore"):
            self.write(name, b"keys/\nstate/\n")
        path = self.repo/COST["producer/loop.py"]; path.unlink(); path.symlink_to("missing.fixture")
        for kind in expected: self.assertEqual(self.build(kind), expected[kind])
        self.assertFalse(self.marker.exists())

    def test_floating_uppercase_or_nonstring_rejected_before_git(self):
        for kind in ("state","cost"):
            for value in ("main","HEAD",self.commit[:12],self.commit.upper(),"",True,None,3,b"a"*40):
                with self.subTest(kind=kind,value=value), patch.object(B.subprocess,"check_output") as git:
                    with self.assertRaisesRegex(ValueError,"fixed_commit_required"):
                        getattr(B, kind+"_runtime_component")(self.repo, value)
                    git.assert_not_called()

    def test_blob_tree_tag_unknown_cannot_be_a_commit(self):
        self.git("tag","-a","synthetic","-m","synthetic")
        oids = [self.git("rev-parse",self.commit+"^{tree}"), self.git("rev-parse",self.commit+":"+next(iter(STATE.values()))),
                self.git("rev-parse","refs/tags/synthetic")]
        for kind in ("state","cost"):
            for oid in oids:
                with self.subTest(kind=kind,oid=oid), self.assertRaisesRegex(ValueError,"commit_required"):
                    self.build(kind, oid)
            with self.assertRaises(subprocess.CalledProcessError): self.build(kind,"f"*40)

    def test_real_ancestry_and_replace_refs_cannot_fake_it(self):
        tree = self.git("rev-parse",self.commit+"^{tree}")
        unrelated = self.git("commit-tree",tree,input=b"unrelated\n")
        substitute = self.git("commit-tree",tree,"-p",self.base,input=b"related replacement\n")
        self.git("replace",unrelated,substitute)
        for kind in ("state","cost"):
            with self.assertRaisesRegex(ValueError,"base_not_ancestor"): self.build(kind, unrelated)

    def test_replace_refs_cannot_substitute_source(self):
        expected = {kind:self.build(kind) for kind in ("state","cost")}
        self.write(STATE["producer/supply_core.py"],b"# malicious substitution\n"); replacement = self.save("replacement")
        self.git("replace",self.commit,replacement)
        for kind in expected: self.assertEqual(self.build(kind), expected[kind])

    def test_every_target_must_be_present_regular_blob(self):
        for target, source in self.mapping.items():
            kind = "state" if target in STATE else "cost"
            path = self.repo/source; path.unlink(); missing = self.save("missing "+target)
            with self.subTest(target=target,case="missing"), self.assertRaisesRegex(ValueError,"regular_blob"):
                self.build(kind, missing)
            path.symlink_to("missing.fixture"); symlink = self.save("symlink "+target)
            with self.subTest(target=target,case="symlink"), self.assertRaisesRegex(ValueError,"regular_blob"):
                self.build(kind, symlink)
            path.unlink(); self.write(source, self.current[target]); self.save("restore "+target)

    def test_new_create_paths_must_not_exist_in_fixed_base(self):
        for kind in ("state","cost"):
            with self.assertRaisesRegex(ValueError,"new_path_already_exists"):
                self.build(kind,self.commit,base=self.commit)

    def test_each_unchanged_dependency_drift_is_rejected(self):
        for target, source in B._RUNTIME_SHARED_DEPS.items():
            self.write(source,b"# unauthorized dependency mutation\n"); changed = self.save("drift "+target)
            for kind in ("state","cost"):
                with self.subTest(target=target,kind=kind), self.assertRaisesRegex(ValueError,"dependency_changed"):
                    self.build(kind,changed)
            self.write(source,self.deps[target]); self.save("restore dependency "+target)

    def test_per_source_bound_50000_and_50001(self):
        for kind, source in (("state",STATE["producer/closed_jobs_v1.py"]),("cost",COST["producer/cost_feedback_v1.py"])):
            self.write(source,b"#"+b"x"*49998+b"\n"); at = self.save("at 50000")
            self.assertLessEqual(len(self.build(kind,at)),50000)
            for body in (b"",b"x"*50001):
                self.write(source,body); outside = self.save("outside source bound")
                with self.subTest(kind=kind,size=len(body)), self.assertRaisesRegex(ValueError,"source_bound"):
                    self.build(kind,outside)
            self.write(source,self.current[next(t for t,s in self.mapping.items() if s==source)]); self.save("restore source")

    def test_incompressible_combined_zip_cannot_exceed_50000(self):
        for target, source in self.mapping.items():
            self.write(source,hashlib.shake_256(target.encode()).digest(40000))
        commit = self.save("combined incompressible")
        for kind in ("state","cost"):
            with self.assertRaisesRegex(ValueError,"artifact_bound"): self.build(kind,commit)

    def test_actual_blob_bytes_must_match_git_object_identity(self):
        original = B.subprocess.check_output
        def corrupt(command,*args,**kwargs):
            raw = original(command,*args,**kwargs)
            return raw+b"x" if command[2:4]==["cat-file","blob"] else raw
        for kind in ("state","cost"):
            with patch.object(B.subprocess,"check_output",side_effect=corrupt):
                with self.assertRaisesRegex(ValueError,"source_identity"): self.build(kind)

    def test_no_arbitrary_kind_or_path_map_api(self):
        with self.assertRaisesRegex(ValueError,"fixed_kind"):
            B._bounded_runtime_component(self.repo,self.commit,kind="../other.zip")
        for function in (B.state_runtime_component,B.cost_runtime_component):
            with self.assertRaises(TypeError): function(self.repo,self.commit,files={"arbitrary.py":"x"})


if __name__ == "__main__": unittest.main()
