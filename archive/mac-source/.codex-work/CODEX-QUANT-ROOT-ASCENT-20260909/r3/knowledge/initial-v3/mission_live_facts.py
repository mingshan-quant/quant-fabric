"""Bounded, allowlisted facts for the existing Mission handoff, not a ledger."""
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path
import re

MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
DELIVERY = 'a63ecf96c2c0a857b829961718e6a9a264c15b3e12badbd07499c1ffd9e670dd'
MANIFEST = '96acbd6d5b2a91d8f33693d0c7ce0f9270ff0d39aa45ba4c68c5ea46955ee469'
RESULTS = [('short_baseline','research/v7-result.json','1d5ea8291c3248107a34900bc40219abf8b9b89435f468a6e8e03f7106a83b0c'),('long_control','research/v9-result.json','b4095b7cf605748d9155fddbbbde9e51752d81e660201d2388dcf1ac94bba7a5')]
SAFE = re.compile(r'[A-Za-z0-9_.:/-]{1,180}')

def safe(value):
    return value if isinstance(value,str) and SAFE.fullmatch(value) else None

def number(value):
    return value if type(value) in (int,float) and math.isfinite(value) else None

def timevalue(value):
    try:
        d=datetime.fromisoformat(value.replace('Z','+00:00'))
        if d.tzinfo is None:return None
        return d.astimezone(timezone.utc)
    except (ValueError,TypeError,AttributeError):
        return None

def collect(root, now, reader):
    root=Path(root)
    gaps=[]
    def read(relative, expected=None, limit=4*1024*1024):
        p=root/relative
        try:
            raw=reader(p,limit)
            if expected and hashlib.sha256(raw).hexdigest()!=expected:raise ValueError('HASH_MISMATCH')
            obj=json.loads(raw)
            if not isinstance(obj,dict):raise ValueError('OBJECT_REQUIRED')
            return obj
        except (OSError,ValueError,TypeError):
            gaps.append(relative)
            return {}
    n=read('14_ledgers/latest_node_state.json').get('workers',{}).get('local-01',{})
    stamp=timevalue(n.get('timestamp')); age=(now-stamp).total_seconds() if stamp else None
    worker={'version':safe(n.get('worker_version')),'generation':safe(n.get('worker_generation') or n.get('runtime_instance_id')),'source_sha256':safe(n.get('runtime_source_hash')),'package_sha256':safe(n.get('package_hash')),'claim':safe(n.get('current_claim_id')),'task':safe(n.get('current_task')),'observation_status':'FRESH_AT_PUBLICATION' if age is not None and 0<=age<=180 else 'STALE_OR_UNKNOWN','basis':'HUB_NODE_STATE_NOT_PROOF_OF_TASK_SUCCESS'}
    state=read('14_ledgers/canonical_delivery_registry_state.json')
    rows=[x for x in state.get('deliveries',[]) if isinstance(x,dict) and x.get('delivery_identity')==DELIVERY]
    matched=rows[0] if len(rows)==1 and rows[0].get('manifest_sha256')==MANIFEST else {}
    acceptance={'delivery_identity':DELIVERY,'manifest_sha256':MANIFEST,'status':safe(matched.get('status')) or 'UNKNOWN','canonical_accepted':matched.get('canonical_accepted') is True,'evidence_sha256':safe(matched.get('acceptance_evidence_sha256')),'notification_ack':DELIVERY in state.get('notified_delivery_identities',[]),'basis':'EXACT_REVISION_REGISTRY_PROJECTION_NOT_BUILDER_ACCEPTANCE'}
    if acceptance['canonical_accepted'] and (not acceptance['evidence_sha256'] or not matched.get('acceptance_evidence_path')):
        acceptance['canonical_accepted']=False;acceptance['status']='ACCEPTANCE_RECEIPT_GAP'
    outcomes=[]
    for label,path,sha in RESULTS:
        relative='04_reports/'+MISSION+'/'+path
        obj=read(relative,sha,1024*1024);stats=obj.get('structured_backtest_result') or {}
        outcomes.append({'role':label,'task_id':safe(obj.get('task_id')),'raw_sha256':sha,'status':'RESULT_PRESENT' if obj.get('status_ok') is True else 'UNKNOWN','trades':number(stats.get('total_trades')),'native_net_before_separate_slippage':number(stats.get('profit_total_abs')),'economic_grade':'EXPOSED_DEVELOPMENT_NOT_INDEPENDENT','source':relative})
    pstate=read('14_ledgers/research_program_state.json')
    programs=[]
    for p in pstate.get('programs',[])[:8]:
        if not isinstance(p,dict):continue
        evidence=[]
        for e in (p.get('evidence') or {}).values():
            if not isinstance(e,dict):continue
            interpretation=e.get('development_interpretation') or {}
            costs=interpretation.get('actual_notional_costs') or {}
            totals=costs.get('totals') or {}
            def decimal_value(k):
                v=totals.get(k)
                return v if isinstance(v,str) and re.fullmatch(r'-?\d+(?:\.\d+)?',v) and len(v)<=70 else None
            evidence.append({'source_sha256':safe(e.get('sha256')),'source_commit':number(e.get('kernel_commit_seq')),'classification':safe(interpretation.get('classification')),'net_after_slippage':decimal_value('net_after_slippage'),'stress_net':decimal_value('stress_net'),'formal_acceptance':False,'basis':'NATIVE_DEVELOPMENT_INTERPRETATION_NOT_INDEPENDENT_REVIEW'})
        programs.append({'program_id':safe(p.get('program_id')),'status':safe(p.get('status')) or 'UNKNOWN','evidence':evidence,'consumer':'GOVERNANCE_RECEIPT_NOT_PROVEN'})
    root_obj=read('00_root_seed/current_root_package.json')
    root_summary={k:safe(root_obj.get(k)) for k in ('version','revision','sha256','status')}
    offline_token=root/'09_configs/hermes/google_token.json'
    publication_auth='NOT_PROVEN_BY_THIS_PROJECTION' if offline_token.is_file() else 'GOOGLE_OFFLINE_GRANT_ABSENT'
    value={'schema':'mission-live-facts/v1','read_hour':now.replace(minute=0,second=0,microsecond=0).isoformat(),'worker':worker,'acceptance':acceptance,'development_results':outcomes,'programs':programs,'root':root_summary,'publication_auth':publication_auth,'source_gaps':gaps,'r3_receipt':'knowledge/r3-received/receipt.json','mac_r2_automation':'DELETED_NOT_RECREATED','next_research':'GOVERNANCE_RECEIPT_NOT_PROVEN_NO_AUTOMATIC_REFILL','fact_class':'DERIVED_NOT_CANONICAL'}
    validate(value)
    return value

