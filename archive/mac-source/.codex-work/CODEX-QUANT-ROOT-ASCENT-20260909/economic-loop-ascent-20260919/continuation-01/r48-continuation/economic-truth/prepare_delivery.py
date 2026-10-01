"""Generate source-only correction and CAS proposal. No shared index mutations."""
import copy
from datetime import datetime, timezone
import hashlib
import json
import sys
from pathlib import Path

H=Path(__file__).resolve().parent
C=H.parents[1]
sys.path.insert(0,str(C))
from context import save

REL='r48-continuation/economic-truth/'
MISSION='CODEX-QUANT-ROOT-ASCENT-20260909'
ROOT=Path('/opt/quant-fabric')
D=ROOT/'04_reports'/MISSION
REMOTE=D/'economic-loop-ascent-20260919/continuation-01'/REL


def enc(x):return (json.dumps(x,ensure_ascii=False,indent=2)+'\n').encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def get(n):return json.loads((H/n).read_bytes())
def emit(n,x):return save(REL+n,x)
def frozen_text(n,t):
    p=H/n;b=t.encode()
    if p.exists():
        if p.read_bytes()!=b:raise ValueError('existing artifact differs:'+n)
    else:p.write_bytes(b)
    return p


def main():
    raw=get('raw-recomputation.json');arith=get('independent-arithmetic.json')
    consumers=get('publication-consumers.json');sources=get('sources-fresh.json')
    r48=get('r48-fresh.json');events=get('canonical-and-state.json')
    stamp=datetime.now(timezone.utc).isoformat()
    source_path=ROOT/'04_reports/knowledge_publication_20260916/qf-research-recovery-20260915.md'
    source=consumers['files'][str(source_path)]
    r47=raw['sources'][str(ROOT/'04_reports/R47.json')]
    result_bindings=[]
    for e in events['canonical']:
        r=e['record']
        if e['ledger'].endswith('/results.jsonl') and r.get('task_id','').endswith('run-01-trial-001'):
            result_bindings.append({'task_id':r['task_id'],'result_id':r['result_id'],
                'commit_seq':e['commit'],'commit_sha256':r['_v8_commit_sha256'],
                'timestamp':r['timestamp'],'status':r['status'],
                'evidence_upload':r['details']['evidence_upload'],
                'original_status_unchanged':True})
    corrections=[
        {'id':'COST_BASIS','source_lines':[7],
         'claim':'same-basis comparison mixes c1 baseline-slip-net with c2 native-net',
         'correction':'Compare native/native, baseline/baseline, stress/stress in USDT. All three use the same rates; no portfolio aggregation or promotion.'},
        {'id':'STRESS_PRESENT','source_lines':[7],
         'claim':'c2 pressure field missing',
         'correction':'c2 original 07:46:41Z Worker evidence has trade_cashflow_evidence.totals.stress_net=-60.69047212. This run recomputes it from original native trades; not a new outcome or invented missing field.'},
        {'id':'RANKING','source_lines':[7,8,22],
         'claim':'c3 native best and stress worst; native improvement coexists with stress deterioration',
         'correction':'Descriptively c1 > c3 > c2 on native, baseline-slip and registered stress net. c3 is worse than c1 and better than c2 in all three, not improved-native/worsened-stress. Ranking an exposed sample does not prove a winner or general edge.'},
        {'id':'GROSS_SCOPE','source_lines':[5,8,14],
         'claim':'gross including funding may be treated as pure-price gross or pre-tax criterion',
         'correction':'c3 pure price=-9.4555; signed funding=+0.17461461330474513921. Exact price+funding=-9.28088538669525486079, rounded native+fees=-9.28088533. Neither is pure price gross; no tax model was tested.'},
        {'id':'FAMILY_SCOPE','source_lines':[8],
         'claim':'within-family parameter changes cannot solve the issue',
         'correction':'Only three exposed, close-only 90-bar z-score development variants were observed. Their negative results do not prove all parameterizations, information sources or mechanism families impossible.'},
        {'id':'NEGATIVE_NOT_FABRICATION','source_lines':[14],
         'claim':'gross below threshold is fabricated evidence and must be rejected',
         'correction':'Truthful negative economic results remain valid negative evidence. Authenticity and financial quality are separate. A falsifier may reject a hypothesis under its frozen rule, never erase a valid loss or add a retrospective acceptance gate.'},
    ]
    matrix={k:{z:v for z,v in row.items() if z not in {'per_trade_checks'}}for k,row in arith['rows'].items()}
    correction={'schema':'r48-economic-truth-correction/v1','at':stamp,'mission':MISSION,
      'state':'DRAFT_APPEND_ONLY_CORRECTION_AWAITING_MAIN_INTEGRATION',
      'builder_evidence':True,'independent_acceptance':False,'production_mutated':False,
      'corrected_sources':[{'path':str(source_path),'sha256':source['sha256']},
                           {'path':str(ROOT/'04_reports/R47.json'),'sha256':r47['sha256']}],
      'r48_reference':{k:r48[k]for k in ['path','sha256']},'corrections':corrections,
      'comparison_matrix':matrix,'canonical_results':result_bindings,
      'economic_result_delta_this_sidecar':0,'independent_positive_delta':0,
      'original_evidence_preserved':True,'no_budget_or_status_rewrite':True,
      'proof_scope':'Builder arithmetic and source review; not independent acceptance, historical funding completeness, live fills or OOS validity.'}
    emit('append-only-correction.json',correction)
    lines=source['text'].splitlines()
    replacements={
      7:'- **更正后的同口径三子对照（USDT）**：c1 130笔｜原生 −14.48573394｜滑点基线 −26.31287784｜预注册压力 −38.14002174；c2 132笔｜原生 −36.72575292｜滑点基线 −48.70811252｜预注册压力 −60.69047212；c3 142笔｜原生 −22.17684168｜滑点基线 −35.07279803｜预注册压力 −47.96875438。c2压力已存在于原始Worker回证，并非补造；三口径的描述性排序均为c1、c3、c2，不能据暴露样本排名选赢家或晋级。',
      8:'- **判读范围纠正**：三者纯价格毛收益均负，不能把损失仅归因于费用；c3纯价格 −9.4555、资金费现金流 +0.17461461330474513921；“毛（含资金费）”与纯价格毛收益不同。三次近邻开发变体不足以证明整个家族或全部参数无解，也没有证明“原生改善与压力恶化同现”。',
      14:'- **后继学习与真实性边界**：让新提案明确采用已经观察到的价格、资金费、费用与滑点分解，区别所改变的研究问题、信息或执行条件；不锁定某一策略。真实负收益是合法负证据，不以毛收益阈值判伪。真实性按原始输入/执行/现金流核对；研究取舍由冻结判据和授权治理决定，不追改旧试验。',
      22:'- **经验更正**：先核对原始字段再声称缺值；始终同单位、同成本口径比较。c2原件含压力值；三次结果仅限DEVELOPMENT_EXPOSED，不能推出全族永久无解、独立盈利或实盘收益。'}
    for line,text_value in replacements.items():lines[line-1]=text_value
    lines += ['', '## 追加纠正的原件与范围',
              '本候选保留旧版原文，发布必须归档旧字节并CAS更新原发布源；尚未执行发布。',
              '纠正依据：'+str(REMOTE/'append-only-correction.json'),
              '本轮仅重算既有结果，无新增经济执行、预算、独立经济证据或实盘操作。']
    frozen_text('proposed-hermes-source.md','\n'.join(lines)+'\n')
    learning={
      'schema':'r48-successor-learning-source/v1','at':stamp,'sample_class':'DEVELOPMENT_EXPOSED',
      'role':'RESEARCH_FEEDBACK_NOT_ALLOCATION_OR_PROMOTION',
      'economic_rows':matrix,
      'verified_adoption':{
        'child02':'Frozen request carries c1 net_after_slippage=-26.31287784/stress=-38.14002174; proposal cites both.',
        'child03':'Frozen request carries c2 net_after_slippage=-48.70811252/stress=-60.69047212; proposal cites both.',
        'consumer':'research_development_supply.compact_context -> research_development_governance.bind_context -> research_material_projection.build_governed_material_request',
        'caveat':'inherited_feedback carries earlier proposal decisions, not a cumulative recomputed economic comparison. Immediate predecessor economic feedback is real, not missing.'},
      'identity_observations':{
        'source':'All three ASTs consume only completed candle close, lag1 and rolling_z90; not a newly acquired mark/basis source.',
        'variation':'c1 exit at zero; c2 abs(z)<=0.25; c3 exit near -0.5/+0.5 and strict entry inequalities. Same mechanism neighborhood, different exposed development experiment identities.',
        'count':'All three original independent_mechanism_increment fields are false; do not relabel as three independent mechanisms.',
        'parent_reference':'proposal parent_lineage remains historical throttle12, while predecessor_program/current cost context advances c1->c2->c3; source novelty must be judged against immediate and observed ancestry, not only the distant parent.'},
      'adoption_constraints':[
        'Preserve original results, costs, sample exposure and every past selection; no historical rerun or refund.',
        'Use native, pure-price, funding, fees, baseline slip and stress separately. Gross negative argues against a fees-only explanation but not against all possible research.',
        'A new name, exit threshold or close normalization is not new source orthogonality. Improvements and replications remain permissible with explicit information value and identity.',
        'Compare against relevant observed ancestors and state which testable uncertainty the next experiment changes; do not merely set the latest loss as a lower bar to beat.',
        'Missing mark in proposal scope is not proof Hub/Worker lacks mark data; present grammar is OHLCV-only and cannot express arbitrary feature-vs-feature/subtract/divide.',
        'Use DEVELOPMENT_EXPOSED for this material. Independent validation must use separately fixed, unexposed material and a lawful evaluator.',
        'Do not require positive prior results to admit testable research; do not equate authentic negative results with fabrication.',
        'No strategy or new source is mandated by this packet. Main/Hermes choose a justified question within the proven finite parent allocation.'],
      'not_proven':['global opportunity exhaustion','family impossibility','independent profit','true execution fills','historical funding coverage','new upper allocation']}
    emit('successor-learning.json',learning)
    coordination={'schema':'qf_coordination_v1','mission':MISSION,'at':stamp,
       'state':'R48 source correction prepared; 3 completed development runs, not 3 independent mechanisms. Upper-allocation implementation belongs to Main/Hermes; this source grants no budget.',
       'corrected_reconciliation':'USDT native/baseline-slip/stress: c1 -14.48573394/-26.31287784/-38.14002174; c2 -36.72575292/-48.70811252/-60.69047212; c3 -22.17684168/-35.07279803/-47.96875438. Original c2 already contains stress. All original records and settlements remain intact. This sidecar adds zero economic runs or independent positive evidence.',
       'withdrawn_inferences':['c3 native best and pressure worst','c2 original pressure absent','gross including funding is pure-price gross','three negative variants prove whole family impossible','negative gross is fabricated evidence'],
       'preferred_successor':'Main integrates this source correction and proven finite upper-allocation governance; existing Hermes/observer consumes exposed developmental learning before choosing the next valuable experiment. No publication or task dispatch was executed by this sidecar.'}
    emit('coordination.json',coordination)
    source_record={'mission':MISSION,'at':stamp,'source':{'path':str(REMOTE/'append-only-correction.json'),'sha256':sha((H/'append-only-correction.json').read_bytes())},
        'learning':{'path':str(REMOTE/'successor-learning.json'),'sha256':sha((H/'successor-learning.json').read_bytes())},
        'old_history_preserved':True,'publication_state':'SOURCE_ONLY_NOT_PUBLISHED',
        'google_current_revision_readback':False,'mac_current_revision_readback':False,
        'independent_acceptance':False}
    emit('source-reference.json',source_record)
    old_index_path=D/'knowledge/delivery-checkpoint.json'
    index=copy.deepcopy(json.loads(sources['files'][str(old_index_path)]['text']))
    destination='knowledge-closure-20260920-r48-economic-truth'
    index['entries']=[e for e in index['entries'] if e['role'] not in {'source_record','coordination'}]
    for role,name in [('source_record','source-reference.json'),('coordination','coordination.json')]:
        index['entries'].append({'role':role,'path':destination+'/'+name,'sha256':sha((H/name).read_bytes()),'recorded_at':stamp})
    emit('proposed-delivery-checkpoint.json',index)
    emit('publication-cas-plan.json',{
      'status':'PREPARED_ONLY_MAIN_APPROVAL_REQUIRED','new_scheduler':False,'new_publisher':False,
      'shared_mutations_performed':False,
      'hermes_source':{'path':str(source_path),'expected_before_sha256':source['sha256'],'candidate_path':str(REMOTE/'proposed-hermes-source.md'),'candidate_sha256':sha((H/'proposed-hermes-source.md').read_bytes()),
       'action':'Existing writer lock; retain old content/hash under versioned history, then compare-and-swap source. Existing native publisher handles original Google file; read back exact revision separately.'},
      'machine_index':{'path':str(old_index_path),'expected_before_sha256':sources['files'][str(old_index_path)]['sha256'],
       'candidate_path':str(REMOTE/'proposed-delivery-checkpoint.json'),'candidate_sha256':sha((H/'proposed-delivery-checkpoint.json').read_bytes()),
       'existing_lock':str(D/'knowledge/runtime/delivery-checkpoint.lock'),
       'copy_verified_source_records_to':str(D/destination),
       'consumer':'mission_live_facts.knowledge_records -> observer_knowledge_projection -> existing native Google publisher -> existing Mac pull',
       'conflict_action':'If bytes changed, STOP and rebase against Main current combined closure; never overwrite concurrently changed index or future acceptance reference.'},
      'destination_proof':'source-save != index acceptance != Google upload != native readback != Mac mirror. All later stages pending Main integration.'})
    print(json.dumps({'state':'DRAFT_COMPLETE','correction':sha((H/'append-only-correction.json').read_bytes()),'candidate_source':sha((H/'proposed-hermes-source.md').read_bytes())}))


if __name__=='__main__':main()
