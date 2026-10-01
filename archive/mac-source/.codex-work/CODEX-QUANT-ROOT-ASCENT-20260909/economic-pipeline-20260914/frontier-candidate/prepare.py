"""Copy exact captured controller bytes; no remote calls or execution."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
source=HERE.parent/'audit-economics/final-scope-20260914T014510909098Z.json'
row=json.loads(source.read_text())['files']['/opt/quant-fabric/10_scripts/v81_information_gain_controller.py']
raw=row['text'].encode();assert hashlib.sha256(raw).hexdigest()==row['sha256']
for folder in ('preimage','candidate'):
    p=HERE/folder/'v81_information_gain_controller.py';p.parent.mkdir(parents=True,exist_ok=True)
    with p.open('xb') as f:f.write(raw)
with (HERE/'preimage.json').open('x') as f:json.dump({'source_capture':str(source),'capture_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'source_sha256':row['sha256'],'bytes':len(raw)},f,indent=2)
