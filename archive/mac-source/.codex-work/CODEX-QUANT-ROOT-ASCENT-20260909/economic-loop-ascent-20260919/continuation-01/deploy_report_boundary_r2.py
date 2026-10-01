"""Main-owned deterministic rendering repair; no report publication or send."""
import hashlib
import json
from context import B, REMOTE, run, save

candidate = B/'report-boundary-r2/candidate/operating_report.py'
digest = hashlib.sha256(candidate.read_bytes()).hexdigest()
receipts = []
for p in (B/'report-boundary-r2/main-receipts').glob('*.json'):
    row = json.loads(p.read_bytes())
    if row.get('status') == 'NATIVE_TEST_PASS':
        receipts.append({'path':str(p.relative_to(B)), 'sha256':hashlib.sha256(p.read_bytes()).hexdigest(), 'value':row})
if not receipts:
    raise ValueError('native_qualification_required')
tests = receipts[-1]['value']['test_report']
if tests.get('candidate_sha256') != digest or tests.get('failures') != 0 or tests.get('errors') != 0:
    raise ValueError('native_test_candidate_binding')
out = run('BASE='+repr(REMOTE)+'\nAFTER='+repr(digest)+'\nTEST='+repr(receipts[-1])+'\n'+r'''
import datetime,hashlib,importlib.util,json,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'report-boundary-r2/deployment'
s=importlib.util.spec_from_file_location('cas',B.parent/'program_activation.py');io=importlib.util.module_from_spec(s);s.loader.exec_module(io)
target=R/'10_scripts/operating_report.py';candidate=B/'report-boundary-r2/candidate/operating_report.py'
before=target.read_bytes();after=candidate.read_bytes()
assert io.sha(before)=='ea83bc5317aa714caa81b98ff01da6af9f0a82d895644c1541530276f06b0ee7'
assert io.sha(after)==AFTER
assert io.sha((R/'00_root_seed/current_root_package.json').read_bytes())=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
compile(after,str(target),'exec')
io.frozen(D/'operating_report.preimage.py',before)
io.frozen(D/'intent.json',io.encoded({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'before':io.sha(before),'after':AFTER,'tests':TEST}))
folder=R/'04_reports/operating_daily/qf-daily-20260920-bj0600'
history={str(p):io.sha(p.read_bytes()) for p in [folder/'seal.json',folder/'current.json',*sorted((folder/'revisions').glob('*'))] if p.is_file()}
with io.lock(R/'14_ledgers/.operating_report_deployment.lock'):
    io.replace_checked(target,before,after)
    try:
        sys.path.insert(0,str(R/'10_scripts'))
        spec=importlib.util.spec_from_file_location('live_render_r2',target);mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        report=json.loads((folder/'revisions/0002.json').read_bytes())
        raw=mod.json_bytes(report)
        body=mod.render_markdown(report).encode()
        assert body==mod.render_markdown(json.loads(raw)).encode()
        assert '-55.38112419' in body.decode() and '-50.98814109' in body.decode()
        guard=mod.native_sender(R).preflight(body)
        assert mod.read_ready(folder,mod.stamp('2026-09-19T22:00:00+00:00')) is None,'old failed pair must not be blessed'
        assert all(io.sha(Path(p).read_bytes())==h for p,h in history.items())
    except BaseException:
        io.replace_checked(target,after,before)
        assert target.read_bytes()==before
        raise
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'DETERMINISTIC_RENDERER_DEPLOYED',
    'target':str(target),'before_sha256':io.sha(before),'after_sha256':AFTER,'tests':TEST,
    'installed_behavior':{'json_roundtrip_equal':True,'characters':len(body.decode()),'body_sha256':io.sha(body),'native_preflight':guard},
    'old_pair_not_blessed':True,'history_unchanged':history,'report_revision_created':False,'sends':0,
    'rollback':'exact CAS preimage retained; isolated old behavior reproduced; automatic restore on post-install qualification failure',
    'independent_acceptance':False}
io.frozen(D/'receipt.json',io.encoded(receipt));print(json.dumps(receipt))
''',90)
save('report-boundary-r2-deployment.json',out)
print(json.dumps({k:v for k,v in out.items() if k!='tests'}))
