"""Scoped source custody and fresh integration context; no task admission."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tarfile

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B.parent / 'continuation-20260912'))
from collect import SSH

R = '/opt/quant-fabric'
D = R + '/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
PY = R + '/06_services/hermes/hermes-agent/venv/bin/python'
K = B.parent / 'knowledge-closure-20260912-received'

REMOTE = r'''
import datetime,hashlib,json,pathlib,socket,sqlite3,urllib.request
R=pathlib.Path('/opt/quant-fabric'); D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
assert socket.gethostname()=='cloud-hub-01'
for k,v in {'instance-id':'i-j6c5p1lit9c8w4oq4wlr','region-id':'cn-hongkong','eipv4':'47.239.19.85'}.items():
 assert urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k,timeout=3).read().decode().strip()==v
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'files':{}}
paths=['09_configs/hermes/scripts/dispatch_cross_asset_blind_hypothesis_v3_20260912.py',
       '10_scripts/v81_information_gain_controller.py',
       '04_reports/economic_mainline_qf_p_0018_closure_20260912_R1.json',
       '04_reports/qf_p_0018_approval_path_convergence_20260912_R1.json',
       '04_reports/cross_asset_blind_hypothesis_dispatch_v3_20260912.json',
       '14_ledgers/research_program_state.json']
for rel in paths:
 p=R/rel
 if p.exists():
  b=p.read_bytes();out['files'][rel]={'sha256':hashlib.sha256(b).hexdigest(),'text':b.decode()}
out['ledger_paths']=[p.name for p in (R/'14_ledgers').iterdir() if any(x in p.name for x in ('budget','approval','allocation','research','knowledge','discovery'))]
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
c.execute('PRAGMA query_only=ON')
out['recent_tasks']=[{'commit':r[0],'record':json.loads(r[1])} for r in c.execute('SELECT commit_seq,payload_json FROM outbox WHERE ledger_path=? ORDER BY commit_seq DESC LIMIT 20',(str(R/'14_ledgers/tasks.jsonl'),))]
out['commit3072']=[{'ledger':r[0],'record':json.loads(r[1])} for r in c.execute('SELECT ledger_path,payload_json FROM outbox WHERE commit_seq=3072')]
c.close()
out['source_receipt_hash']=hashlib.sha256((D/'knowledge-closure-20260912-received/receipt.json').read_bytes()).hexdigest()
print(json.dumps(out,ensure_ascii=False))
'''


def main():
    archive = io.BytesIO()
    with tarfile.open(fileobj=archive, mode='w') as tar:
        for p in sorted(K.iterdir()):
            tar.add(p, arcname=K.name+'/'+p.name, recursive=False)
    # Never replace a previous receipt. Identity is independently checked on readback.
    upload = f'test "$(hostname)" = cloud-hub-01 && test ! -e {D}/{K.name}/receipt.json && tar -xf - --no-same-owner -C {D}'
    exists = subprocess.run(SSH+[f'test -f {D}/{K.name}/receipt.json'], timeout=20).returncode == 0
    if not exists:
        subprocess.run(SSH+[upload], input=archive.getvalue(), check=True, timeout=30)
    result = subprocess.run(SSH+[PY+' -B -'], input=REMOTE, text=True, capture_output=True, check=True, timeout=60)
    data = json.loads(result.stdout)
    assert data['source_receipt_hash'] == hashlib.sha256((K/'receipt.json').read_bytes()).hexdigest()
    target = B/'context.json'
    with target.open('x') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    for rel, entry in data['files'].items():
        if rel.endswith('.py'):
            target = B/'source'/rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open('x') as f:
                f.write(entry['text'])
    print(json.dumps({'at':data['at'],'source_receipt_hash':data['source_receipt_hash'],'ledger_paths':data['ledger_paths']}))


if __name__=='__main__':
    main()
