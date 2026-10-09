"""Independent offline adapter checks. Never invoke native production driver."""
import ast
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tarfile
import tempfile
import types
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
OLD = Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/freqtrade-upgrade-capacity-20261007")
REVIEW = Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/cost-program-seam-independent-review")
EXPECTED = {
    "prepare.py": "94c2c54c512499936b15df2815f9e4a7bc49c76d262b08d73e25bc8e87ee706c",
    "stage.py": "c369c5e7489b7512a4d30ca84460ba04a17926cefebfed409eef9f051495407c",
    "MATERIALIZATION.json": "5e9690eb820239ccd62869d9550542ddb900340228340fcf6d7ab2a8dd35f3e9",
    "original_r3_installer.py": "7e3e69924f894192c46ee4946a872580c23026a3b1f6dda771d26fc89c9b73d1",
    "custody51.tar.gz": "e6f38962acff4f8a814fae288081ba3bd810d205519cd5f90edf323a3b940f25",
    "run_native.py": "a8a7251fc0b3ec40e91a96b61ed9bc8dab6638e8d70fd75aa0d9b84f1c944372",
}
sha = lambda raw: hashlib.sha256(raw).hexdigest()
for name, pin in EXPECTED.items():
    assert sha((BASE/name).read_bytes()) == pin, name
def load(name):
    m = types.ModuleType("review_"+name)
    m.__file__ = str(BASE/name)
    exec(compile((BASE/name).read_bytes(), str(BASE/name), "exec"), m.__dict__)
    return m
stage = load("stage.py")
members, pins = stage.payloads()
observations = {}
def fixture_rename(source, target):
    # Single-process local fixture only, not Linux atomic-noreplace proof.
    if os.path.lexists(target):
        raise FileExistsError(str(target))
    os.rename(source, target)
