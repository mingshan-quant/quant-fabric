"""Read exact engineering evidence from canonical index, not filename/mtime guesses."""
from pathlib import Path
import json
import sqlite3
import sys
from datetime import datetime, timezone
R=Path('/opt/quant-fabric')
D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/research/claim-no-result-20260911'
sys.path.insert(0,str(D.parent))
from deploy_api_pin_guard import host_identity,sha
from build_frozen_program import freeze
host_identity()
ids=['root-ascent-20260909-v10-claim-custody-readonly-001',
     'root-ascent-20260909-v10-claim-custody-readonly-002',
     'root-ascent-20260909-v10-claim-transport-canary-001',
     'worker-self-update-local-01-001-091','worker-auth-canary-local-01-2825aa648677']
ids += ['worker-self-update-local-01-001-092','worker-auth-canary-local-01-85656bd405ba']
ids += ['root-ascent-20260909-v10-claim-reply-canary-001']
c=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True)
proof=[]
for tid in ids:
    rows=c.execute("SELECT commit_seq,ordinal,ledger_path,payload_json,payload_sha256 FROM outbox WHERE json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal",(tid,)).fetchall()
    for seq,ordinal,ledger,raw,pin in rows:
        row=json.loads(raw)
        clean={k:row[k] for k in ('task_id','timestamp','status','summary','stored_as','content_sha256','size_bytes','evidence_id','evidence_type') if k in row}
        clean.update(commit_seq=seq,ordinal=ordinal,ledger_path=ledger,payload_sha256=pin)
        if ledger.endswith('/evidence_index.jsonl'):
            filename=row['stored_as'];assert Path(filename).name==filename
            p=R/'03_evidence/inbox'/filename
            b=p.read_bytes();assert sha(b)==row['content_sha256'] and len(b)<2*1024*1024
            # Uploads are original engineering evidence; source remains intact.
            target=D/'received'/filename
            target.parent.mkdir(exist_ok=True)
            if target.exists():assert target.read_bytes()==b
            else:target.write_bytes(b)
            clean['source_path']=str(p);clean['custody_copy']=str(target)
            if tid in ids[:2]:
                value=json.loads(b)
                import re
                print(json.dumps({'custody_evidence_path':str(target),
                    'gaps':value.get('gaps'),'worker_version':value.get('worker_version'),
                    'log_rows':[{'name':r['name'],'times':r.get('first_last_observed_log_time'),
                         'excerpt_count':len(r.get('redacted_excerpts',[])),
                         'relevant':[x for x in r.get('redacted_excerpts',[]) if
                            re.search(r'(?i)claim|error|failed|exception|timeout|calendar-control|execut',x['text'])][:60]}
                        for r in value.get('rows',[]) if r.get('role')=='worker_log']}))
        proof.append(clean)
c.close()
path=D/('machine-chain-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
freeze(path,{'at':datetime.now(timezone.utc).isoformat(),'rows':proof,'synthetic_economic_evidence':False})
print(json.dumps({'receipt_path':str(path),'sha256':sha(path.read_bytes()),'events':len(proof)}))
