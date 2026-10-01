"""CAS presentation repair; this command never sends or rewrites an old report."""
import json
from context import B,REMOTE,run,save,stage_files

stage_files([B/'report-boundary/candidate/operating_report.py',B/'report-boundary/test_compact.py',
             B/'natural-report-20260920-seal.json'])
out=run('BASE='+repr(REMOTE)+r'''
import datetime,hashlib,importlib.util,json,subprocess,sys
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);D=B/'report-boundary/deployment'
s=importlib.util.spec_from_file_location('cas',B.parent/'program_activation.py');io=importlib.util.module_from_spec(s);s.loader.exec_module(io)
target=R/'10_scripts/operating_report.py';candidate=B/'report-boundary/candidate/operating_report.py'
before=target.read_bytes();after=candidate.read_bytes()
assert io.sha(before)=='50c154d76a5fbfd5035ec2104d4c308b0a85c54dd513396872663a93e0bc0d9c'
assert io.sha((R/'00_root_seed/current_root_package.json').read_bytes())=='ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d'
compile(after,str(target),'exec')
p=subprocess.run([sys.executable,'-B',str(B/'report-boundary/test_compact.py')],capture_output=True,text=True,timeout=60)
test={'exit_code':p.returncode,'stdout':p.stdout,'stderr':p.stderr,'real_sends':0}
io.frozen(D/'native-tests.json',io.encoded(test));assert p.returncode==0,test
io.frozen(D/'operating_report.preimage.py',before)
io.frozen(D/'intent.json',io.encoded({'before_sha256':io.sha(before),'after_sha256':io.sha(after),'at':datetime.datetime.now(datetime.timezone.utc).isoformat()}))
with io.lock(R/'14_ledgers/.operating_report_deployment.lock'):
 io.replace_checked(target,before,after)
 try:
  sys.path.insert(0,str(R/'10_scripts'))
  s=importlib.util.spec_from_file_location('installed_report',target);mod=importlib.util.module_from_spec(s);s.loader.exec_module(mod)
  fixture=json.loads((B/'natural-report-20260920-seal.json').read_bytes())
  report=next(x['value'] for x in fixture['files'] if x['path'].endswith('0001.json'))
  body=mod.render_markdown(report);proof=mod._single_body_guard(body.encode(),body,4000)
  assert len(body)<=3900 and '-55.38112419' in body and '-50.98814109' in body
 except BaseException:
  io.replace_checked(target,after,before)
  assert target.read_bytes()==before
  raise
receipt={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'status':'PRESENTATION_REPAIR_DEPLOYED',
 'target':str(target),'before_sha256':io.sha(before),'after_sha256':io.sha(after),'tests':test,
 'installed_behavior':{'body_characters':len(body),'native_guard':proof,'rendered_sha256':io.sha(body.encode())},
 'old_failure_reproduced':True,'old_reports_unchanged':True,'real_sends':0,'independent_acceptance':False,
 'rollback_scope':'Exact preimage plus original4338character failure exercised in isolated behavior test, no production downgrade claimed'}
io.frozen(D/'receipt.json',io.encoded(receipt));print(json.dumps(receipt))
''',180)
save('report-boundary-deployment.json',out);print(json.dumps(out))
