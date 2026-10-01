"""Scope-approved single-method compact renderer CAS; no generation or delivery."""
import base64
import gzip
import json
from pathlib import Path
import subprocess
import sys

Q=Path(__file__).resolve().parent;C=Q.parents[2]
sys.path.insert(0,str(C));import context
context.SSH.insert(1,'-C')


def main():
    tests={}
    for file in ('test_frozen_capacity.py','test_deploy_capacity.py','test_compact_capacity.py'):
        p=subprocess.run([sys.executable,'-B',str(Q/file)],capture_output=True,text=True)
        tests[file]={'exit':p.returncode,'stdout':p.stdout,'stderr':p.stderr}
        assert p.returncode==0,p.stderr
    (Q/'deployment-tests.json').write_text(json.dumps(tests,indent=2)+'\n')
    names=['candidate/operating_report.py','preimage/operating_report.py','test_compact_capacity.py','deployment-tests.json']
    packed=base64.b64encode(gzip.compress(json.dumps({n:base64.b64encode((Q/n).read_bytes()).decode() for n in names}).encode())).decode()
    code='BASE='+repr(context.REMOTE+'/r48-continuation/economic-truth/daily-capacity-candidate')+'\nPACKED='+repr(packed)+'\n'+r'''
import ast,base64,gzip,importlib.util,json,sys
from datetime import datetime,timezone
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);C=B.parents[2];D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
s=importlib.util.spec_from_file_location('compact_io',C.parent/'program_activation.py');io=importlib.util.module_from_spec(s);s.loader.exec_module(io)
for n,v in json.loads(gzip.decompress(base64.b64decode(PACKED))).items():
 assert not Path(n).is_absolute() and '..' not in Path(n).parts;io.frozen(B/n,base64.b64decode(v))
before=(B/'preimage/operating_report.py').read_bytes();after=(B/'candidate/operating_report.py').read_bytes()
def without(raw):
 t=ast.parse(raw);t.body=[n for n in t.body if not isinstance(n,ast.FunctionDef) or n.name!='_compact_operating_markdown'];return ast.dump(t,include_attributes=False)
assert without(before)==without(after)
compile(after,'operating_report.py','exec')
path=R/'10_scripts/operating_report.py'
with io.lock(D/'knowledge/runtime/delivery-checkpoint.lock'):
 assert path.read_bytes()==before,'compact_CAS_conflict'
 io.frozen(B/'deployment-preimage/operating_report.py',before)
 io.replace_checked(path,before,after)
try:
 sys.path.insert(0,str(R/'10_scripts'))
 import reporting_snapshot as snap,operating_report as report
 now=datetime.now(timezone.utc).isoformat()
 snapshot=snap.collect_snapshot(R,window_end='2026-09-20T22:00:00Z',observed_at=now)
 result=report.project_report(snapshot,as_of=now,generated_at=now,revision=1)
 md=report.render_markdown(result)
 assert md==report._compact_operating_markdown(result)
 assert '2158604288B' in md and 'BATCH_NET' in md and '目标未达' in md and len(md)<=3900
 fresh=json.loads((B/'deployment-fresh.json').read_bytes())
 assert all(io.sha(Path(row['path']).read_bytes())==row['sha256'] for row in fresh['natural'])
 io.frozen(B/'compact-runtime-proof/snapshot.json',io.encoded(snapshot))
 io.frozen(B/'compact-runtime-proof/report.json',io.encoded(result))
 io.frozen(B/'compact-runtime-proof/original-caller-render.md',md.encode())
 proof={'at':datetime.now(timezone.utc).isoformat(),'scope':'ONLY_EXISTING_COMPACT_RENDERER_METHOD',
  'code':{'path':str(path),'before_sha256':io.sha(before),'sha256':io.sha(after)},
  'reporting_dimensions_sha256':io.sha((R/'10_scripts/reporting_dimensions.py').read_bytes()),
  'checkpoint_sha256':io.sha((D/'knowledge/delivery-checkpoint.json').read_bytes()),
  'original_caller_snapshot_pass':True,'actual_compact_renderer_has_batch':True,'render_chars':len(md),
  'render_sha256':io.sha(md.encode()),'snapshot_sha256':io.sha(io.encoded(snapshot)),
  'natural_report_all_bytes_unchanged':True,'qq_sent':False,'new_report_generated':False,
  'independent_acceptance':'PENDING_COMBINED_DELTA','tests':'18 parser/caller + 3 CAS/restore + 7 compact tests',
  'recovery':'ISOLATED_FUNCTIONAL_RESTORE_VERIFIED; NO_PRODUCTION_ROLLBACK_REQUIRED'}
 io.frozen(B/'compact-runtime-proof/receipt.json',io.encoded(proof))
 print(json.dumps(proof))
except Exception:
 with io.lock(D/'knowledge/runtime/delivery-checkpoint.lock'):
  if path.read_bytes()==after:io.replace_checked(path,after,before)
 raise
'''
    result=context.run(code,120)
    context.save('r48-continuation/economic-truth/daily-capacity-candidate/COMPACT_DEPLOYMENT_RETURN.json',result)
    print(json.dumps(result,indent=2))


if __name__=='__main__':main()
