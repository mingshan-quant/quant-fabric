"""Append observed successor facts and use the existing native publisher."""
import base64
import copy
import gzip
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from prepare import HERE,C,io,REMOTE_H,R,D,K,REMOTE_W
import commit_knowledge as h
sys.path.insert(0,str(C));import context
context.SSH.insert(1,'-C')

def main():
    prior=HERE/'prepared';dest=HERE/'r27'
    oldplan=json.loads((prior/'plan.json').read_bytes());plan=copy.deepcopy(oldplan)
    original=(prior/h.DOC).read_text()
    original=original.replace('"revision":26','"revision":27').replace('revision 26','revision 27')
    note='''
## 追加：自然后继已发生，经济等级不扩张

在上述截止后，Main 从实际执行身份核到：r10 child-01 的 lt 与旧 <= 并非全局等价表达，但这次完整样本的 130 笔现金流重复。准确归类为“本样本执行复制”，独立增量为 0，不能据此宣称全域策略相同。

既有 Hermes/observer 自动消费 child01 后，真实形成 child02：21:15:28Z 准入 commit4518、21:15:49Z 领取4520、21:16:14Z 原件4522、21:16:17Z result success4523。142 笔，纯价格 -9.81280000、资金费 +0.17461461、交易费12.89613500、原生 -22.53432033、滑点基线 -35.43045533、压力 -48.32659033 USDT。这是实际不同的参数/退出改进开发结果（EXISTING_MECHANISM_IMPROVEMENT / DEVELOPMENT_EXPOSED），不是新独立来源、机制、盲测或利润证据。原件 SHA256 `7dd71be2d29092b7389213d1f56786d43559f95d0af423481b48b70d3eb4d436`；现金流 SHA256 `d3de025ef0277898c9d07e16f7cab1c7e96d6ae4555457b94c0ae792a0d5f6d1`。

本轮客观增加 2 次执行，其中 child01 为本样本复制，child02 为有界弱负开发结果；独立正经济增量仍 0。结果后自动接续已证明一轮，不宣称长期盈利或持续高价值。后续等价表达准入修复归 Main；旧冻结验收不覆盖将来的改动。独验文字补充由原 reviewer 负责，本知识发布不改写其裁决。
'''
    source=(original+note).encode()
    child=json.loads((C/'r48-continuation/r10-child02-interpretation.json').read_bytes())
    ev=child['evidence']['trial'];assert ev['sha256']=='7dd71be2d29092b7389213d1f56786d43559f95d0af423481b48b70d3eb4d436'
    plan['references']['r10_child02_raw']={'path':str(Path(ev['path']).relative_to(R)),'sha256':ev['sha256']}
    now=json.loads((dest/'plan.json').read_bytes())['at'] if (dest/'plan.json').exists() else datetime.now(timezone.utc).isoformat();coord=json.loads((prior/'coordination.json').read_bytes())
    coord.update(at=now,state='R48 scope ACCEPTED_WITH_NOTES; capacity13.59% not20%. R10child01 sample-level replication; child02 actual automatic successor completed with a distinct weak negative DEVELOPMENT_EXPOSED improvement. Independent economic increment not claimed.',corrected_reconciliation='R9 same-basis costs corrected; c2 stress existed in original. R10 child01 130trades matches old c1 sample cashflow (lt vs <= not globally identical). Child02 142trades: price -9.8128, funding +0.1746146133, native -22.53432033, baseline -35.43045533, stress -48.32659033USDT; raw7dd71be2; admission4518/claim4520/evidence4522/result4523. Actual result-driven observer successor, not Builder dispatch. Two new executions: one sample replication, one parameter/exit improvement, zero independent-source/mechanism/OOS increment. Old9proposals/3econ/9000reserved retained; new parent6children/12proposals/6runs/14400sec remains bounded and no refund.',references=plan['references'])
    source_ref=json.loads((prior/'source-reference.json').read_bytes());source_ref.update(at=now,references=plan['references'],economic_result_delta='two executions; first sample replication, second distinct weak negative development improvement; no independent promotion')
    inputs={h.DOC:source,'source.preimage.md':(prior/h.DOC).read_bytes(),'manifest.preimage.json':(prior/h.MANIFEST).read_bytes(),'checkpoint.preimage.json':(prior/'checkpoint.json').read_bytes(),'coordination.json':io.encoded(coord),'source-reference.json':io.encoded(source_ref)}
    after=json.loads(inputs['checkpoint.preimage.json']);after['entries']=[e for e in after['entries'] if e['role'] not in h.MAPPING]
    plan['destination']=h.DEST+'-r27'
    for role,name in h.MAPPING.items():after['entries'].append({'role':role,'path':plan['destination']+'/'+name,'sha256':io.sha(inputs[name]),'recorded_at':now})
    inputs['checkpoint.json']=io.encoded(after)
    manifest=json.loads(inputs['manifest.preimage.json']);manifest['revision']=27;manifest['documents'][0]['sha256']=io.sha(source);inputs[h.MANIFEST]=io.encoded(manifest)
    plan['files']={n:io.sha(raw) for n,raw in inputs.items()};plan['at']=now
    for name,body in inputs.items():io.frozen(dest/name,body)
    io.frozen(dest/'plan.json',io.encoded(plan));io.frozen(dest/'commit_knowledge.py',(HERE/'commit_knowledge.py').read_bytes())
    test=subprocess.run([sys.executable,'-B','-m','unittest','discover','-s',str(HERE),'-p','test_commit.py','-v'],capture_output=True,text=True)
    if not (dest/'test-results.json').exists():io.frozen(dest/'test-results.json',io.encoded({'returncode':test.returncode,'stderr':test.stderr}))
    assert test.returncode==0
    packed=base64.b64encode(gzip.compress(io.encoded({p.name:base64.b64encode(p.read_bytes()).decode() for p in dest.iterdir()}))).decode()
    code='BASE='+repr(str(REMOTE_H/'publication/r27'))+'\nPACKED='+repr(packed)+'\n'+r'''
import base64,gzip,importlib.util,json,subprocess,sys,datetime
from pathlib import Path
R=Path('/opt/quant-fabric');B=Path(BASE);C=B.parents[3]
s=importlib.util.spec_from_file_location('io',C.parent/'program_activation.py');io=importlib.util.module_from_spec(s);s.loader.exec_module(io)
for name,body in json.loads(gzip.decompress(base64.b64decode(PACKED))).items():
 assert Path(name).name==name;io.frozen(B/name,base64.b64decode(body))
sys.path.insert(0,str(R/'10_scripts'))
from qf_knowledge_publication import contract,publisher
import mission_live_facts as facts
s=importlib.util.spec_from_file_location('commit27',B/'commit_knowledge.py');h=importlib.util.module_from_spec(s);s.loader.exec_module(h)
receipt=h.apply(R,B,io,facts,contract,publisher)
print(json.dumps({'commit':receipt}))
'''
    result=context.run(code,80);io.frozen(dest/'source-commit-readback.json',io.encoded(result));print(json.dumps(result,indent=2))

if __name__=='__main__':main()
