"""Fixed six-file L0 component custody in synthetic Git repos, never adoption."""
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

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("r41_l0_component_builder",ROOT/"tools/build_engineering_delivery.py")
B=importlib.util.module_from_spec(spec);spec.loader.exec_module(B)
TARGETS={
    "producer/continuing_plan.py":"producer/windows_runtime/producer/continuing_plan.py",
    "runner/research_item.py":"producer/windows_runtime/runner/research_item.py",
    "producer/continuing_l0.py":"producer/windows_runtime/producer/continuing_l0.py",
    "producer/l0_vectorized_v1.py":"producer/l0_vectorized_v1.py",
    "producer/l0_refinement_v1.py":"producer/l0_refinement_v1.py",
    "producer/l0_run_files_v1.py":"producer/l0_run_files_v1.py"}
CAS={"producer/continuing_plan.py","runner/research_item.py"}
DEPS=("supply_core.py","historical_research_v1.py","throughput.py")


class L0Component(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.repo=Path(self.temp.name)/"repo";self.repo.mkdir()
        self.git("init","-q","--object-format=sha1")
        for key,value in (("user.name","Synthetic"),("user.email","synthetic@example.invalid"),
            ("gc.auto","0"),("maintenance.auto","false")):
            self.git("config",key,value)
        self.marker=self.repo/"SOURCE_MUST_NOT_EXECUTE"
        self.old={target:("# original "+target+"\n").encode() for target in CAS}
        self.dependencies={"producer/"+name:("# unchanged native "+name+"\n").encode() for name in DEPS}
        for target,raw in self.old.items():self.write(TARGETS[target],raw)
        for name,raw in self.dependencies.items():self.write("producer/windows_runtime/"+name,raw)
        self.base=self.save("fixed synthetic base")
        self.current={name:("# new "+name+"\nfrom pathlib import Path\nPath("+repr(str(self.marker))+").write_text('executed')\n").encode() for name in TARGETS}
        for target,raw in self.current.items():self.write(TARGETS[target],raw)
        self.commit=self.save("fixed synthetic component")

    def git(self,*args,input=None):
        env=dict(os.environ,GIT_AUTHOR_DATE="2026-01-01T00:00:00Z",GIT_COMMITTER_DATE="2026-01-01T00:00:00Z")
        return subprocess.check_output(["git",*args],cwd=self.repo,input=input,stderr=subprocess.PIPE,env=env).decode().strip()
    def write(self,path,raw):
        destination=self.repo/path;destination.parent.mkdir(parents=True,exist_ok=True);destination.write_bytes(raw)
    def save(self,label):
        self.git("add","-A");self.git("commit","-qm",label);return self.git("rev-parse","HEAD")
    def build(self,commit=None,base=None):
        with patch.object(B,"L0_RUNTIME_BASE",base or self.base):
            return B.l0_runtime_component(self.repo,commit or self.commit)

    def test_exact_six_files_two_cas_four_create_and_unchanged_native_dependencies(self):
        raw=self.build();self.assertLessEqual(len(raw),50000)
        self.assertEqual(B.L0_RUNTIME_ARTIFACT,"l0_runtime_component_v1.zip")
        self.assertEqual(B.L0_RUNTIME_FILES,TARGETS)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            self.assertEqual(set(archive.namelist()),set(TARGETS)|{"COMPONENT_MANIFEST.json"})
            self.assertEqual(len(archive.infolist()),7)
            manifest=json.loads(archive.read("COMPONENT_MANIFEST.json"))
            self.assertEqual((manifest["component_id"],manifest["source_commit"],manifest["previous_source_commit"]),
                ("l0_runtime_v1",self.commit,self.base))
            self.assertEqual(manifest["stage"],"FIXED_COMPONENT_NOT_FIELD_ADOPTION")
            self.assertEqual(set(manifest["files"]),set(TARGETS))
            self.assertEqual(manifest["calibration"],{"wall_seconds":300,"conservative_cpu_seconds":400,
                "minimum_memory_headroom_percent":25,"windows_job_hard_cap":"NOT_YET_MEASURED_OR_ADOPTED"})
            self.assertEqual(manifest["adoption"],"ORIGINAL_SINGLE_WRITER_NO_CHILD_ALL_PINS_CAS")
            for target,source in TARGETS.items():
                entry=manifest["files"][target];body=archive.read(target)
                self.assertEqual(body,self.current[target])
                self.assertEqual((entry["git_relative_path"],entry["bytes"],entry["sha256"]),
                    (source,len(body),hashlib.sha256(body).hexdigest()))
                self.assertTrue(entry["allow_same_bytes"])
                if target in CAS:
                    old=self.old[target]
                    self.assertEqual((entry["operation"],entry["old_bytes"],entry["old_sha256"]),
                        ("replace_cas",len(old),hashlib.sha256(old).hexdigest()))
                else:self.assertEqual((entry["operation"],entry["old_bytes"],entry["old_sha256"]),("create_if_absent",None,None))
            self.assertEqual(manifest["unchanged_dependencies"],{name:{"bytes":len(body),
                "sha256":hashlib.sha256(body).hexdigest()} for name,body in self.dependencies.items()})
            for item in archive.infolist():
                self.assertEqual((item.date_time,item.create_system,item.external_attr>>16,item.compress_type),
                    ((1980,1,1,0,0,0),3,0o100600,zipfile.ZIP_DEFLATED))
        self.assertFalse(self.marker.exists())

    def test_dirty_head_extra_files_and_worktree_symlink_do_not_change_fixed_commit(self):
        expected=self.build()
        self.write(TARGETS["producer/l0_run_files_v1.py"],b"# newer source\n");self.save("later unrelated version")
        path=self.repo/TARGETS["producer/continuing_plan.py"];path.unlink();path.symlink_to("missing.fixture")
        for name in ("state/continuation.json","keys/test-secret-never-package.pem","producer/arbitrary.py"):
            self.write(name,b"SYNTHETIC_EXCLUDED")
        self.assertEqual(self.build(),expected)
        self.assertFalse(self.marker.exists())

    def test_floating_or_nonstring_commit_rejected_before_git(self):
        for value in ("main","HEAD",self.commit[:12],self.commit.upper(),"",True,None,3,b"a"*40):
            with self.subTest(value=value),patch.object(B.subprocess,"check_output") as git:
                with self.assertRaisesRegex(ValueError,"fixed_commit_required"):
                    B.l0_runtime_component(self.repo,value)
                git.assert_not_called()

    def test_blob_tree_tag_unknown_are_not_commit(self):
        self.git("tag","-a","synthetic","-m","synthetic")
        for oid in (self.git("rev-parse",self.commit+"^{tree}"),
            self.git("rev-parse",self.commit+":"+TARGETS["producer/l0_run_files_v1.py"]),self.git("rev-parse","refs/tags/synthetic")):
            with self.subTest(oid=oid),self.assertRaisesRegex(ValueError,"commit_required"):self.build(oid)
        with self.assertRaises(subprocess.CalledProcessError):self.build("f"*40)

    def test_source_commit_must_really_descend_from_fixed_base(self):
        tree=self.git("rev-parse",self.commit+"^{tree}")
        unrelated=self.git("commit-tree",tree,input=b"unrelated original root\n")
        with self.assertRaisesRegex(ValueError,"base_not_ancestor"):self.build(unrelated)

    def test_replace_refs_cannot_fake_base_ancestry(self):
        tree=self.git("rev-parse",self.commit+"^{tree}")
        unrelated=self.git("commit-tree",tree,input=b"unrelated original root\n")
        substitute=self.git("commit-tree",tree,"-p",self.base,input=b"related replacement\n")
        self.git("replace",unrelated,substitute)
        with self.assertRaisesRegex(ValueError,"base_not_ancestor"):self.build(unrelated)

    def test_replace_refs_cannot_swap_committed_source_bytes(self):
        expected=self.build()
        self.write(TARGETS["producer/l0_refinement_v1.py"],b"# substituted invalid source\n")
        replacement=self.save("replacement source")
        self.git("replace",self.commit,replacement)
        self.assertEqual(self.build(),expected)

    def test_each_fixed_source_symlink_or_missing_is_rejected(self):
        for target,source in TARGETS.items():
            path=self.repo/source;path.unlink();missing=self.save("missing "+target)
            with self.subTest(target=target,mode="missing"),self.assertRaisesRegex(ValueError,"regular_blob"):self.build(missing)
            path.symlink_to("missing.fixture");link=self.save("symlink "+target)
            with self.subTest(target=target,mode="symlink"),self.assertRaisesRegex(ValueError,"regular_blob"):self.build(link)
            path.unlink();self.write(source,self.current[target]);self.save("restore "+target)

    def test_new_helpers_must_be_absent_in_previous_component(self):
        # The synthetic current tree already has the helpers; reusing it as the
        # old base must not turn create_if_absent into a silent overwrite.
        with self.assertRaisesRegex(ValueError,"new_path_already_exists"):
            self.build(self.commit,base=self.commit)

    def test_each_native_dependency_change_is_rejected(self):
        for name in DEPS:
            path="producer/windows_runtime/producer/"+name
            self.write(path,b"# changed native not authorized\n");changed=self.save("changed "+name)
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,"native_dependency_changed"):self.build(changed)
            self.write(path,self.dependencies["producer/"+name]);self.save("restore native "+name)

    def test_source_zero_or_50001_rejected_50000_accepted(self):
        source=TARGETS["producer/l0_vectorized_v1.py"]
        self.write(source,b"#"+b"x"*49998+b"\n");at_bound=self.save("at 50000")
        self.assertLessEqual(len(self.build(at_bound)),50000)
        for body in (b"",b"x"*50001):
            self.write(source,body);commit=self.save("source outside bound")
            with self.subTest(size=len(body)),self.assertRaisesRegex(ValueError,"source_bound"):self.build(commit)

    def test_combined_incompressible_zip_must_remain_under_50000(self):
        for index,source in enumerate(TARGETS.values()):
            self.write(source,hashlib.shake_256(("synthetic"+str(index)).encode()).digest(40000))
        with self.assertRaisesRegex(ValueError,"artifact_bound"):self.build(self.save("incompressible bytes"))

    def test_git_blob_return_must_match_tree_object_identity(self):
        original=B.subprocess.check_output
        for change in (lambda value:value+b"x",lambda value:b"X"+value[1:]):
            def corrupt(command,*args,**kwargs):
                raw=original(command,*args,**kwargs)
                return change(raw) if command[2:4]==["cat-file","blob"] else raw
            with self.subTest(change=change),patch.object(B.subprocess,"check_output",side_effect=corrupt):
                with self.assertRaisesRegex(ValueError,"source_identity"):self.build()


if __name__=="__main__":unittest.main()
