"""Append factual deployment stage to the existing designated document and publisher."""
import base64
import copy
import gzip
import hashlib
import json
from pathlib import Path
import sys
from datetime import datetime,timezone

Q=Path(__file__).resolve().parent;C=Q.parents[2]
sys.path.insert(0,str(C));import context
context.SSH.insert(1,'-C')


def encoded(x):return (json.dumps(x,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
def sha(b):return hashlib.sha256(b).hexdigest()


def main():
    fresh=json.loads((Q/'deployment-fresh.json').read_bytes())
    proof=json.loads((Q/'DEPLOYMENT_RETURN.json').read_bytes())
    K='/opt/quant-fabric/04_reports/knowledge_publication_20260916'
    doc='qf-research-recovery-20260915.md';manifest='qf-publication-manifest-20260915.json'
    old=fresh['files'][K+'/'+doc]['text'].encode();oldman=fresh['files'][K+'/'+manifest]['text'].encode()
    first,body=old.decode().split('\n',1)
    prefix='<!-- quant-handoff '
    meta=json.loads(first[len(prefix):-4]);oldrevision=meta['revision'];meta['revision']+=1
    delivery=json.loads(next(row['text'] for row in fresh['natural'] if row['path'].endswith('/delivery.json')))
    assert proof['natural_report_unchanged'] and proof['batch']['target_status']=='NOT_MET'
    note='''
## 当前阶段追加：容量日报消费者与自然晨报分别取证

本条为 Builder 事实追加，不改旧裁决，不代表整包已独立接受。2026-09-20T22:42:09Z，Hub 身份校验和 CAS 后，现有 reporting_dimensions 已接入现有 knowledge delivery checkpoint 的可选 frozen_capacity_reference_v1。仅 source_record 引用换为保留历史的 successor；旧事实时间戳、其他角色、研究代码、registry 和已冻结晨报均未改变。

真实原调用器只读快照已读到：U0=33682391040、U1=29104517120、净减少4577873920字节（13.59%）、20%目标6736478208字节、短差2158604288字节。目标未达到。此为 hash 绑定的批次样本，不是当前整盘空闲率、日报24小时累计、清理因果归因或资产保全/独立验收结论。当前整盘样本与 BATCH_NET 分列。

解析/失败路径/原调用器与隔离部署恢复测试通过；隔离恢复执行恢复后的读取和渲染行为，不仅编译。线上未执行生产回滚，也未启动验收者。初始快照发现紧凑正文未消费批次字段，随后在同合同明确授权内修复现有紧凑渲染方法；JSON、完整与实际紧凑渲染均已通过只读原调用链验证。仍待合并独立 delta 验收，未声称下一自然周期已验证。

2026-09-21 北京时间晨报原件：06:00:02.633820封口，06:00:15.411034生成，原计划06:05投递，实际06:06:08.108208返回SENT及transport success=true；正文SHA256 `49ec6005e842e953baa0399502ac21923eeef5abea021cd5108f671f62336585`。发送回执不证明Owner已读。该报告早于本次改动，未回填容量字段、未覆盖、未补发；自然下一周期尚未发生。

经济事实沿旧原件分级：R10 child01为样本级复制，child02为弱负开发改进，均不是新独立来源/机制/OOS或盈利。本次容量变更新增经济证据为0。Main回证（非本侧独验）：22:47:33Z已部署child03格式失败的严格分类及planning-only治理接续；原始失败、已消耗调用和4份冻结请求保留，未创建Builder任务。22:55自然推进尚未观察，不宣称持续成功或模型已经学会JSON故障，不退款、不重写旧失败。研究修复由Main负责合并独验。

证据入口：`04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01/r48-continuation/economic-truth/daily-capacity-candidate/runtime-proof/receipt.json`；自然报告原入口：`04_reports/operating_daily/qf-daily-20260921-bj0600/current.json`。知识上传、目标读回与Mac镜像在各自凭据中单列，本段自身不代证同步或正式验收。
'''
    new=(prefix+json.dumps(meta,ensure_ascii=False,separators=(',',':'))+' -->\n'+body+note).encode()
    newman=json.loads(oldman);newman['revision']=meta['revision']
    assert len(newman['documents'])==1 and newman['documents'][0]['key']=='research-recovery-20260915'
    newman['documents'][0]['sha256']=sha(new)
    payload={'source.preimage.md':old,'manifest.preimage.json':oldman,doc:new,manifest:encoded(newman)}
    B=Q/'stage-publication';B.mkdir(exist_ok=True)
    for n,raw in payload.items():
        p=B/n
        if p.exists():assert p.read_bytes()==raw
        else:p.write_bytes(raw)
    packed=base64.b64encode(gzip.compress(encoded({n:base64.b64encode(b).decode() for n,b in payload.items()}))).decode()
    code='BASE='+repr(context.REMOTE+'/r48-continuation/economic-truth/daily-capacity-candidate/stage-publication')+'\nPACKED='+repr(packed)+'\n'+r'''
import base64,gzip,importlib.util,json,sys,subprocess,hashlib
from pathlib import Path
from datetime import datetime,timezone
R=Path('/opt/quant-fabric');B=Path(BASE);C=B.parents[3];K=R/'04_reports/knowledge_publication_20260916';D=R/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909'
s=importlib.util.spec_from_file_location('stage_io',C.parent/'program_activation.py');io=importlib.util.module_from_spec(s);s.loader.exec_module(io)
sys.path.insert(0,str(R/'10_scripts'))
from qf_knowledge_publication import contract,publisher
files={n:base64.b64decode(b) for n,b in json.loads(gzip.decompress(base64.b64decode(PACKED))).items()}
for n,b in files.items():assert Path(n).name==n;io.frozen(B/n,b)
doc='qf-research-recovery-20260915.md';man='qf-publication-manifest-20260915.json'
contract.load_projection(B/man)
prior_publication=json.loads((K/'publication-last-verified.json').read_bytes())
assert prior_publication['documents'][0]['file_id']=='1MnbJ9AfYPwyj0e8sJwiGcPcZZ_-vpJi0'
with publisher.writer(K):
 for name,before in [(doc,files['source.preimage.md']),(man,files['manifest.preimage.json'])]:
  assert (K/name).read_bytes() in (before,files[name]),'publication_foreign_CAS'
 revision=json.loads(files['manifest.preimage.json'])['revision']
 io.frozen(K/('qf-research-recovery-20260915.r'+str(revision)+'.md'),files['source.preimage.md'])
 try:
  if (K/doc).read_bytes()!=files[doc]:io.replace_checked(K/doc,files['source.preimage.md'],files[doc])
  if (K/man).read_bytes()!=files[man]:io.replace_checked(K/man,files['manifest.preimage.json'],files[man])
  contract.load_projection(K/man)
 except Exception:
  if (K/man).read_bytes()==files[man]:io.replace_checked(K/man,files[man],files['manifest.preimage.json'])
  if (K/doc).read_bytes()==files[doc]:io.replace_checked(K/doc,files[doc],files['source.preimage.md'])
  raise
out={'at':datetime.now(timezone.utc).isoformat(),'source':{'revision':revision+1,'sha256':io.sha(files[doc]),'path':str(K/doc)},'invocations':[]}
commands=[['-m','qf_knowledge_publication.publisher','--manifest',str(K/man),'--state-dir',str(K),'--apply'],[str(R/'10_scripts/observer_knowledge_projection.py'),'--apply'],['-m','qf_knowledge_publication.publisher','--manifest',str(D/'knowledge/publication.json'),'--state-dir',str(D/'knowledge/native-publication'),'--apply']]
for cmd in commands:
 try:
  p=subprocess.run([sys.executable,'-B']+cmd,cwd=R/'10_scripts',capture_output=True,text=True,timeout=100)
  try:result=json.loads(p.stdout)
  except ValueError:result={'status':'UNPARSEABLE_OUTPUT','stdout_sha256':io.sha(p.stdout.encode()),'stderr_sha256':io.sha(p.stderr.encode())}
  out['invocations'].append({'command':cmd,'exit':p.returncode,'result':result})
 except subprocess.TimeoutExpired:out['invocations'].append({'command':cmd,'status':'TIMEOUT_NOT_SUCCESS'})
out['readbacks']={}
for p in [K/'publication-last-verified.json',D/'knowledge/native-publication/publication-last-verified.json',D/'knowledge/publication.json',D/'knowledge/latest_handoff.md']:
 raw=p.read_bytes();out['readbacks'][str(p)]={'sha256':io.sha(raw),'bytes':len(raw),'text':raw.decode()}
io.frozen(B/'receipt.json',io.encoded(out));print(json.dumps(out))
'''
    result=context.run(code,330)
    context.save('r48-continuation/economic-truth/daily-capacity-candidate/stage-publication/receipt.json',result)
    print(json.dumps({k:v for k,v in result.items() if k!='readbacks'},indent=2))


if __name__=='__main__':main()
