"""Independent R9 countercases: candidate functions; explicit synthetic Q authority."""
import contextlib
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
from unittest.mock import Mock
ROOT=Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/continuation-20260928-r71-r4/successor-r9/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/pending-consumer-r8/qualification/recovery-r9")
expected=sys.argv[1]
assert hashlib.sha256((ROOT/"recover_preintent_submission_r9.py").read_bytes()).hexdigest()==expected
spec=importlib.util.spec_from_file_location("independent_r9_builder_fixture",ROOT/"test_recover_preintent_submission_r9.py")
T=importlib.util.module_from_spec(spec);spec.loader.exec_module(T)
R=T.R
results=[]
def fixture():
    t=T.Repair("test_existing_intent_forbids_any_resubmit");t.setUp()
    failure=t.Q.HERE/"preintent-launch-failure.raw.txt"
    failure.write_bytes((ROOT.parent/failure.name).read_bytes())
    return t,failure
def rejected(fn,reason):
    try:fn()
    except ValueError as e:
        assert reason in str(e),(reason,str(e));return str(e)
    raise AssertionError("unsafe countercase admitted: "+reason)
for name in ("missing_failure","broken_symlink_intent","locked_target_drift","quiet_failure","submission_exception","observe_exception"):
    t,failure=fixture()
    try:
        before={p.name:p.read_bytes() for p in (t.Q.HERE/"native/qualification").iterdir()}
        original_resource=t.Q.RESOURCE.read_bytes()
        if name=="missing_failure":
            failure.unlink()
            prepared=R.check_state(t.Q,"qualification","resume-preintent",t.pin,t.states["qualification"])
            assert prepared["failure"] is None
            err="DOCUMENTED_NOTE: absent failure is optional; current GO requires actual retained62ae"
            t.Q.subprocess.run.assert_not_called()
        elif name=="broken_symlink_intent":
            p=t.Q.intent("qualification");p.parent.mkdir(parents=True,mode=0o700)
            p.symlink_to(p.parent/"nonexistent")
            err=rejected(t.continue_phase,"intent_exists")
            t.Q.subprocess.run.assert_not_called()
        elif name=="locked_target_drift":
            state=t.states["qualification"]
            changed=state[:4]+(dict(state[4],sha256="b"*64),state[5])
            t.Q.validate.side_effect=[state,changed]
            err=rejected(t.continue_phase,"manifest_pin")
            t.Q.subprocess.run.assert_not_called()
            assert not t.Q.intent("qualification").parent.exists()
        elif name=="quiet_failure":
            t.guard.quiet.side_effect=ValueError("independent_quiet_block")
            err=rejected(t.continue_phase,"independent_quiet_block")
            t.Q.subprocess.run.assert_not_called()
            assert not t.Q.intent("qualification").parent.exists()
        else:
            def submit(args,**kwargs):
                assert t.depth==1 and t.Q.intent("qualification").is_file()
                assert t.guard.raw(t.Q.intent("qualification").parent/"invocation.json")==before["invocation.json"]
                if name=="submission_exception":raise OSError("independent_transport_unknown")
                return type("Submission",(),dict(returncode=0,stdout="synthetic",stderr=""))()
            t.Q.subprocess.run.side_effect=submit
            def observe(phase,observe):
                assert t.depth==0 and observe and phase=="qualification"
                raise ValueError("independent_observe_failure")
            t.Q.run.side_effect=observe
            try:t.continue_phase()
            except (OSError,ValueError) as e:err=str(e)
            else:raise AssertionError("exception swallowed")
            assert (t.Q.HERE/"native/qualification/submission.json").is_file()
            if name=="submission_exception":
                row=json.loads((t.Q.HERE/"native/qualification/submission.json").read_bytes())
                assert row["submission_exception"]=="OSError" and row["automatic_retry"] is False
                t.Q.run.assert_not_called()
            else:t.Q.run.assert_called_once_with("qualification",observe=True)
            rejected(t.continue_phase,"intent_exists")
            t.Q.subprocess.run.assert_called_once()
        assert t.Q.RESOURCE.read_bytes()==original_resource
        assert {p.name:p.read_bytes() for p in (t.Q.HERE/"native/qualification").iterdir() if p.name in before}==before
        results.append(dict(case=name,status="PASS",error=err,resource_unchanged=True,original_two_files_unchanged=True))
    finally:t.doCleanups()
print(json.dumps(dict(cases=results,count=len(results),helper_sha256=expected,authority="EXPLICIT_SYNTHETIC_NOT_ACCEPTANCE",hub_operations=0,model_calls=0,signing=False),sort_keys=True))
