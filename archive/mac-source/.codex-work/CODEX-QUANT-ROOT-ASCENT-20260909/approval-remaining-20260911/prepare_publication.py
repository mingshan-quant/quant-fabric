"""Append a dated coordination successor; preserve the prior complete entry."""
import hashlib,json,subprocess
from pathlib import Path
B=Path(__file__).resolve().parent
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
old=B.parent/'approval-interaction-20260911/PUBLISHED_ENTRY.md'
assert sha(old)=='aeb28e64a46b1ac622901601aa2d1ce18e95ce1c9bb2b077f55f6b207ee961bb'
assert (B/'cloud-entry-preimage.md').read_bytes()==old.read_bytes()+b'\n'
body=(B/'READINESS.md').read_text()
tail='\n## 本轮准备工件身份\n'
for name in ['source-receipt.json','fresh-preparation.json','interface-evidence.json','READINESS.md','receipt.json','evidence-index.json']:
 tail+='- '+name+' SHA256 '+sha(B/name)+'\n'
tail+='\n以上是准备和取证身份，不是独立验收。先前冻结文本包不重传、不修改。\n\n---\n# 前一轮原交付（保留历史，动态状态以上方新时点为准）\n\n'+old.read_text()
with (B/'PUBLISHED_ENTRY.md').open('x') as f:f.write(body+tail)
SSH=['ssh','-F','/dev/null','-i',str(Path.home()/'.ssh/aliyun_cloud_hub_01'),'-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','IdentityAgent=none','-o','StrictHostKeyChecking=yes','-o','LogLevel=ERROR','root@47.239.19.85']
p=subprocess.run(SSH+['cat /opt/quant-fabric/04_reports/'+B.parent.name+'/knowledge/latest_handoff.md'],capture_output=True,check=True,timeout=20)
with (B/'latest_handoff.md').open('xb') as f:f.write(p.stdout)
print(json.dumps({'entry_sha256':sha(B/'PUBLISHED_ENTRY.md'),'entry_bytes':(B/'PUBLISHED_ENTRY.md').stat().st_size,'latest_sha256':sha(B/'latest_handoff.md')},indent=2))
