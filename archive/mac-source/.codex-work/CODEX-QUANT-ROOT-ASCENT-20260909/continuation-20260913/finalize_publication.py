"""Record separate verified destinations without accepting this Builder's work."""
import json
from deploy_worker import run, save, REMOTE

CODE='BASE='+repr(REMOTE)+r'''
import datetime,hashlib,json,pathlib
B=pathlib.Path(BASE);D=B.parent;R=pathlib.Path('/opt/quant-fabric')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
read=lambda n:json.loads((B/n).read_bytes())
frozen=read('frozen-receipt.json');manifest=pathlib.Path(frozen['manifest']['path'])
assert sha(manifest)==frozen['manifest']['sha256']
original=D/'integrated-20260912/frozen/delivery-manifest.json'
assert sha(original)=='7d06d9cc7150ea4d83405df7d3cea0a1efb0807a5d5c3c053df24853ed75664e'
registry=json.loads((R/'14_ledgers/canonical_delivery_registry_state.json').read_bytes())
matches=[x for x in registry['deliveries'] if x['delivery_identity']==frozen['registry_discovery']['delivery_identity']]
assert len(matches)==1
index=json.loads((D/'knowledge/delivery-checkpoint.json').read_bytes())
coord=next(x for x in index['entries'] if x['role']=='coordination')
assert coord['path']=='knowledge-closure-20260913-continuation/coordination.json'
assert sha(D/coord['path'])==coord['sha256']
source=read('receipt.json');cloud=read('google-package-receipt.json');summary=read('google-summary-readback.json');mac=read('mac-readback.json')
assert sha(B/'owner-continuation.txt')==source['source_sha256']
assert cloud['full_utf8_readback'] and summary['full_utf8_readback']
assert summary['sha256']==mac['source_sha256'] and summary['revision']==mac['revision']
result={'mission':D.name,'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'frozen_manifest':frozen['manifest'],'unchanged_original_manifest_sha256':sha(original),
 'source_custody':{'Hub':str(B/'owner-continuation.txt'),'sha256':source['source_sha256'],
  'Google_source_file':'1TlhgONo-fsZk7xAs_N8fNC02BmFmH1-Q','Google_source_readback':read('google-source-readback.json')},
 'session_publication':{'package':cloud,'readable_entry':read('google-entry-readback.json'),'current_summary':summary},
 'unattended_Hub_publication':{'local_projection':read('knowledge-index-receipt.json'),
  'Google':read('interfaces.json')['Google_preflight'],'new_google_credentials_created':False},
 'Mac_actual_mirror':mac,'current_coordination_index':coord,
 'mirror_index_note':'The old Mac index role remains a dated historical receipt; current coordination points to THIS complete four-segment receipt. No infinite mirror-hash/index self-reference loop.',
 'actual_acceptance_intake':matches[0],'independent_acceptance':False,'canonical_acceptance_created_by_builder':False,
 'review_claim_and_signed_consumption':'NOT_OBSERVED; notification or intake does not satisfy it',
 'next_receivers':{'engineering_acceptance':'existing Hermes qualified intake, original standard; no stopped-session relaunch',
  'research':'same-Mission engineering and Hermes governance: exact paired execution, identity/metering, REOPEN and actual allocation remain',
  'Google_long_lived':'existing native publisher after genuine Google account client/offline grant'},
 'economic_delta':{'development':0,'independent_positive':0,'independent_negative':0,'boundary':0},
 'new_model_calls':0,'new_economic_dispatches':0,'new_scheduler':False,
 'whole_mission_complete':False,'requires_owner_terminal_or_multi_file_relay':False,
 'not_NONE_claim':'Long-lived account consent and suitable native acceptance permission remain; no new research budget grant. Exact executor and routing gaps are engineering obligations, not missing Owner HOW authorization.'}
with (B/'final-publication-receipt.json').open('x') as f:json.dump(result,f,ensure_ascii=False,indent=2)
print(json.dumps(result))
'''
if __name__=='__main__':save('final-publication-receipt.json',run(CODE))
