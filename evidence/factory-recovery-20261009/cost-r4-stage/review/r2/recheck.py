"""R4-STAGE-F1 narrow receiver recheck; no native systemd or production."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import types
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
REVIEW=HERE.parent
BASE=REVIEW.parent
OLD=Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/freqtrade-upgrade-capacity-20261007")
SHA="8dc2b6211dece87ec8f3c7319e268ab3fc700f5eace6531f4c061529b3fb481d"
digest=lambda b:hashlib.sha256(b).hexdigest()
assert digest((BASE/"run_native.py").read_bytes())==SHA
assert digest((BASE/"stage.py").read_bytes())=="c369c5e7489b7512a4d30ca84460ba04a17926cefebfed409eef9f051495407c"
assert digest((BASE/"MATERIALIZATION.json").read_bytes())=="5e9690eb820239ccd62869d9550542ddb900340228340fcf6d7ab2a8dd35f3e9"
prior=REVIEW/"held-r1"
prior.mkdir(exist_ok=False)
pins={}
for name in ("RESULTS.json","REVIEW.md","TEST_RESULTS.json","TEST_RAW.txt","checks.py"):
    raw=(REVIEW/name).read_bytes()
    (prior/name).write_bytes(raw)
    pins[name]=digest(raw)
assert pins["RESULTS.json"]=="d034a362fa1943b7643511c1c0ddc39aea6adf41880c6523efe484cc29e39e23"
old=(OLD/"run_factory_runtime_r3_stage.py").read_text()
old=old.replace("OUT = BASE / 'factory-integration-20261008-b/cloud-runtime-r3-native'","OUT = BASE").replace("UNIT = 'qf-factory-runtime-r3-20261009'","UNIT = 'qf-cost-r4-custody-20261009'").replace("helper = BASE / 'stage_cloud_runtime_r3_onsite.py'","helper = BASE / 'stage.py'")
assert digest(old.encode())=="a8a7251fc0b3ec40e91a96b61ed9bc8dab6638e8d70fd75aa0d9b84f1c944372"
(prior/"run_native.py").write_text(old)
pins["run_native.py"]=digest(old.encode())
fixed=old.replace("profile = receipt['actual_process_profile']['systemctl']",
    "profile = receipt['actual_profile']\n                    assert type(profile) is str and profile, 'missing_actual_profile'")
assert fixed.encode()==(BASE/"run_native.py").read_bytes(),"unexpected_wrapper_delta"
(prior/"PRESERVATION.json").write_text(json.dumps(pins,indent=2)+"\n")

runs=[]
class Recheck(unittest.TestCase):
    def run_case(self,receipt,observed=False):
        with tempfile.TemporaryDirectory(dir=HERE,prefix="fixture-") as d:
            root=Path(d).resolve()
            m=types.ModuleType("fixed_wrapper_r2")
            m.__file__=str(BASE/"run_native.py")
            exec(compile(fixed,m.__file__,"exec"),m.__dict__)
            m.BASE=m.OUT=root
            (root/"stage.py").write_bytes((BASE/"stage.py").read_bytes())
            (root/"NATIVE_STAGE.json").write_text(json.dumps(receipt))
            class Process:
                def __init__(self,*args,**kwargs):pass
                def poll(self):return 0
                def wait(self,**kwargs):return 0
            def command(argv,timeout=4):
                if argv[1]=="stop":return {"returncode":0,"stdout":"","stderr":""}
                if observed and argv[-1]=="--property=MainPID,ControlGroup,InvocationID,ActiveState":
                    out="MainPID=123\nControlGroup=/system.slice/qf-cost-r4-custody-20261009.service\nInvocationID=fixture\nActiveState=active\n"
                else:
                    out="LoadState=not-found\nActiveState=inactive\nMainPID=0\nControlGroup=\n"
                return {"returncode":0,"stdout":out,"stderr":""}
            m.command=command
            # Empty group maps to the existing cgroup mount itself, not absence.
            m.cgroup_directory=lambda g: root if not g else root/"absent-owned-cgroup"
            code=0
            with patch.object(m.subprocess,"Popen",Process),contextlib.redirect_stdout(io.StringIO()):
                try:m.main()
                except SystemExit as e:code=e.code
            result=json.loads((root/"NATIVE_STAGE_EXECUTION.json").read_bytes())
            runs.append({"receipt":receipt,"observed_running":observed,"exit":code,"result":result})
            return code,result
    def test_fast_success_new_profile(self):
        code,r=self.run_case({"actual_profile":"MainPID=123\nControlGroup=/system.slice/qf-cost-r4-custody-20261009.service\n"})
        self.assertEqual(code,0)
        self.assertTrue(r["cleanup_verified"])
        self.assertTrue(r["evidence_success"])
        self.assertEqual(r["cleanup_errors"],[])
    def test_missing_malformed_profile_fail_closed(self):
        for value in ({},{"actual_profile":None},{"actual_profile":{}},{"actual_profile":""},
                      {"actual_profile":"MainPID=123\n"},{"actual_profile":"ControlGroup=\n"}):
            with self.subTest(value=value):
                code,r=self.run_case(value)
                self.assertEqual(code,1)
                self.assertFalse(r["evidence_success"])
    def test_observed_running_path_unchanged(self):
        code,r=self.run_case({"actual_profile":"not_used_on_observed_path"},observed=True)
        self.assertEqual(code,0)
        self.assertTrue(r["evidence_success"])
        self.assertIn("running_observation",r)
if __name__=="__main__":
    stream=io.StringIO()
    result=unittest.TextTestRunner(stream=stream,verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Recheck))
    assert digest((BASE/"run_native.py").read_bytes())==SHA,"fixed_wrapper_drift"
    for name,pin in pins.items():assert digest((prior/name).read_bytes())==pin,"preserved_drift"
    (HERE/"TEST_RAW.txt").write_text(stream.getvalue())
    (HERE/"TEST_RESULTS.json").write_text(json.dumps({"tests":result.testsRun,"cases":len(runs),
        "passed":result.wasSuccessful(),"failures":len(result.failures),"errors":len(result.errors),
        "wrapper_sha256":SHA,"old_held_preserved":pins,"observations":runs,
        "actual_network_calls":0,"actual_native_or_production_execution":False},indent=2)+"\n")
    print(stream.getvalue())
    raise SystemExit(0 if result.wasSuccessful() else 1)

