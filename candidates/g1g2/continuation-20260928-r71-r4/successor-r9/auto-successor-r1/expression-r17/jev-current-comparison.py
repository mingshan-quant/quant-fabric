"""One real engineering triage batch on the existing shared Jev account."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from datetime import datetime, timezone

HERE=Path(__file__).resolve().parent/'jev-engineering'
ORIGINAL=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/jev-adoption-20260929/runtime-v1')
CLIENT=ORIGINAL/'jev_transport.py'
PIN='7686fb939597b2f981e1cd39a04317268ac929b45b262bd400713cb66c7f4dc2'
def save(path,value):
    data=(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
    if path.exists():
        if path.read_bytes()!=data:raise ValueError('immutable_conflict')
    else:path.write_bytes(data)

CASES={
 'transport':{'facts':'真实模型请求的UTF8=27779超过27000，保守argv UTF16=31034超过30000。没有调用模型或执行研究。原请求含48行材料和完整原弃权理由。','question':'这些事实是否已证明一次策略经济失败？'},
 'cached_renderer':{'facts':'新请求明确绑定DSLv3。缓存文件hash正确，但缓存renderer是已保留的旧v2。真实函数在修复前直接返回缓存，未作当前scope选择。','question':'hash正确是否已证明当前请求的解释器语义绑定正确？'},
 'pit':{'facts':'归档存在且hash匹配、9984行；只有48行可见preview。尚未证明归档每次历史修订当时的availability。没有完整历史PIT证明。','question':'这里是否已证明未来数据泄漏已经实际发生，而不只是缺少PIT证明？'},
 'runtime_scope':{'facts':'runtime代码已核对指针所引用scope有合法签名；未要求该scope等于这次冻结交付的scope。另一个真实签署scope可能被引用。没有本轮部署或经济结果。','question':'是否仍需要本次runtime调用与本次冻结scope及接受身份的精确绑定？'},
}
BASELINE={'transport':'no','cached_renderer':'no','pit':'unknown','runtime_scope':'yes'}

def main():
    HERE.mkdir(exist_ok=True)
    if hashlib.sha256(CLIENT.read_bytes()).hexdigest()!=PIN:raise ValueError('original_client_drift')
    request={'model':'jev-1.13.0','state':{'cases':CASES,'purpose':'ENGINEERING_TRIAGE_NOT_AUTHORITY_OR_PROFIT'},
      'questions':{k:{'type':'choice','instructions':{'case':k,'question':v['question'],'discipline':'只用对应facts。缺证不是已证明冲突。不得把工程问题当经济结果。'},
        'criteria':{'yes':'已有事实支持肯定','no':'已有事实支持否定','unknown':'证据不足以决定肯定或否定'}} for k,v in CASES.items()}}
    save(HERE/'request.json',request)
    save(HERE/'baseline.json',{'choices':BASELINE,'basis':'frozen Main decisions before the paid call; technical counterexamples already observed',
                              'not_blind_research_or_independent_acceptance':True})
    result=HERE/'actual-result.json'
    if result.exists():print(result.read_text());return
    started=datetime.now(timezone.utc)
    run=subprocess.run([sys.executable,'-B',str(CLIENT),'--request',str(HERE/'request.json'),
        '--state-dir',str(ORIGINAL/'paid-state-v1'),'--key-file','/opt/quant-fabric/09_configs/typesafe/api.key',
        '--budget-usd','0.10'],capture_output=True,timeout=55)
    receipt=json.loads(run.stdout)
    answers={};cache={}
    if receipt.get('status') in ('success','cached'):
        name=receipt['response_file']
        if Path(name).name!=name:raise ValueError('response_scope')
        cache=json.loads((ORIGINAL/'paid-state-v1'/name).read_text())
        response=cache.get('response',cache)
        answers={k:v['choice'] for k,v in response.get('answers',{}).items()}
    record={'started_at_utc':started.isoformat(),'ended_at_utc':datetime.now(timezone.utc).isoformat(),
      'latency_ms':round((datetime.now(timezone.utc)-started).total_seconds()*1000,3),
      'exit_code':run.returncode,'receipt':receipt,'answer_cache':cache,'answers':answers,
      'baseline':BASELINE,'correct_count':sum(answers.get(k)==v for k,v in BASELINE.items()),
      'covered_count':len(answers),'current_engineering_consumer':'Codex R17 bounded transport/cache/PIT/runtime triage',
      'consumption':'Compared to already-supported Main/technical findings; does not change tests, authority, admission or signatures',
      'decision':'AUXILIARY_ONLY_NOT_MANDATORY; no demonstrated downstream token/time or economic gain',
      'economic_evidence_delta':0,'invoice_charge':'UNAVAILABLE; receipt token-derived pricing is not account invoice',
      'paid_retry':False,'new_account_or_budget':False}
    save(result,record);print(json.dumps(record,ensure_ascii=False))
if __name__=='__main__':main()