def validate(value):
    if not isinstance(value,dict) or value.get('schema')!='mission-live-facts/v1' or value.get('fact_class')!='DERIVED_NOT_CANONICAL':raise ValueError('LIVE_FACT_BOUNDARY')
    expected={'schema','read_hour','worker','acceptance','development_results','programs','root','publication_auth','source_gaps','r3_receipt','mac_r2_automation','next_research','fact_class'}
    if set(value)!=expected:raise ValueError('LIVE_FACT_FIELDS')
    if value['acceptance'].get('delivery_identity')!=DELIVERY or value['acceptance'].get('manifest_sha256')!=MANIFEST:raise ValueError('ACCEPTANCE_IDENTITY')
    if any(x.get('economic_grade')!='EXPOSED_DEVELOPMENT_NOT_INDEPENDENT' for x in value['development_results']):raise ValueError('ECONOMIC_PROMOTION_FORBIDDEN')
    if value['mac_r2_automation']!='DELETED_NOT_RECREATED':raise ValueError('AUTOMATION_NOT_AUTHORIZED')
    def fields(obj, names):
        if not isinstance(obj,dict) or set(obj)!=set(names.split()):raise ValueError('LIVE_FACT_CHILD_FIELDS')
    def text_or_none(v):
        if v is not None and safe(v) is None:raise ValueError('LIVE_FACT_TEXT')
    fields(value['worker'],'version generation source_sha256 package_sha256 claim task observation_status basis')
    for v in value['worker'].values():text_or_none(v)
    if value['worker']['observation_status'] not in {'FRESH_AT_PUBLICATION','STALE_OR_UNKNOWN'} or value['worker']['basis']!='HUB_NODE_STATE_NOT_PROOF_OF_TASK_SUCCESS':raise ValueError('WORKER_FACT_SCOPE')
    a=value['acceptance'];fields(a,'delivery_identity manifest_sha256 status canonical_accepted evidence_sha256 notification_ack basis')
    if type(a['canonical_accepted']) is not bool or type(a['notification_ack']) is not bool or a['basis']!='EXACT_REVISION_REGISTRY_PROJECTION_NOT_BUILDER_ACCEPTANCE':raise ValueError('ACCEPTANCE_SCOPE')
    for k in ('status','evidence_sha256'):text_or_none(a[k])
    if a['canonical_accepted'] and not re.fullmatch('[0-9a-f]{64}',a['evidence_sha256'] or ''):raise ValueError('ACCEPTANCE_RECEIPT')
    if not isinstance(value['development_results'],list) or len(value['development_results'])!=len(RESULTS):raise ValueError('RESULT_COUNT')
    for r,(role,path,sha) in zip(value['development_results'],RESULTS):
        fields(r,'role task_id raw_sha256 status trades native_net_before_separate_slippage economic_grade source')
        if (r['role'],r['raw_sha256'],r['source'])!=(role,sha,'04_reports/'+MISSION+'/'+path):raise ValueError('RESULT_IDENTITY')
        text_or_none(r['task_id'])
        if r['status'] not in {'RESULT_PRESENT','UNKNOWN'}:raise ValueError('RESULT_STATUS')
        for k in ('trades','native_net_before_separate_slippage'):
            if r[k] is not None and number(r[k]) is None:raise ValueError('RESULT_NUMBER')
    if not isinstance(value['programs'],list) or len(value['programs'])>8:raise ValueError('PROGRAM_LIMIT')
    for p in value['programs']:
        fields(p,'program_id status evidence consumer')
        text_or_none(p['program_id']);text_or_none(p['status'])
        if p['consumer']!='GOVERNANCE_RECEIPT_NOT_PROVEN' or not isinstance(p['evidence'],list) or len(p['evidence'])>100:raise ValueError('PROGRAM_SCOPE')
        for e in p['evidence']:
            fields(e,'source_sha256 source_commit classification net_after_slippage stress_net formal_acceptance basis')
            text_or_none(e['source_sha256']);text_or_none(e['classification'])
            if e['source_commit'] is not None and (type(e['source_commit']) is not int or e['source_commit']<0):raise ValueError('COMMIT_NUMBER')
            for k in ('net_after_slippage','stress_net'):
                if e[k] is not None and (not isinstance(e[k],str) or not re.fullmatch(r'-?\d+(?:\.\d+)?',e[k]) or len(e[k])>70):raise ValueError('COST_NUMBER')
            if e['formal_acceptance'] is not False or e['basis']!='NATIVE_DEVELOPMENT_INTERPRETATION_NOT_INDEPENDENT_REVIEW':raise ValueError('PROGRAM_ECONOMIC_SCOPE')
    fields(value['root'],'version revision sha256 status')
    for v in value['root'].values():text_or_none(v)
    if timevalue(value['read_hour']) is None:raise ValueError('FACT_TIME')
    if value['publication_auth'] not in {'NOT_PROVEN_BY_THIS_PROJECTION','GOOGLE_OFFLINE_GRANT_ABSENT'}:raise ValueError('AUTH_FACT_SCOPE')
    if value['r3_receipt']!='knowledge/r3-received/receipt.json' or value['next_research']!='GOVERNANCE_RECEIPT_NOT_PROVEN_NO_AUTOMATIC_REFILL':raise ValueError('CONSUMER_BOUNDARY')
    if not isinstance(value['source_gaps'],list) or any(safe(x) is None for x in value['source_gaps']):raise ValueError('SOURCE_GAP_SHAPE')
    if len(json.dumps(value,allow_nan=False))>24000:raise ValueError('LIVE_FACT_SIZE')
    return value

