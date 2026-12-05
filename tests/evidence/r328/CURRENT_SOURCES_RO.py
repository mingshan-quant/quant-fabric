import base64,hashlib,json
from pathlib import Path
root=Path('/opt/quant-fabric');cfg=json.loads((root/'09_configs/research_executor_v1/native_live_runtime.json').read_bytes())
base=root/'14_ledgers/research_live_consumer_v1'/cfg['selected_package_sha256']/'control'
gate=json.loads((base/'entry_gate.json').read_bytes());pin=gate['live_rule_revision_sha256']
raw=(base/'rule-revisions'/(pin+'.json')).read_bytes();assert hashlib.sha256(raw).hexdigest()==pin
revision=json.loads(raw);out=[]
for rule in revision['rules']:
 files={}
 for name,key in [('strategy.py','strategy_sha256'),('params.json','params_sha256'),('config_fragment.json','config_fragment_sha256')]:
  b=(base/'rule-sources'/(rule[key]+'.blob')).read_bytes();assert hashlib.sha256(b).hexdigest()==rule[key]
  files[name]={'sha256':rule[key],'base64':base64.b64encode(b).decode()}
 out.append({'rule':rule,'files':files})
print(json.dumps({'revision_sha256':pin,'revision':revision,'members':out},sort_keys=True))
