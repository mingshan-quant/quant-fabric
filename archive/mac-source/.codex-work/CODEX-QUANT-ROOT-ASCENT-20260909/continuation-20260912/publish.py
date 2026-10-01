"""Publish fresh continuation facts to the existing index, without task admission."""
import datetime,hashlib,io,json,subprocess,tarfile
from pathlib import Path
from collect import B,SSH
K=B.parent/'knowledge-closure-20260912'
K.mkdir(exist_ok=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
fresh=json.loads((B/'fresh.json').read_text())
repro=json.loads((B/'contract-reproduction.json').read_text())
discovery=json.loads((B/'discovery-003.json').read_text())
tid=repro['task_id'];out=discovery['tasks'][tid]
now=datetime.datetime.now(datetime.timezone.utc).isoformat()
receipt={'mission':B.parent.name,'at':now,'status':'FULL_MISSION_UNREAD_BOUNDED_P0_AND_REPRODUCTION_COMPLETE',
 'source_url':'https://drive.google.com/file/d/1Pid4mZbfsztFL7KqSb-V2-OCqjEnEgu5/view',
 'direct_owner_request_received':True,'source_content_received':False,'source_content_sha256':None,
 'source_gap':'Drive fetch unavailable to model; browser sign-in required; Hub same-Mission bounded scan found no source receipt',
 'owner_action':'Attach the complete Mission file to this conversation; no route selection or extra engineering approval requested',
 'task_id':tid,'task_status':'failed','task_terminal_commit':3081,'failure_reason':'blind_hypothesis_contract_invalid',
 'result_id':out['results.jsonl'][0]['record']['result_id'],
 'evidence_sha256':'a528aef5a80744916e16f262e880025610f9ec89ab079119c0fa30f7ee712c18',
 'reproduction_sha256':sha(B/'contract-reproduction.json'),
 'finding':repro['direct_root_cause'],'adjacent_findings':repro['adjacent_findings'],
 'worker':fresh['worker'],'root_pointer_sha256':fresh['root']['sha256'],
 'formal_acceptance':False,'economic_evidence_delta':0,'new_research_dispatches':0,
 'new_hermes_sessions':0,'production_code_changes':False,'version_changes':False,'purged_bytes':0,
 'hermes_acceptance':'Original R2 and R3 remain NEW_UNREVIEWED, no new native approval/session',
 'next_receiver':'Same Mission Codex upon complete source receipt; existing Hub and Worker consumers keep authorized work',
 'knowledge_only_not_canonical':True}
coord={'mission':B.parent.name,'at':now,'status':receipt['status'],
 'next_receiver':receipt['next_receiver'],'next_condition':'Complete Mission received and bound; do not dispatch -003 again',
 'dedup_task_id':tid,'dedup_state':'TERMINAL_PRESERVED','formal_acceptance':False,'budget_replenished':False}
for name,data in [('receipt.json',receipt),('coordination.json',coord)]:
 with (K/name).open('x') as f:json.dump(data,f,ensure_ascii=False,indent=2)
note=f'''# 原 Mission 本轮接续核对

任务：{B.parent.name}
事实截止：{fresh['at']}，后续原始记录优先。

## 已实际完成
- 本轮完整 Drive Mission 无法读取。直接消息已接收，未伪造正文接收或内容 hash；Hub 原任务目录的有界文本扫描无该链接副本。
- Discovery -003 对应 `{tid}`，已在 commit 3081 失败终结，未重派。Worker 已 claim、上传原始 Evidence、回传结果；不是通信未达。
- 原始输入在模型调用前被拒绝：缺少 `input_artifact.visible_summary`。用 hash 对齐的 Worker 源码前置校验段离线复现，错误完全一致。空 summary 和空算子摘要均继续拒绝。
- 相邻问题：allowed_operators 为字符串，但模型消费者按对象的 operator_id 提取；三个允许机制全部同时出现在已观察机制黑名单。不能靠填空字段或换名重派获得有效新研究。
- 工蜂版本1.1.23.111，最近实际 Freqtrade inventory 任务完成至结果/evidence 入库；观察时空闲。Hub API 和 Hermes gateway 运行，不能据此宣称持续经济产证。
- Hermes 实际0.21.1，官方稳定0.21.2为待兼容验证候选；Freqtrade实际及稳定版2026.8。没有升级、Flash 切换、模型 canary 或预算补充。
- Hub 可用磁盘 {fresh['capacity']['available_bytes']} 字节，未进入应急容量状态；本轮未删除历史或回滚工件。

## 未闭合
完整 Mission 正文及本轮精确研究/Flash/审批边界尚未取得。需要 Owner 将该完整文件附到当前会话，不需要逐项重新授权 HOW。
原 R2/R3 正式验收仍 NEW_UNREVIEWED，旧停止会话不恢复。本轮经济 Evidence 净增0；失败不是经济 Reject。
Google 本轮未上传、未读回，不声称无人发布。Hub/Obsidian 原有消费者分别执行并形成发布回执，不合并为“已归档”。

## 可复验入口
本目录 receipt.json / coordination.json；相邻 `../continuation-20260912/` 含 fresh.json、discovery-003.json、contract-reproduction.json、reproduce_contract.py、version-audit.json。
原始 Discovery Evidence SHA256：a528aef5a80744916e16f262e880025610f9ec89ab079119c0fa30f7ee712c18
复现结果 SHA256：{sha(B/'contract-reproduction.json')}
本交付只追加 Builder 核对事实，不改变 canonical、Root、经济标准或历史冻结包。
'''
with (K/'STATUS.md').open('x') as f:f.write(note)
names=[(B/n,B.name+'/'+n) for n in ['collect.py','fresh.json','read_discovery.py','discovery-003.json','reproduce_contract.py','contract-reproduction.json','version-audit.json','publish.py']]
names += [(K/n,K.name+'/'+n) for n in ['receipt.json','coordination.json','STATUS.md']]
manifest={'mission':B.parent.name,'role':'continuation_diagnostic_not_independent_acceptance','files':[{'path':rel,'sha256':sha(p),'bytes':p.stat().st_size} for p,rel in names]}
with (K/'manifest.json').open('x') as f:json.dump(manifest,f,indent=2)
names.append((K/'manifest.json',K.name+'/manifest.json'))
buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w') as archive:
 for p,rel in names:archive.add(p,arcname=rel,recursive=False)
D='/opt/quant-fabric/04_reports/'+B.parent.name
subprocess.run(SSH+['test "$(hostname)" = cloud-hub-01 && test ! -e '+D+'/'+K.name+'/receipt.json && tar -xf - --no-same-owner -C '+D],input=buf.getvalue(),check=True,timeout=30)
remote=r'''
import datetime,fcntl,hashlib,importlib.util,json
from pathlib import Path
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909');K=D/'knowledge-closure-20260912'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
m=json.loads((K/'manifest.json').read_text())
assert all(sha(D/x['path'])==x['sha256'] for x in m['files'])
spec=importlib.util.spec_from_file_location('existing',D/'offline-collaboration-20260911/existing_index_writer.py');w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
with w.LOCK.open('a+') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX);old=w.INDEX.read_bytes();data=json.loads(old)
 with (K/'index-preimage.json').open('xb') as f:f.write(old)
 for e in data['entries']:
  if e['role'] in ('source_record','coordination'):
   n={'source_record':'receipt.json','coordination':'coordination.json'}[e['role']]
   e.update(path=str((K/n).relative_to(D)),sha256=sha(K/n),recorded_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
  w.validate_entry(e)
 w.atomic_json(w.INDEX,data)
 result={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'manifest_sha256':sha(K/'manifest.json'),
   'before_index_sha256':hashlib.sha256(old).hexdigest(),'after_index_sha256':sha(w.INDEX),'source_bytes_verified':True,
   'canonical_write':False,'economic_dispatches':0,'hermes_launches':0}
 with (K/'hub-receipt.json').open('x') as f:json.dump(result,f,indent=2)
 print(json.dumps(result))
'''
p=subprocess.run(SSH+['/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -B -'],input=remote,text=True,capture_output=True,check=True,timeout=30)
with (K/'hub-receipt.json').open('x') as f:f.write(p.stdout)
print(p.stdout)