class Checks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=HERE, prefix="fixture-")
        self.root = Path(self.temp.name).resolve()
        helper = stage.installer("cost-source-namespace-r4")
        (self.root/helper.PARENT).mkdir(parents=True, mode=0o700)
        (self.root/"09_configs").mkdir()
        (self.root/"09_configs/research_programs_v1.json").write_bytes(b'{"development_supply":{}}')
    def tearDown(self):
        self.temp.cleanup()
    def module(self, group):
        m=stage.installer(group)
        m.no_replace=fixture_rename
        return m
    def test_01_exact_closure_and_inline_scope(self):
        self.assertEqual({g:len(v) for g,v in members.items()},
            {"cost-source-namespace-r4":43,"cost-consumer-entry-r2":5,"cost-program-seam-r1":3})
        self.assertEqual(sum(len(b) for v in members.values() for b in v.values()),1114742)
        mapping=json.loads((REVIEW/"inputs/MATERIALIZATION.json").read_bytes())
        for row in mapping["source_files"]:
            self.assertEqual(sha(members["cost-source-namespace-r4"][row["materialize_relative"]]),row["sha256"])
        scope=json.loads((REVIEW/"inputs/consumer_migration_scope.json").read_bytes())
        entry=members["cost-consumer-entry-r2"]
        self.assertEqual(json.loads(entry["cost_binding.json"])["scope"],scope)
        self.assertEqual(json.loads(entry["activation_plan.json"])["source_namespace"],scope)
        desc=members["cost-source-namespace-r4"]["source-control/consumer_version.json"]
        self.assertEqual(sha(desc),scope["replacement_descriptors"]["consumer_version"]["sha256"])
        rows=json.loads(desc)["sources"]
        self.assertEqual(len(rows),20)
        self.assertTrue(all(scope["replacement_source_pins"][Path(r["path"]).name]==r["sha256"] for r in rows))
        for group in ("cost-consumer-entry-r2","cost-program-seam-r1"):
            for name,raw in members[group].items():
                self.assertEqual(raw,(REVIEW/"inputs"/name).read_bytes())
    def test_02_independent_module_bindings(self):
        a,b=[stage.installer(g) for g in list(stage.GROUPS)[:2]]
        self.assertIsNot(a,b)
        self.assertEqual(a.TARGET,"cost-source-namespace-r4")
        self.assertEqual(b.TARGET,"cost-consumer-entry-r2")
        self.assertNotEqual(a.TOP_FILES,b.TOP_FILES)
        self.assertEqual((BASE/"original_r3_installer.py").read_bytes(),
          (OLD/"cloud-runtime-independent-b1/r3/delivery/namespace_installer.py").read_bytes())
    def test_03_each_group_stage_duplicate_retire(self):
        for group in stage.GROUPS:
            m=self.module(group); parent=self.root/m.PARENT; identity=m.parent_identity(parent)
            r=m.stage(self.root,members[group],pins[group],identity)
            with self.assertRaisesRegex(ValueError,"target_not_absent"):
                m.stage(self.root,members[group],pins[group],identity)
            self.assertEqual(m.inspect(self.root,r["journal"]),r)
            retired=m.retire(self.root,r["journal"])
            self.assertEqual(m.inspect(self.root,r["journal"]),retired)
            self.assertEqual(len(m.inventory(parent/r["journal"]/"retired",pins[group])),len(members[group]))
    def test_04_shared_lock_excludes_other_group(self):
        a,b=[self.module(g) for g in list(stage.GROUPS)[:2]]
        parent=self.root/a.PARENT; ident=a.parent_identity(parent)
        with a.locked(parent,ident):
            with self.assertRaises(BlockingIOError):
                b.stage(self.root,members[b.TARGET],pins[b.TARGET],ident)
        self.assertFalse((parent/b.TARGET).exists())
    def test_05_partial_success_kept(self):
        a,b=[self.module(g) for g in list(stage.GROUPS)[:2]]
        parent=self.root/a.PARENT; ident=a.parent_identity(parent)
        first=a.stage(self.root,members[a.TARGET],pins[a.TARGET],ident)
        def failed(*args): raise OSError("synthetic_publish_failure")
        b.no_replace=failed
        with self.assertRaisesRegex(OSError,"synthetic"):
            b.stage(self.root,members[b.TARGET],pins[b.TARGET],ident)
        self.assertEqual(a.inspect(self.root,first["journal"]),first)
        journals=[p for p in parent.glob(".cost-ns-journal-*") if p.name!=first["journal"]]
        self.assertEqual(b.inspect(self.root,journals[0].name)["state"],"UNKNOWN")
        self.assertFalse((parent/"cost-program-seam-r1").exists())
    def test_06_commit_then_interrupt_unknown_dominates(self):
        m=self.module("cost-program-seam-r1"); parent=self.root/m.PARENT
        durable=m.durable
        def injected(path,raw):
            durable(path,raw)
            if path.name=="COMMITTED.json": raise KeyboardInterrupt("after_commit")
        m.durable=injected
        with self.assertRaises(KeyboardInterrupt):
            m.stage(self.root,members[m.TARGET],pins[m.TARGET],m.parent_identity(parent))
        j=next(parent.glob(".cost-ns-journal-*"))
        self.assertEqual(m.inspect(self.root,j.name)["state"],"UNKNOWN")
        self.assertTrue((j/"COMMITTED.json").exists())
        with self.assertRaisesRegex(ValueError,"target_not_absent"):
            m.stage(self.root,members[m.TARGET],pins[m.TARGET],m.parent_identity(parent))
    def test_07_cross_journal_and_escape_rejected(self):
        a,b=[self.module(g) for g in list(stage.GROUPS)[:2]]
        r=a.stage(self.root,members[a.TARGET],pins[a.TARGET],a.parent_identity(self.root/a.PARENT))
        with self.assertRaisesRegex(ValueError,"intent_scope"): b.inspect(self.root,r["journal"])
        with self.assertRaises(ValueError): a.relative("../outside")
        with self.assertRaises(ValueError): a.relative("readonly_entry.py")
        changed=dict(members[b.TARGET]); changed["cost_entry.py"]+=b"\n"
        with self.assertRaisesRegex(ValueError,"member_pin"):
            b.stage(self.root,changed,pins[b.TARGET],b.parent_identity(self.root/b.PARENT))
    def test_08_wrapper_exact_three_differences(self):
        old=(OLD/"run_factory_runtime_r3_stage.py").read_text()
        expected=old.replace("OUT = BASE / 'factory-integration-20261008-b/cloud-runtime-r3-native'","OUT = BASE").replace("UNIT = 'qf-factory-runtime-r3-20261009'","UNIT = 'qf-cost-r4-custody-20261009'").replace("helper = BASE / 'stage_cloud_runtime_r3_onsite.py'","helper = BASE / 'stage.py'")
        self.assertEqual((BASE/"run_native.py").read_text(),expected)
    def test_09_fast_exit_wrapper_schema_counterexample(self):
        wrapper=load("run_native.py")
        wrapper.BASE=wrapper.OUT=self.root
        (self.root/"stage.py").write_bytes((BASE/"stage.py").read_bytes())
        profile="MainPID=123\nControlGroup=/system.slice/fixture.service\n"
        (self.root/"NATIVE_STAGE.json").write_text(json.dumps({"state":"STAGED_NOT_ACCEPTED_INACTIVE","actual_profile":profile}))
        class Process:
            def __init__(self,*a,**kw): pass
            def poll(self): return 0
            def wait(self,**kw): return 0
        def command(argv,timeout=4):
            if argv[1]=="stop": return {"returncode":0,"stdout":"","stderr":""}
            return {"returncode":0,"stdout":"LoadState=not-found\nActiveState=inactive\nMainPID=0\nControlGroup=\n","stderr":""}
        wrapper.command=command
        wrapper.cgroup_directory=lambda value:self.root/"absent-cgroup"
        with patch.object(wrapper.subprocess,"Popen",Process),patch("builtins.print"):
            with self.assertRaises(SystemExit) as error: wrapper.main()
        self.assertEqual(error.exception.code,1)
        doc=json.loads((self.root/"NATIVE_STAGE_EXECUTION.json").read_bytes())
        self.assertEqual(doc["native_client_returncode"],0)
        self.assertIn("postcheck:KeyError",doc["cleanup_errors"])
        self.assertFalse(doc["evidence_success"])
        observations["fast_exit_counterexample"]=doc
if __name__=="__main__":
    stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Checks))
    (HERE/"TEST_RAW.txt").write_text(stream.getvalue())
    for name,pin in EXPECTED.items(): assert sha((BASE/name).read_bytes())==pin,"input_drift:"+name
    (HERE/"TEST_RESULTS.json").write_text(json.dumps({"tests":result.testsRun,"failures":len(result.failures),
       "errors":len(result.errors),"passed":result.wasSuccessful(),"fixed_inputs":EXPECTED,
       "counterexamples":observations,"actual_network_calls":0,"actual_production_writes":0,
       "native_linux_noreplace_tested":False,"native_systemd_tested":False},indent=2)+"\n")
    print(stream.getvalue())
    raise SystemExit(0 if result.wasSuccessful() else 1)
