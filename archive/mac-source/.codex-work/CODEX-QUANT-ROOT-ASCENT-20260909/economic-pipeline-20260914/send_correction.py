"""One requested same-ID real report correction, using its retained send owner."""
import json
from context import B, REMOTE, run, save, stage_files


def main():
    if (B / 'runtime/correction-send.json').exists():
        print((B / 'runtime/correction-send.json').read_text())
        return
    result = run('BASE=' + repr(REMOTE) + r'''
from pathlib import Path
import datetime,hashlib,json,sys
R=Path('/opt/quant-fabric');B=Path(BASE);D=R/'04_reports/operating_daily/qf-daily-20260914-bj0600'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
expected={'seal.json':'e8335d7665794879ce15a480c58909e122ae141773ab08b5f82a71d6b44982a7',
 'delivery.json':'7252811b203ff0bbf79c82b42ce3390c70dbb91a37c49344235948f81b0fc1d0',
 'delivery_message.md':'ae340d61648dbc62e38bc8bb54b6fa62613b645f7f2e4d3eb5f36986f3c2b857',
 'revisions/0001.md':'ae340d61648dbc62e38bc8bb54b6fa62613b645f7f2e4d3eb5f36986f3c2b857',
 'revisions/0002.md':'2013aaa62b1cdbc9f22debcddea60e8df1d12d03f702cc49d7bc8be0f7be356b',
 'revisions/0002.json':'f6d14f7a2f4c9e51366ee62c31c9fa2ce6954c4fb91957afd0914a855843f4e4'}
for path,hash_value in expected.items():assert sha(D/path)==hash_value,'REPORT_CHANGED'
assert sha(R/'10_scripts/operating_report.py')=='bc2400ddef9e4575e81c6e3eb7268ee6e69fa155a54a0502babda769204f8933'
sys.path.insert(0,str(R/'10_scripts'));import operating_report as report
request=report.request_correction(R,end='2026-09-13T22:00:00Z',revision=2,
 expected_md_sha256=expected['revisions/0002.md'])
exit_code=report.run_delivery(R,requested_correction=request['request_id'])
folder=D/'revision_delivery/0002'
objects={}
for p in folder.iterdir():
 if p.is_file():
  raw=p.read_bytes();objects[p.name]={'path':str(p),'bytes':len(raw),'sha256':sha(p)}
  if p.suffix=='.json':objects[p.name]['value']=json.loads(raw)
for path,hash_value in expected.items():assert sha(D/path)==hash_value,'OLD_EVIDENCE_CHANGED'
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'invocation_exit':exit_code,
 'objects':objects,'old_artifacts_unchanged':expected,'manual_correction_not_natural_0605':True,
 'new_research_attempts':0,'native_approval_sessions_started':0,
 'recipient_read':'UNKNOWN','canonical_acceptance':False}
path=B/'runtime/correction-send.json'
raw=(json.dumps(out,ensure_ascii=False,indent=2)+'\n').encode()
if path.exists():assert path.read_bytes()==raw
else:
 with path.open('xb') as f:f.write(raw)
print(json.dumps(out))
''', 120)
    save('runtime/correction-send.json', result)
    print(json.dumps(result))


if __name__ == '__main__':
    main()
