"""Reproduce native JSON-order render drift using captured bytes only."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode=True
D=Path(__file__).resolve().parent
F=D.parent/'report-migration/fixture/10_scripts'
sys.path.insert(0,str(F))
import operating_report as m
import reporting_dimensions as dimensions

capture=json.loads((D/'native-readonly.json').read_bytes())
files=capture['files']
for name,row in files.items():
    if row['exists']:
        assert hashlib.sha256(row['text'].encode()).hexdigest()==row['sha256']
j=json.loads(files['revisions/0002.json']['text'])
stored=files['revisions/0002.md']['text']
assert m.render_markdown(j)!=stored

# Reconstruct only dictionary insertion order from the pinned producers.
# Metric order comes from groups(); bucket order comes from retained item order.
# No values, counters, prose, timestamps, or source identities are changed.
restored=copy.deepcopy(j)
paired=any('paired_development_receipts' in d['metrics'] for d in restored['seven_dimensions']['dimensions'])
for d,group in zip(restored['seven_dimensions']['dimensions'],dimensions.groups(paired)):
    if d['name']==dimensions.NAMES[3]:group+=('engineering_net_change',)
    assert set(group)==set(d['metrics'])
    d['metrics']={k:d['metrics'][k] for k in group}
sep=restored['separations']
order=list(dict.fromkeys(item['bucket'] for item in sep['items']))
assert set(order)==set(sep['buckets']), 'RETAINED_ITEMS_DO_NOT_PROVE_ALL_BUCKET_ORDER'
sep['buckets']={k:sep['buckets'][k] for k in order}
assert restored==j
assert m.json_bytes(restored)==m.json_bytes(j)
assert m.render_markdown(restored)==stored
assert m.render_markdown(json.loads(m.json_bytes(restored)))!=stored

with tempfile.TemporaryDirectory(dir=D,prefix='pair-') as td:
    folder=Path(td)
    for name,row in files.items():
        if row['exists']:
            p=folder/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(row['text'].encode())
    ready=m.read_ready(folder,m.stamp('2026-09-19T22:00:00+00:00'))
    assert ready is None

# A local-only canonical-input rendering composition is permutation invariant.
# This is a diagnostic demonstration, not a deployed repair or acceptance.
def canonical_render(value):return m.render_markdown(json.loads(m.json_bytes(value)))
assert canonical_render(restored)==canonical_render(j)
assert len(canonical_render(j))<=3900
out={'status':'REPRODUCED_NATIVE_RENDER_ORDER_DEFECT','checks_passed':8,
     'cold_read_ready':False,'native_read_ready':capture['read_ready'],
     'semantic_dict_equal':restored==j,'serialized_bytes_equal':m.json_bytes(restored)==m.json_bytes(j),
     'producer_order_reconstructs_exact_stored_md':True,
     'bucket_order_from_retained_items':order,
     'stored_md_characters':len(stored),'roundtrip_render_characters':len(m.render_markdown(j)),
     'original_history_and_revision_two_modified':False,'hub_writes':0,'sends':0,
     'source_sha256':hashlib.sha256((F/'operating_report.py').read_bytes()).hexdigest(),
     'native_capture_sha256':hashlib.sha256((D/'native-readonly.json').read_bytes()).hexdigest()}
raw=(json.dumps(out,indent=2)+'\n').encode();p=D/'reproduction.json'
with p.open('xb') as stream:stream.write(raw)
print(json.dumps(out,indent=2))
