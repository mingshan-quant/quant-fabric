"""Run existing offline configured-plan business path, no real process launch."""
import sys, os, json, shutil, copy, subprocess
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch

src=Path(os.environ.get('QF_R41_SRC',Path(__file__).parent/'pr981')).resolve()
sys.path[:0]=[str(src/'tests'),str(src),str(src/'core/producer'),str(src/'producer')]
import test_r55_node_research_config as Q
import test_r53_local_readiness as B
import test_r53_local_n1 as N1
import test_r55_local_host as HB
import loop as L
import input_versions as I
import supply_core as S
import continuing_plan as C
from producer import runtime_context_v1 as R, node_runtime_v1 as Node

class ReachedDispatch(Exception):pass
def apply_image(instance, manifest, version):
    image = Node.LOCAL_IMAGE_11 if version=='2026.11' else Node.LOCAL_IMAGE
    p=Node.LOCAL_ENGINES[image];doc=dict(manifest,engine_image=image,engine_profile=p)
    S.atomic(instance.root/'NODE_SOURCE_MANIFEST.json',doc)
    os.environ.update(QF_NATIVE_SOURCE_TAG=doc["source_tag"],QF_NATIVE_SOURCE_COMMIT=doc["source_commit"],QF_NATIVE_ENGINE_IMAGE=image,QF_NODE_SOURCE_MANIFEST_SHA256=S.file_hash(instance.root/'NODE_SOURCE_MANIFEST.json'))
    old=S.load(instance.root/'freeze/native_test_adoption.json')
    S.atomic(instance.root/'freeze/native_test_adoption.json',dict(old,engine_manifest_digest=p['manifest_digest'],source_manifest_sha256=os.environ['QF_NODE_SOURCE_MANIFEST_SHA256']))
    os.environ['QF_NATIVE_TEST_POLICY_SHA256']=S.file_hash(instance.root/'freeze/native_test_adoption.json')
    assert R.native_policy(instance.root)['engine_manifest_digest']==p['manifest_digest']
    assert Node._local_source_contract(instance.root)['engine_image']==image
    return image

def scenario(plan_version,actual_version):
    f=Q.ConfiguredQueue('test_new_pair_uses_frozen_configuration_through_snapshot_publication_and_reservation')
    try:
        initialize = N1.LocalN1.setUp
        package = {}
        def with_public_cache(instance):
            initialize(instance)
            package['manifest']=HB.LocalHost.source_fixture(instance)
            B.LocalReadiness.runtime(instance)
        with patch.object(N1.LocalN1,'setUp',with_public_cache):
            f.setUp()
        manifest=package['manifest']
        apply_image(f,manifest,plan_version)
        configuration=copy.deepcopy(f.config)
        configuration['pairs']=['SOL/USDT:USDT']
        S.atomic(f.root/C.NODE_RESEARCH_PATH,configuration)
        dl=I.make_native_plan(f.root,f.original.at)
        assert dl['identity']['native_profile']['engine']==plan_version
        staged=I.stage_path(f.root,dl)/'futures';staged.mkdir(parents=True)
        oldfiles=I.version_path(f.root,f.version,native=True)/'futures'
        for name in I.input_names(dl):
            (staged/name).write_bytes((oldfiles/name.replace('SOL_','BTC_',1)).read_bytes())
        receipt=dict(f.receipt,plan_id=dl['plan_id'],execution_id=dl['execution_id'],engine_version=plan_version,closed_snapshot=I.freeze_closed_snapshot(f.root,dl))
        ver=I.publish(f.root,dl,receipt)
        R.preregister_fresh(f.root,ver)
        job=L._local_reserve(f.root,R)
        image=apply_image(f,manifest,actual_version)
        # This isolated interpreter imports the bound source files from their installed paths.
        proof_program = """from pathlib import Path
import sys, json
r=Path(sys.argv[1]);sys.path[:0]=[str(r),str(r/'producer'),str(r/'runner')]
from producer import runtime_context_v1 as R
import research_item
p=R.loaded_execution(r, research_item)
print(json.dumps([p['engine_image'],len(p['loaded_files'])]))
"""
        run = subprocess.run([sys.executable,'-I','-B','-c',proof_program,str(f.root)],capture_output=True,text=True)
        if run.returncode:raise RuntimeError(run.stderr)
        proof_image, nfiles=json.loads(run.stdout)
        assert proof_image==image
        plan=R.native_active_plan(f.root,S.state_locked(f.root))
        assert plan['identity']['engine']==plan_version
        L._local_job_binding(f.root,job)
        os.environ['QF_JOB_ATTEMPT']=job['attempt_id']
        p=Node.LOCAL_ENGINES[image]
        facts=dict(system='Linux',machine='aarch64',python=p['python'],freqtrade=p['version'],numpy=p['numpy'],pandas=p['pandas'],psutil=p['psutil'],executable=p['executable'])
        # Only the Linux/ARM64 interpreter, live CPU headroom, and child process are stand-ins.
        # The plan, original queue, source manifest, policy, data, file hashes and public cache are read normally.
        def dispatch(*a,**kw):raise ReachedDispatch()
        # Read the numerical vendor facts through the original metadata comparison.
        import importlib.metadata,platform
        real_measure=R.engine_metadata
        def measure():
            def installed(k):return p['version'] if k=='freqtrade' else p[k]
            with patch.object(platform,'machine',return_value='aarch64'),patch.object(platform,'python_version',return_value=p['python']),patch.object(importlib.metadata,'version',side_effect=installed),patch.object(sys,'executable',p['executable']):
                return real_measure()
        assert measure()==facts
        with ExitStack() as stack:
            stack.enter_context(patch.object(R,'loaded_execution',return_value={'engine_image':image}))
            stack.enter_context(patch.object(R,'engine_metadata',side_effect=measure))
            stack.enter_context(patch.object(R,'execution_guard',return_value={'ok':True}))
            stack.enter_context(patch.object(L,'_local_runtime',return_value=(R,None)))
            import throughput as T
            stack.enter_context(patch.object(T,'child_environment',return_value={}))
            stack.enter_context(patch.object(L.subprocess,'Popen',side_effect=dispatch))
            try:L.run_research(f.root,job,sys.executable)
            except ReachedDispatch:reason="REACHED_DISPATCH"
            except ValueError as exc:reason=str(exc)
        actual_job=next(j for j in S.jobs(f.root) if j.get('attempt_id')==job['attempt_id'])
        folder=f.root/'items'/job['item']
        print(json.dumps(dict(plan=plan_version,actual=actual_version,reason=reason,loaded_files=nfiles,status=actual_job['status'],files=sorted(str(p.relative_to(folder)) for p in folder.rglob('*') if p.is_file()))),flush=True)
    finally:f.doCleanups()

for plan in ('2026.10','2026.11'):
    for actual in ('2026.10','2026.11'):
        scenario(plan,actual)
