"""Identity-gated staging of this same-Mission repair, without native review."""
import datetime,hashlib,json,pathlib,shlex,subprocess
B=pathlib.Path(__file__).resolve().parent
P='/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/approval-interaction-20260911'
SSH=['ssh','-F','/dev/null','-i','/Users/dengmingshan/.ssh/aliyun_cloud_hub_01','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','root@47.239.19.85']
def stage(names):
    script='''
import pathlib,hashlib,json,sys,socket,urllib.request
assert socket.gethostname()=='cloud-hub-01'
for k,v in [('instance-id','i-j6c5p1lit9c8w4oq4wlr'),('region-id','cn-hongkong'),('eipv4','47.239.19.85')]:
 assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v
B=pathlib.Path('''+repr(P)+''');B.mkdir(exist_ok=True,mode=0o700)
out={}
for n,s in json.load(sys.stdin).items():
 p=B/n;assert not p.is_symlink() and '..' not in pathlib.Path(n).parts
 p.parent.mkdir(exist_ok=True,parents=True)
 data=s.encode()
 if p.exists():assert p.read_bytes()==data,'FROZEN_STAGE_CONFLICT'
 else:
  with p.open('xb') as f:f.write(data)
 out[n]=hashlib.sha256(p.read_bytes()).hexdigest()
print(json.dumps(out))
'''
    r=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -c '+shlex.quote(script)],input=json.dumps({n:(B/n).read_text() for n in names}),text=True,capture_output=True,timeout=60)
    if r.returncode:raise RuntimeError(r.stderr)
    return json.loads(r.stdout)
if __name__=='__main__':
    import sys
    if len(sys.argv)>1:print(json.dumps(stage(sys.argv[1:])));raise SystemExit()
    receipt={'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','received_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
      'source_url':'https://drive.google.com/file/d/19ghLZ4OzJzQyJaj51_v9DYmfMvSRdPaD/view',
      'source_modified_at':'2026-09-11T07:57:52.675Z','source_sha256':hashlib.sha256((B/'received-contract.txt').read_bytes()).hexdigest(),
      'hash_scope':'materialized UTF8 connector readable response','source_bytes':(B/'received-contract.txt').stat().st_size,
      'scope':'same-Mission approval interaction engineering, no old-session revival, no approval override, no new economic attempts',
      'existing_session':'20260911_142423_3d852b','builder':'Codex','independent_acceptor':'Hub Hermes; not yet running'}
    with (B/'source-receipt.json').open('x') as f:json.dump(receipt,f,indent=2)
    print(json.dumps(stage(['received-contract.txt','source-receipt.json','fresh-p0.json','fresh_probe.py','stage.py'])))
