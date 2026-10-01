"""Freeze the reference-only successor and already prepared local request."""
from datetime import datetime, timezone
import difflib
import json
import publish_knowledge_r2 as p


def identity(path):
    raw = p.k.read(path)
    return {'path':str(path),'sha256':p.k.sha(raw),'bytes':len(raw)}


HERE=p.HERE
old=identity(HERE/'DELIVERY.json')
assert old['sha256']=='8d66f9634b09f9c403d75444a67a6bf399b29480e2f257100de4fded645cc17f'
test=HERE/'test-result-r2-8eba371e43be88d24f7c6f10541347addd1001dc9700f755da52ec14130659de.json'
proof=p.k.parse(p.k.read(test))
assert proof['pass'] and proof['tests']==6
assert all(identity(HERE/name)['sha256']==sha for name,sha in proof['sources'].items())
request=p.read_json('knowledge-adapter/inputs/request.json')
c=p.read_json('knowledge-adapter/inputs/coordination.json')
assert 'delivery_facts' not in c and c['role']=='coordination'
assert len(p.local_reference(c['delivery_facts_reference']))==64268
assert c['frozen_manifest']['sha256']=='93a05bae29cea0acd6bf696e9dc9a899542941f21c8744317f641023cca44715'
raw=p.k.read(p.B/'cloud-delivery/BUILDER_EVIDENCE.txt')
assert raw==p.k.read(p.B/'cloud-delivery/builder-readback.txt') and len(raw)==92249
assert p.k.sha(raw)=='f474957fdaaf3b354e24ca1fe24a54f9945d88e63704e4789affa99ff4b8a723'
for before,after in [('publish_knowledge.py','publish_knowledge_r2.py'),('finish_publication.py','finish_publication_r2.py')]:
    delta=''.join(difflib.unified_diff((HERE/before).read_text().splitlines(True),(HERE/after).read_text().splitlines(True),fromfile=before,tofile=after))
    p.k.immutable(HERE/(after+'.diff'),delta.encode())
files=['publish_knowledge_r2.py','finish_publication_r2.py','test_interfaces_r2.py',
       'freeze_adapter_r2.py','inspect_consumers_r2.py','publish_knowledge_r2.py.diff','finish_publication_r2.py.diff',
       'consumer-source-r2-7e814b6bc2d7f9790c0186d643535af1de31d6ffaa4d95475bcb6f6bd378b37e.json',
       'inputs/request.json','inputs/source-reference.json','inputs/coordination.json','inputs/cloud-reference.json']
receipt={'at':datetime.now(timezone.utc).isoformat(),'status':'R2_READY_PREPARED_LOCAL_REQUEST',
    'supersedes_staged_only':old,'target':p.TARGET,'same_inputs_directory':str(HERE/'inputs'),
    'full_facts_reference':c['delivery_facts_reference'],'actual_coordination_bytes':identity(HERE/'inputs/coordination.json')['bytes'],
    'consumer_contract':{
        'finalizer':'build_records reads mission/frozen_manifest/canonical_acceptance/whole_mission_complete/qualified_review_claimed/next_receiver; finalizer does not consume delivery_facts.',
        'observer':'mission_live_facts.knowledge_records reads role/path/sha256/recorded_at and verifies <=65536-byte body; render projects references, not body fields.',
        'index_writer':'validate_entry checks exact role/path/sha256/recorded_at and full body hash.',
        'retained':'All consumed fields plus explicit scoped prior acceptance, SOP-2.13 next action, and full hash/bytes facts reference remain; no textual truncation.'},
    'test_receipt':identity(test),'files':[identity(HERE/name) for name in files],
    'cloud_full_readback':{'bytes':len(raw),'sha256':p.k.sha(raw),'source':'Main connector receipt and local exact readback; no connector calls by adapter'},
    'next':'Main runs publish_knowledge_r2 stage/plan/apply then finish_publication_r2 pull/mac/final via existing transports. Do not rerun preparation with altered immutable request.',
    'Hub_writes':0,'Google_calls':0,'new_scheduler':False,'publication_performed':False,'independent_acceptance':False}
out=p.save('DELIVERY-r2.json',receipt)
print(json.dumps({'delivery':identity(out),'publish':identity(HERE/'publish_knowledge_r2.py'),
                  'finish':identity(HERE/'finish_publication_r2.py'),'coordination_bytes':receipt['actual_coordination_bytes'],
                  'request':identity(HERE/'inputs/request.json')}))
