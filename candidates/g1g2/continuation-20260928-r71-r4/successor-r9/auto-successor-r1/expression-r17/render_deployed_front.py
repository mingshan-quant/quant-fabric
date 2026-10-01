"""Pure installed renderer replay; no historical seal or outbound publication."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1'
sys.path.insert(0,str(ROOT/'10_scripts'))
import operating_report as R
source=BASE/'report-human-front-r17/preimage/04_reports/0001.json'
data=source.read_bytes();snapshot=json.loads(data);before=json.dumps(snapshot,sort_keys=True)
body=R.render_markdown(snapshot)
assert json.dumps(snapshot,sort_keys=True)==before
faces=('经济等级','实盘缺口','G2 改法采用','实际接收','Jev','资源样本','Owner必要动作','知识覆盖')
assert all(face in body for face in faces)
assert len(body)<=3900 and '北京时间 [09-29 06:00, 09-30 06:00)' in body
assert Path(R.__file__)==ROOT/'10_scripts/operating_report.py'
out=BASE/'expression-r17/report-live-render';out.mkdir(parents=True,exist_ok=True)
md=out/'same-sealed-input-render.md';md.write_text(body)
result=dict(at=datetime.now(timezone.utc).isoformat(),installed_source=str(R.__file__),
    installed_sha256=hashlib.sha256(Path(R.__file__).read_bytes()).hexdigest(),
    sealed_input=dict(path=str(source),sha256=hashlib.sha256(data).hexdigest()),
    result=dict(path=str(md),sha256=hashlib.sha256(body.encode()).hexdigest(),chars=len(body),bytes=len(body.encode())),
    source_unchanged=hashlib.sha256(source.read_bytes()).hexdigest()==hashlib.sha256(data).hexdigest(),
    pure_render=True,report_publication=False,outbound_messages=False,natural_0605_observed=False)
path=out/'receipt.json';path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(result,ensure_ascii=False))
