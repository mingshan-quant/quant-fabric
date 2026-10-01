"""Record destination-specific receipts and the exact remaining daily integration gap."""
import base64
import gzip
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from prepare import HERE,C,io,REMOTE_H
sys.path.insert(0,str(C));import context
context.SSH.insert(1,'-C')

def main():
    mirror=C.parent.parent/'knowledge'
    state=json.loads((mirror/'runtime/pull-state.json').read_bytes())
    run=json.loads((mirror/'runtime/last-run.json').read_bytes())
    entry=Path('/Users/dengmingshan/Desktop/明山的知识库日志obsidian/明山的知识库日志/CODEX-QUANT-ROOT-ASCENT-20260909.md')
    raw=entry.read_bytes();assert io.sha(raw)==state['entry_sha256']
    content=raw[raw.index(b'<!-- quant-handoff '):].split(b'\n## Offline Return Reconciliation',1)[0]
    assert io.sha(content)==state['remote_sha256']
    assert b'child02' in content and b'13.59%' in content and b'knowledge-closure-20260921-r48-economic-truth-r27' in content
    mac={'at':datetime.now(timezone.utc).isoformat(),'entry':str(entry),'entry_sha256':io.sha(raw),'remote_sha256':state['remote_sha256'],'revision':state['remote_revision'],'existing_consumer':str(mirror/'mac_handoff_pull.py'),'last_run':run,'content_readback_verified':True,'source':'HUB_MACHINE_HANDOFF_NOT_FULL_HUMAN_SOURCE','google_not_proven_by_mac':True}
    io.frozen(HERE/'mac-readback.json',io.encoded(mac))
    native=json.loads((HERE/'native-publication-readback.json').read_bytes())
    natural=json.loads((HERE/'natural-publication-readback.json').read_bytes())
    consumer=json.loads(natural['files']['native-publication/consumer-state.json']['text'])
    read=json.loads((HERE/'daily-consumer-proof.json').read_bytes())
    daily={'at':read['at'],'not_natural_seal':True,'existing_read_only_consumer':'/opt/quant-fabric/10_scripts/reporting_snapshot.py',
      'economic_projection':{'function':'project_events','r10_results':read['r10_events'],'development_not_independent':all(e['economic_level']=='DEVELOPMENT_ONLY' for e in read['r10_events'])},
      'next_state':read['supply'],
      'exact_gap':{'consumer':'/opt/quant-fabric/10_scripts/reporting_dimensions.py','sha256':read['dimensions']['sha256'],'function':'collect_auxiliary / capacity_observation','source':'14_ledgers/capacity_history_v1.json','current_semantics':'CURRENT_MOUNT_SAMPLES; sample-to-sample net, explicitly not causal cleanup return','missing':'Frozen batch capacity U0/U1, 13.59percent partial,20percent target,2158604288 byte gap; no reader of knowledge/delivery-checkpoint.json in reporting_snapshot/reporting_dimensions','handoff_to':'Main, existing report consumer only; no source override or new scheduler by this sidecar'},
      'parent_scope':'read_research_supply binds current child policy/status, not a full parent cap/remaining resource statement','scheduled_time_unchanged':'06:00 seal /06:05 delivery Asia/Shanghai'}
    io.frozen(HERE/'daily-integration-handoff.json',io.encoded(daily))
    final={'at':mac['at'],'scope':'delegated knowledge source/checkpoint/publication only','source':json.loads((HERE/'r27/source-commit-readback.json').read_bytes())['commit'],'google_original_summary':native['invocations'][0]['result'],'google_machine_handoff':native['invocations'][2]['result'],'natural_machine_publisher':consumer,'mac':mac,'daily_gap':daily['exact_gap'],'history_preserved':['R47','R48','r25','r26','old checkpoint roles','old requests/results/allocations'],'no_native_acceptor_started':True,'no_research_dispatch':True,'no_budget_or_production_code_mutation':True,'process_ownership':'PIDs1572753/1574808 still stdin sleepers at fresh-read; time/comm insufficient to attribute to this sidecar; neither killed','economic_classification':'R10child01 sample replication; R10child02 distinct weak-negative mechanism-improvement developer sample; independent profit/OOS not claimed','next_receiver':'Main integrates only daily frozen-capacity/parent detail gap; existing Hub publisher and Mac pull remain consumers'}
    io.frozen(HERE/'PUBLICATION_RETURN.json',io.encoded(final))
    names=['mac-readback.json','native-publication-readback.json','natural-publication-readback.json','daily-integration-handoff.json','PUBLICATION_RETURN.json']
    # Keep custody of the new receipts in the existing same-Mission report directory.
    payload={n:base64.b64encode((HERE/n).read_bytes()).decode() for n in names}
    packed=base64.b64encode(gzip.compress(io.encoded(payload))).decode()
    code='BASE='+repr(str(REMOTE_H/'publication'))+'\nPACKED='+repr(packed)+'\n'+r'''
import base64,gzip,hashlib,json
from pathlib import Path
B=Path(BASE);out=[]
for name,text in json.loads(gzip.decompress(base64.b64decode(PACKED))).items():
 assert Path(name).name==name;raw=base64.b64decode(text);p=B/name
 if p.exists():
  # Native publisher's original JSON has an equivalent encoder, not necessarily identical spacing.
  if p.read_bytes()!=raw:
   assert json.loads(p.read_bytes())==json.loads(raw),'conflicting receipt';raw=p.read_bytes()
 else:
  with p.open('xb') as f:f.write(raw)
 out.append({'path':str(p),'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':len(raw)})
print(json.dumps({'receipts':out,'readback_verified':True}))
'''
    receipt=context.run(code,60);io.frozen(HERE/'final-hub-custody.json',io.encoded(receipt))
    print(json.dumps({'entry':str(REMOTE_H/'publication/PUBLICATION_RETURN.json'),'sha256':io.sha((HERE/'PUBLICATION_RETURN.json').read_bytes()),'mac_revision':mac['revision'],'natural_publisher':consumer,'hub_custody':receipt},indent=2))

if __name__=='__main__':main()
