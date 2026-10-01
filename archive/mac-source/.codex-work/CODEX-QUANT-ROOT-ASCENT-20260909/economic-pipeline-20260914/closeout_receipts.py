"""Append destination-specific receipts to the frozen delivery, without editing it."""
import datetime
import hashlib
import json
from context import B, REMOTE, run, save, stage_files

def main():
    natural=json.loads((B/'runtime/post-freeze-receivers.json').read_bytes())
    google=json.loads((B/'runtime/google-summary-readback.json').read_bytes())
    identity=json.loads((B/'runtime/final-identity-readback.json').read_bytes())
    paths=[B/p for p in ('runtime/post-freeze-receivers.json','runtime/PLAN_ACTIVATION_SCOPE.md',
                        'runtime/google-summary-readback.json','runtime/google-summary-connector.json',
                        'runtime/knowledge-index-update.json','runtime/final-identity-readback.json',
                        'runtime/publication-material-stage.json','GOOGLE_SCOPED_SUMMARY.md',
                        'publish_existing_index.py','observe_existing_receivers.py','verify_frozen_readback.py','closeout_receipts.py')]
    refs=[]
    for p in paths:
        raw=p.read_bytes();refs.append({'path':REMOTE+'/'+str(p.relative_to(B)),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw)})
    receipt={'schema':'qf_post_freeze_destination_receipts_v1','at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
             'mission':'CODEX-QUANT-ROOT-ASCENT-20260909','continuation':'QF-20260914-ECONOMIC-PIPELINE-CLOSURE-R1',
             'frozen_manifest_sha256':'24d3de54fdbc7f539b179babfcbcaa7e87ec3c988d84d6f14db99ce2ceb029fd',
             'immutable_delivery_rewritten':False,'references':refs,
             'identity_verification':identity['status'],'hub_and_mac':natural['status'],
             'hub_revision':natural.get('publication_revision'),
             'google_current_session':google,'google_offline':'WAIT_GOOGLE_OFFLINE_GRANT',
             'google_navigation_update_retried':False,'held16_retransferred':False,
             'acceptance':natural.get('delivery_registry',[]),'hermes_review_receipt_claimed':False,
             'registry_or_notification_not_review':True,'new_economic_attempts':0,'new_economic_evidence':0,
             'prepared_plan':'Exact R2 quality-validated, not granted or formally published; two-child autonomous activation remains unverified',
             'next_receivers':{'engineering':'cloud-hub-01 / Hermes qualified review of frozen scopes',
                               'research':'Owner finite decision then existing legitimate governance registration; no old grant reuse',
                               'knowledge':'existing Hub projection and Mac receiver; offline Google awaits real grant'},
             'scope_status':'BUILDER_DELIVERY_WITH_REVIEW_AND_ALLOCATION_GAPS_NOT_WHOLE_MISSION_COMPLETE'}
    p=save('runtime/post-freeze-receipt.json',receipt)
    staged=stage_files(paths+[p])
    save('runtime/post-freeze-stage.json',staged)
    proof=run('P='+repr(REMOTE+'/runtime/post-freeze-receipt.json')+r'''
import hashlib,json
from pathlib import Path
p=Path(P);raw=p.read_bytes();v=json.loads(raw)
for r in v['references']:
 b=Path(r['path']).read_bytes();assert hashlib.sha256(b).hexdigest()==r['sha256'] and len(b)==r['bytes']
print(json.dumps({'path':str(p),'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),'all_references_match':True}))
''')
    save('runtime/post-freeze-hub-readback.json',proof)
    print(json.dumps(proof))

if __name__=='__main__':
    main()