def render(value):
    validate(value);w=value['worker'];a=value['acceptance']
    lines=['## 当前运行与验收','',f"- 工蜂运行版本：{w['version'] or 'UNKNOWN'}；观测：{w['observation_status']}。",f"- 当前任务：{w['task'] or '未观察到在途任务'}；claim：{w['claim'] or '无'}。",f"- 原R2正式验收：{a['status']}；canonical接受：{a['canonical_accepted']}；通知ACK：{a['notification_ack']}。",'- 心跳、发布版本、任务完成、通知ACK、正式Acceptance分别取证。','', '## 已有开发结果（不是本日实盘收益）','']
    lines.append('这里是已暴露开发样本及其接收记录，不是独立验收，也不是本日新增独立机制计数。')
    show=lambda v:'UNKNOWN' if v is None else str(v)
    for r in value['development_results']:
        lines.append(f"- {r['role']}：{r['status']}，交易数{show(r['trades'])}，原生净额{show(r['native_net_before_separate_slippage'])} USDT，未含另列滑点。原件SHA256 `{r['raw_sha256']}`。")
    for p in value['programs']:
        lines.append(f"- 研究计划 `{p['program_id']}`：{p['status']}。")
        lines.append('- 下一研究治理尚缺可验证接收凭据；消费者名称不代证已启动，现有额度不得自动补充。')
        for e in p['evidence']:
            lines.append(f"  原消费者成本后净额{e['net_after_slippage']}，压力后{e['stress_net']} USDT；{e['classification']}，不是独立验收。")
    lines+=['','## 下一消费者与边界','','- 计划额度结清不等于市场无机会。下一计划由原Hermes治理入口检查预算后裁定；不自动续杯。','- R3接收回执：`knowledge/r3-received/receipt.json`。Root、研究计划、Worker和交付的版本各自独立。',f"- Hub长期Drive授权：{value['publication_auth']}。当前会话上传不代证无人发布。",'- 已删除Mac r2三十分钟循环；没有重建。Mac离线不改变Hub原生运行。',f"- 缺源：{', '.join(value['source_gaps']) or '本投影固定读取面未发现缺源'}。",'- 原始材料、完整验收和当前预算以Hub原记录为准；本摘要不创造权限或经济晋级。','']
    return '\n'.join(lines)
