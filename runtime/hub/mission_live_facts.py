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
PROGRAM_STATUSES = set('READY WAIT_IN_FLIGHT WAIT_RESULT_CUSTODY_OR_REPAIR WAIT_RESULT_CUSTODY WAIT_ZERO_SIGNAL_REVIEW BUDGET_COMPLETE OBSERVED_IDENTITY_REQUIRES_SUCCESSOR PROGRAM_COMPLETE WAIT_TRANSPORT_RETRY_COOLDOWN RECOVERY_UNKNOWN COMPLETED SUCCESS FAILED PARTIAL REJECTED CANCELLED EXPIRED SUPERSEDED ARCHIVED UNKNOWN_CACHED_SELECTOR_STATE MISSING_PROGRAM_STATE WAIT_FOR_MATCHING_PROGRAM_STATE NO_ACTIVE_PROGRAM CACHE_INPUT_INVALID CACHE_RECORD_INVALID UNKNOWN'.split())
ACCEPTANCE_STATUSES=set('NEW_UNREVIEWED CANONICAL_ACCEPTED ACCEPTED ACCEPTED_WITH_NOTES ACCEPTANCE_FAIL PARTIAL REJECTED UNKNOWN ACCEPTANCE_RECEIPT_GAP'.split())

def safe(value):
    return value if isinstance(value,str) and SAFE.fullmatch(value) and not re.search(r'(?i)(gh[pousr]_|github_pat_|sk-|xox[baprs]-|AIza)',value) else None

def strict_pairs(pairs):
    out={}
    for k,v in pairs:
        if k in out:raise ValueError('DUPLICATE_KEY')
        out[k]=v
    return out

def obj(value):return value if isinstance(value,dict) else {}

def delivery_failures(root):
    result={'status':'UNKNOWN','failed':None,'unknown':None,'unresolved_total':None,'complete':False,'reader_fingerprint':None,'receipt':False}
    try:
        from owner_attention_gate import read_owner_delivery_failures
        value=read_owner_delivery_failures(root,row_limit=20,timeout_seconds=1.0)
        if value.get('schema_version',value.get('schema'))!='owner_native_delivery_failures_v1':return result
        result['status']=value['status'] if value.get('status') in {'OK','PARTIAL','UNKNOWN'} else 'UNKNOWN'
        result['complete']=value.get('counts_complete') is True
        for key in ('failed','unknown','unresolved_total'):
            count=obj(value.get('counts')).get(key)
            result[key]=count if type(count) is int and count>=0 else None
        fingerprint=value.get('reader_fingerprint')
        result['reader_fingerprint']=fingerprint if isinstance(fingerprint,str) and re.fullmatch('[0-9a-f]{64}',fingerprint) else None
    except Exception:
        pass
    return result

def number(value):
    return value if type(value) in (int,float) and math.isfinite(value) else None

def timevalue(value):
    try:
        d=datetime.fromisoformat(value.replace('Z','+00:00'))
        if d.tzinfo is None:return None
        return d.astimezone(timezone.utc)
    except (ValueError,TypeError,AttributeError):
        return None

COORDINATION_FIELDS = ('state', 'corrected_reconciliation', 'withdrawn_inferences',
                       'preferred_successor', 'unselected_route', 'existing_candidate_pool')

def coordination_view(data, record, now):
    """Only the current indexed, hash-checked role may supply attributed claims."""
    out={'status':'UNSUPPORTED_OR_INVALID_CONTRACT', 'path':record['path'],
         'sha256':record['sha256'], 'source_generated_at':None,
         'freshness':'UNKNOWN', 'claims':{}, 'authority':'ATTRIBUTED_COORDINATION_NOT_ACCEPTANCE_OR_BUDGET'}
    if not isinstance(data,dict) or data.get('schema')!='qf_coordination_v1' or data.get('mission')!=MISSION:
        return out
    stamp=timevalue(data.get('at'))
    if stamp is None:return out
    out['source_generated_at']=stamp.isoformat()
    age=(now-stamp).total_seconds()
    if age < -60:
        out['status']='SOURCE_TIME_IN_FUTURE';return out
    claims={}
    for k in COORDINATION_FIELDS:
        if k not in data:continue
        values=data[k] if k=='withdrawn_inferences' else [data[k]]
        if not isinstance(values,list) or len(values)>8:
            out['status']='FIELD_CONTRACT_GAP';return out
        for v in values:
            if (not isinstance(v,str) or not 1<=len(v)<=1000 or
                any(ord(ch)<32 for ch in v) or
                re.search(r'(?i)(gh[pousr]_|github_pat_|sk-|xox[baprs]-|AIza|-----BEGIN .*PRIVATE)',v)):
                out['status']='FIELD_CONTRACT_GAP';return out
        claims[k]=values if k=='withdrawn_inferences' else values[0]
    out.update(status='HASH_BOUND_ATTRIBUTED_CLAIMS',claims=claims,
               freshness='STALE' if age>1800 else 'FRESH_AT_SOURCE_READ')
    return out

def knowledge_records(root, reader, observed, coordination=None, now=None):
    """Read explicit supporting references; never search latest files or infer acceptance."""
    base=root/'04_reports'/MISSION
    index=base/'knowledge/delivery-checkpoint.json'
    empty={'status':'MISSING_OR_INVALID_INDEX','index_sha256':None,'records':[]}
    try:
        raw=reader(index,16384); observed[index]=(hashlib.sha256(raw).hexdigest(),16384)
        data=json.loads(raw,object_pairs_hook=strict_pairs)
        if set(data)!={'schema','mission','entries'} or data['schema']!='mission-knowledge-index/v1' or data['mission']!=MISSION:raise ValueError()
        entries=data['entries']
        if not isinstance(entries,list) or len(entries)>8:raise ValueError()
        roles=set();records=[]
        for e in entries:
            if set(e)!={'role','path','sha256','recorded_at'}:raise ValueError()
            if e['role'] not in {'source_record','coordination','google_upload','mac_mirror','native_approval'} or e['role'] in roles:raise ValueError()
            roles.add(e['role'])
            rel=Path(e['path'])
            if safe(e['path']) is None or rel.is_absolute() or '..' in rel.parts or not rel.parts[0].startswith(('knowledge-closure-','approval-')):raise ValueError()
            if not re.fullmatch('[0-9a-f]{64}',e['sha256']) or timevalue(e['recorded_at']) is None:raise ValueError()
            p=base/rel
            if not p.resolve().is_relative_to(base.resolve()) or any((base/Path(*rel.parts[:i])).is_symlink() for i in range(1,len(rel.parts)+1)):raise ValueError()
            status='UNVERIFIED_REFERENCE'
            try:
                body=reader(p,65536); digest=hashlib.sha256(body).hexdigest();observed[p]=(digest,65536)
                if digest==e['sha256']:
                    status='HASH_BOUND_RECORD_NOT_LIVE_PROBE'
                    if e['role']=='coordination' and coordination is not None:
                        try:
                            data=json.loads(body,object_pairs_hook=strict_pairs,
                                            parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
                            coordination.update(coordination_view(data,e,now))
                        except (ValueError,RecursionError,TypeError):
                            coordination['status']='MALFORMED_COORDINATION'
            except (OSError,ValueError):pass
            records.append(dict(e,status=status))
        return {'status':'EXPLICIT_REFERENCES','index_sha256':hashlib.sha256(raw).hexdigest(),'records':records}
    except FileNotFoundError:
        observed[index]=(None,16384)
        return empty
    except (OSError,ValueError,TypeError,KeyError,AttributeError):return empty

def collect(root, now, reader, selector=None, program_snapshot=None):
    root=Path(root)
    gaps=[];observed={}
    def read(relative, expected=None, limit=4*1024*1024):
        p=root/relative
        try:
            raw=reader(p,limit)
            observed[p]=(hashlib.sha256(raw).hexdigest(),limit)
            if expected and hashlib.sha256(raw).hexdigest()!=expected:raise ValueError('HASH_MISMATCH')
            data=json.loads(raw,object_pairs_hook=strict_pairs)
            if not isinstance(data,dict):raise ValueError('OBJECT_REQUIRED')
            return data
        except FileNotFoundError:
            observed[p]=(None,limit);gaps.append(relative);return {}
        except (OSError,ValueError,TypeError):
            gaps.append(relative)
            return {}
    n=obj(obj(read('14_ledgers/latest_node_state.json').get('workers')).get('local-01'))
    if not n:gaps.append('14_ledgers/latest_node_state.json:worker_record')
    stamp=timevalue(n.get('timestamp')); age=(now-stamp).total_seconds() if stamp else None
    worker={'version':safe(n.get('worker_version')),'generation':safe(n.get('worker_generation') or n.get('runtime_instance_id')),'source_sha256':safe(n.get('runtime_source_hash')),'package_sha256':safe(n.get('package_hash')),'claim':safe(n.get('current_claim_id')),'task':safe(n.get('current_task')),'observation_status':'FRESH_AT_PUBLICATION' if age is not None and 0<=age<=180 else 'STALE_OR_UNKNOWN','basis':'HUB_NODE_STATE_NOT_PROOF_OF_TASK_SUCCESS'}
    state=read('14_ledgers/canonical_delivery_registry_state.json')
    records=state.get('deliveries')
    if not isinstance(records,list):records=[];gaps.append('14_ledgers/canonical_delivery_registry_state.json:deliveries')
    rows=[x for x in records if isinstance(x,dict) and x.get('delivery_identity')==DELIVERY]
    matched=rows[0] if len(rows)==1 and rows[0].get('manifest_sha256')==MANIFEST else {}
    status=matched.get('status') if matched.get('status') in ACCEPTANCE_STATUSES else 'UNKNOWN'
    notified=state.get('notified_delivery_identities')
    acceptance={'delivery_identity':DELIVERY,'manifest_sha256':MANIFEST,'status':status,'canonical_accepted':matched.get('canonical_accepted') if type(matched.get('canonical_accepted')) is bool else None,'evidence_sha256':safe(matched.get('acceptance_evidence_sha256')),'notification_ack':DELIVERY in notified if isinstance(notified,list) else None,'basis':'EXACT_REVISION_REGISTRY_PROJECTION_NOT_BUILDER_ACCEPTANCE'}
    if acceptance['canonical_accepted'] and (not acceptance['evidence_sha256'] or not matched.get('acceptance_evidence_path')):
        acceptance['canonical_accepted']=False;acceptance['status']='ACCEPTANCE_RECEIPT_GAP'
    outcomes=[]
    for label,path,sha in RESULTS:
        relative='04_reports/'+MISSION+'/'+path
        result=read(relative,sha,1024*1024);stats=obj(result.get('structured_backtest_result'))
        outcomes.append({'role':label,'task_id':safe(result.get('task_id')),'raw_sha256':sha,'status':'RESULT_PRESENT' if result.get('status_ok') is True else 'UNKNOWN','trades':number(stats.get('total_trades')),'native_net_before_separate_slippage':number(stats.get('profit_total_abs')),'economic_grade':'EXPOSED_DEVELOPMENT_NOT_INDEPENDENT','source':relative})
    owns_snapshot=program_snapshot is None
    if owns_snapshot:
        from observer_knowledge_projection import ProgramStateSnapshot
        program_snapshot=ProgramStateSnapshot(root)
    pstate=program_snapshot.value or {}
    if program_snapshot.error or program_snapshot.value is None:
        gaps.append('14_ledgers/research_program_state.json:'+(program_snapshot.error or 'MISSING'))
    programs=[];selected=obj(obj(selector).get('payload'))
    state_time=timevalue(pstate.get('generated_at'))
    source_time=state_time.isoformat() if state_time else None
    rows=pstate.get('programs')
    valid=(pstate.get('schema_version')=='governed_research_program_v1' and pstate.get('task_owner')=='observer_candidate_bridge'
           and isinstance(rows,list) and len(rows)<=8 and source_time==obj(selector).get('source_generated_at')
           and selected.get('program_state_status') in PROGRAM_STATUSES)
    matching=[p for p in rows if isinstance(p,dict) and p.get('program_id')==selected.get('program_id')] if valid else []
    if len(matching)!=1 or str(matching[0].get('status','')).upper()!=selected.get('program_state_status'):
        matching=[];gaps.append('14_ledgers/research_program_state.json:unbound_or_invalid')
    for p in matching:
        evidence=[]
        for e in obj(p.get('evidence')).values():
            if not isinstance(e,dict):continue
            interpretation=obj(e.get('development_interpretation'))
            costs=obj(interpretation.get('actual_notional_costs'))
            totals=obj(costs.get('totals'))
            def decimal_value(k):
                v=totals.get(k)
                return v if isinstance(v,str) and re.fullmatch(r'-?\d+(?:\.\d+)?',v) and len(v)<=70 else None
            # Only the two explicitly authorized result hashes may expose metrics here.
            if e.get('sha256') not in {r[2] for r in RESULTS}:continue
            classification=interpretation.get('classification')
            if classification not in {'DEVELOPMENT_THIN_SAMPLE','DEVELOPMENT_POSITIVE','DEVELOPMENT_NONPOSITIVE','ZERO_SIGNAL'}:classification='UNKNOWN'
            evidence.append({'source_sha256':safe(e.get('sha256')),'source_commit':number(e.get('kernel_commit_seq')),'classification':classification,'net_after_slippage':decimal_value('net_after_slippage'),'stress_net':decimal_value('stress_net'),'formal_acceptance':False,'basis':'NATIVE_DEVELOPMENT_INTERPRETATION_NOT_INDEPENDENT_REVIEW'})
        programs.append({'program_id':selected.get('program_id'),'status':selected.get('program_state_status'),'source_generated_at':source_time,'stale':selected.get('program_state_stale') is not False,'expiry':selected.get('program_expiry_status'),'evidence':evidence,'consumer':'GOVERNANCE_RECEIPT_NOT_PROVEN'})
    root_obj=read('00_root_seed/current_root_package.json')
    root_summary={k:safe(root_obj.get(k)) for k in ('version','revision','sha256','status')}
    offline_token=root/'09_configs/hermes/google_token.json'
    publication_auth='NOT_PROVEN_BY_THIS_PROJECTION' if offline_token.is_file() else 'DEFAULT_GOOGLE_TOKEN_PATH_ABSENT'
    value={'schema':'mission-live-facts/v2','read_hour':now.replace(minute=0,second=0,microsecond=0).isoformat(),'worker':worker,'acceptance':acceptance,'development_results':outcomes,'programs':programs,'root':root_summary,'publication_auth':publication_auth,'source_gaps':gaps,'r3_receipt':'knowledge/r3-received/receipt.json','mac_r2_automation':'DELETED_NOT_RECREATED','next_research':'GOVERNANCE_RECEIPT_NOT_PROVEN_NO_AUTOMATIC_REFILL','fact_class':'DERIVED_NOT_CANONICAL'}
    value['owner_delivery_failures']=delivery_failures(root)
    value['schema']='mission-live-facts/v4'
    value['program_state_source']=program_snapshot.source()
    coordination={'status':'MISSING_OR_UNVERIFIED', 'path':None, 'sha256':None,
                  'source_generated_at':None,'freshness':'UNKNOWN','claims':{},
                  'authority':'ATTRIBUTED_COORDINATION_NOT_ACCEPTANCE_OR_BUDGET'}
    value['knowledge_delivery']=knowledge_records(root,reader,observed,coordination,now)
    value['current_coordination']=coordination
    from reporting_snapshot import read_research_supply
    supply,supply_source=read_research_supply(root,now)
    value['research_supply']={'view':supply,'source':supply_source}
    if supply_source.get('sha256'):
        observed[root/'14_ledgers/research_development_supply_state.json']=(supply_source['sha256'],65536)
    validate(value)
    for path,(expected,limit) in observed.items():
        try:actual=hashlib.sha256(reader(path,limit)).hexdigest()
        except FileNotFoundError:actual=None
        if actual!=expected:raise ValueError('FACT_CHANGED_DURING_READ')
    if owns_snapshot:program_snapshot.verify()
    return value

def validate(value):
    if not isinstance(value,dict) or value.get('schema') not in {'mission-live-facts/v2','mission-live-facts/v3','mission-live-facts/v4'} or value.get('fact_class')!='DERIVED_NOT_CANONICAL':raise ValueError('LIVE_FACT_BOUNDARY')
    expected={'schema','read_hour','worker','acceptance','development_results','programs','root','publication_auth','source_gaps','r3_receipt','mac_r2_automation','next_research','fact_class','owner_delivery_failures'}
    if value['schema'] in {'mission-live-facts/v3','mission-live-facts/v4'}:expected.add('knowledge_delivery')
    if value['schema']=='mission-live-facts/v4':expected.update({'program_state_source','current_coordination'})
    if value['schema']=='mission-live-facts/v4' and 'research_supply' in value:
        expected.add('research_supply')
        supply=value['research_supply']
        if not isinstance(supply,dict) or set(supply)!={'view','source'}:raise ValueError('SUPPLY_SHAPE')
        view=supply['view']
        if (view.get('schema')!='report_research_supply_v1' or view.get('economic_acceptance') is not False
                or view.get('consumer_execution_proven') is not False):raise ValueError('SUPPLY_BOUNDARY')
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
    if any(a[k] is not None and type(a[k]) is not bool for k in ('canonical_accepted','notification_ack')) or a['basis']!='EXACT_REVISION_REGISTRY_PROJECTION_NOT_BUILDER_ACCEPTANCE' or a['status'] not in ACCEPTANCE_STATUSES:raise ValueError('ACCEPTANCE_SCOPE')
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
        fields(p,'program_id status source_generated_at stale expiry evidence consumer')
        text_or_none(p['program_id']);text_or_none(p['status'])
        if p['status'] not in PROGRAM_STATUSES or timevalue(p['source_generated_at']) is None or type(p['stale']) is not bool or p['expiry'] not in {'VALID_AT_PROJECTION','EXPIRED','EXPIRY_UNKNOWN','NOT_APPLICABLE'}:raise ValueError('PROGRAM_SOURCE_SCOPE')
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
    d=value['owner_delivery_failures'];fields(d,'status failed unknown unresolved_total complete reader_fingerprint receipt')
    if d['status'] not in {'OK','PARTIAL','UNKNOWN'} or type(d['complete']) is not bool or d['receipt'] is not False:raise ValueError('DELIVERY_SCOPE')
    for k in ('failed','unknown','unresolved_total'):
        if d[k] is not None and (type(d[k]) is not int or d[k]<0):raise ValueError('DELIVERY_COUNT')
    if d['reader_fingerprint'] is not None and not re.fullmatch('[0-9a-f]{64}',d['reader_fingerprint']):raise ValueError('DELIVERY_FINGERPRINT')
    if timevalue(value['read_hour']) is None:raise ValueError('FACT_TIME')
    if value['publication_auth'] not in {'NOT_PROVEN_BY_THIS_PROJECTION','DEFAULT_GOOGLE_TOKEN_PATH_ABSENT'}:raise ValueError('AUTH_FACT_SCOPE')
    if value['r3_receipt']!='knowledge/r3-received/receipt.json' or value['next_research']!='GOVERNANCE_RECEIPT_NOT_PROVEN_NO_AUTOMATIC_REFILL':raise ValueError('CONSUMER_BOUNDARY')
    if not isinstance(value['source_gaps'],list) or any(safe(x) is None for x in value['source_gaps']):raise ValueError('SOURCE_GAP_SHAPE')
    if value['schema'] in {'mission-live-facts/v3','mission-live-facts/v4'}:
        k=value['knowledge_delivery'];fields(k,'status index_sha256 records')
        if k['status'] not in {'EXPLICIT_REFERENCES','MISSING_OR_INVALID_INDEX'} or not isinstance(k['records'],list) or len(k['records'])>8:raise ValueError('KNOWLEDGE_SHAPE')
        if k['index_sha256'] is not None and not re.fullmatch('[0-9a-f]{64}',k['index_sha256']):raise ValueError('KNOWLEDGE_HASH')
        roles=set()
        for e in k['records']:
            fields(e,'role path sha256 recorded_at status')
            if e['role'] not in {'source_record','coordination','google_upload','mac_mirror','native_approval'} or e['role'] in roles:raise ValueError('KNOWLEDGE_ROLE')
            roles.add(e['role'])
            if safe(e['path']) is None or '..' in Path(e['path']).parts or Path(e['path']).is_absolute() or not Path(e['path']).parts[0].startswith(('knowledge-closure-','approval-')):raise ValueError('KNOWLEDGE_PATH')
            if not re.fullmatch('[0-9a-f]{64}',e['sha256']) or timevalue(e['recorded_at']) is None:raise ValueError('KNOWLEDGE_BINDING')
            if e['status'] not in {'HASH_BOUND_RECORD_NOT_LIVE_PROBE','UNVERIFIED_REFERENCE'}:raise ValueError('KNOWLEDGE_STRENGTH')
    if value['schema']=='mission-live-facts/v4':
        s=value['program_state_source']
        fields(s,'path sha256 bytes limit_bytes status scope')
        if s['path']!='14_ledgers/research_program_state.json' or s['limit_bytes']!=16*1024*1024 or s['scope']!='COMPLETE_BOUNDED_SOURCE_NOT_ECONOMIC_ACCEPTANCE':raise ValueError('STATE_SOURCE_SCOPE')
        if s['status'] not in {'PARSED','MISSING','INVALID_JSON','JSON_OBJECT_REQUIRED','DUPLICATE_JSON_KEY','NON_FINITE_JSON','PROGRAM_STATE_STRUCTURE_LIMIT'}:raise ValueError('STATE_SOURCE_STATUS')
        if s['status']=='MISSING':
            if s['sha256'] is not None or s['bytes'] is not None:raise ValueError('STATE_SOURCE_MISSING')
        elif (not isinstance(s['sha256'],str) or not re.fullmatch('[0-9a-f]{64}',s['sha256']) or
              type(s['bytes']) is not int or not 0<=s['bytes']<=s['limit_bytes']):raise ValueError('STATE_SOURCE_IDENTITY')
        c=value['current_coordination']
        fields(c,'status path sha256 source_generated_at freshness claims authority')
        if c['authority']!='ATTRIBUTED_COORDINATION_NOT_ACCEPTANCE_OR_BUDGET' or c['freshness'] not in {'UNKNOWN','STALE','FRESH_AT_SOURCE_READ'}:raise ValueError('COORDINATION_AUTHORITY')
        if c['status'] not in {'MISSING_OR_UNVERIFIED','UNSUPPORTED_OR_INVALID_CONTRACT','SOURCE_TIME_IN_FUTURE','FIELD_CONTRACT_GAP','MALFORMED_COORDINATION','HASH_BOUND_ATTRIBUTED_CLAIMS'}:raise ValueError('COORDINATION_STATUS')
        if c['source_generated_at'] is not None and (not isinstance(c['source_generated_at'],str) or len(c['source_generated_at'])>40 or timevalue(c['source_generated_at']) is None):raise ValueError('COORDINATION_TIME')
        if c['path'] is not None or c['sha256'] is not None:
            refs=[r for r in value['knowledge_delivery']['records'] if r['role']=='coordination' and r['status']=='HASH_BOUND_RECORD_NOT_LIVE_PROBE']
            if len(refs)!=1 or (refs[0]['path'],refs[0]['sha256'])!=(c['path'],c['sha256']):raise ValueError('COORDINATION_REFERENCE_BINDING')
        if not isinstance(c['claims'],dict) or set(c['claims'])-set(COORDINATION_FIELDS):raise ValueError('COORDINATION_FIELDS')
        if c['status']!='HASH_BOUND_ATTRIBUTED_CLAIMS' and c['claims']:raise ValueError('COORDINATION_UNVERIFIED_CLAIMS')
        if c['status']=='HASH_BOUND_ATTRIBUTED_CLAIMS':
            refs=[r for r in value['knowledge_delivery']['records'] if r['role']=='coordination' and r['status']=='HASH_BOUND_RECORD_NOT_LIVE_PROBE']
            if len(refs)!=1 or (refs[0]['path'],refs[0]['sha256'])!=(c['path'],c['sha256']):raise ValueError('COORDINATION_REFERENCE_BINDING')
            data=dict(c['claims'],schema='qf_coordination_v1',mission=MISSION,at=c['source_generated_at'])
            at=timevalue(c['source_generated_at'])
            if at is None:raise ValueError('COORDINATION_TIME')
            checked=coordination_view(data,refs[0],at)
            if checked['claims']!=c['claims'] or checked['status']=='FIELD_CONTRACT_GAP':raise ValueError('COORDINATION_CLAIM_SHAPE')
    if len(json.dumps(value,allow_nan=False))>24000:raise ValueError('LIVE_FACT_SIZE')
    return value

def render(value):
    validate(value);w=value['worker'];a=value['acceptance']
    absent='未观察到' if w['observation_status']=='FRESH_AT_PUBLICATION' else 'UNKNOWN'
    lines=['## 当前运行与验收','',f"- 工蜂运行版本：{w['version'] or 'UNKNOWN'}；观测：{w['observation_status']}。",f"- 当前任务：{w['task'] or absent}；claim：{w['claim'] or absent}。",f"- 原R2正式验收：{a['status']}；canonical接受：{a['canonical_accepted']}；通知ACK：{a['notification_ack']}。",'- 心跳、发布版本、任务完成、通知ACK、正式Acceptance分别取证。','', '## 已有开发结果（不是本日实盘收益）','']
    lines.append('这里是已暴露开发样本及其接收记录，不是独立验收，也不是本日新增独立机制计数。')
    show=lambda v:'UNKNOWN' if v is None else str(v)
    d=value['owner_delivery_failures']
    lines.insert(6,f"- 通知历史留存失败：{show(d['failed'])}；发送结果未知：{show(d['unknown'])}；读取覆盖：{d['status']}。这不是已送达回执；UNKNOWN不清除原队列的失败记录。")
    for r in value['development_results']:
        lines.append(f"- {r['role']}：{r['status']}，交易数{show(r['trades'])}，原生净额{show(r['native_net_before_separate_slippage'])} USDT，未含另列滑点。原件SHA256 `{r['raw_sha256']}`。")
    for p in value['programs']:
        lines.append(f"- 研究计划 `{p['program_id']}`：{p['status']}；源时点 {p['source_generated_at']}；陈旧={p['stale']}；有效期={p['expiry']}。")
        lines.append('- 下一研究治理尚缺可验证接收凭据；消费者名称不代证已启动，现有额度不得自动补充。')
        for e in p['evidence']:
            lines.append(f"  原消费者成本后净额{show(e['net_after_slippage'])}，压力后{show(e['stress_net'])} USDT；{e['classification']}，不是独立验收。")
    if value['schema']=='mission-live-facts/v4':
        s=value['program_state_source'];c=value['current_coordination']
        lines+=['','## Current source and attributed coordination','',
                f"- Complete program-state source: {s['status']}; {s['bytes']} bytes; SHA256 `{s['sha256']}`. Full source remains at `{s['path']}`.",
                '- The historic development result allowlist above is not coverage of all current results. Unlisted metrics are NOT zero, invalidated, or independently accepted.',
                f"- Current coordination: {c['status']}; source time {c['source_generated_at']}; {c['freshness']}.",
                '- These are attributed, hash-bound source statements, not independently recomputed cashflow, execution authority, or an acceptance receipt. Original R2 acceptance above has a separate identity and does not decide successor engineering acceptance.']
        for k,v in sorted(c['claims'].items()):
            lines.append('- '+k+': '+json.dumps(v,ensure_ascii=True)+'.')
        lines.append('- Current successor acceptance and unlisted result metrics require their own exact evidence references; this summary does not fill that coverage gap with a status label.')
    lines+=['','## 下一消费者与边界','','- 计划额度结清不等于市场无机会。下一计划由原Hermes治理入口检查预算后裁定；不自动续杯。','- R3接收回执：`knowledge/r3-received/receipt.json`。Root、研究计划、Worker和交付的版本各自独立。',f"- Hub长期Drive授权：{value['publication_auth']}。当前会话上传不代证无人发布。",'- 已删除Mac r2三十分钟循环；没有重建。Mac离线不改变Hub原生运行。',f"- 缺源：{', '.join(value['source_gaps']) or '本投影固定读取面未发现缺源'}。",'- 原始材料、完整验收和当前预算以Hub原记录为准；本摘要不创造权限或经济晋级。','']
    if 'research_supply' in value:
        supply=value['research_supply']['view'];recheck=supply.get('standing_recheck') or {}
        lines += ['','## 当前开发供给（同源只读）','',
            f"- 状态：{supply['status']}；新鲜度：{supply['freshness']}；源时点：{supply['generated_at']}。",
            f"- 下一接收者：{supply['next_consumer']}；任务：{supply['task_id']}；不是已接收或经济验收证明。",
            f"- 持久重查：{recheck.get('status')}；{recheck.get('reason')}；调度：{recheck.get('schedule')}。",
            '- 重开条件：'+json.dumps(supply['reopen_if'],ensure_ascii=True)+'；没有条件不推定永久耗尽。']
    lines.append('R3回执与Mac r2删除属于带日期的接续上下文：2026-09-10 / 2026-09-09。此投影不探测Mac自动化；Google缺口仅指Hub默认授权文件路径。')
    k=value.get('knowledge_delivery',{'status':'LEGACY_UNCOVERED','records':[]})
    rows={r['role']:r for r in k['records']}
    lines+=['','## 知识交付四段（不得合并为已归档）','',f"索引覆盖：{k['status']}。以下是原件或回执的历史绑定，不是持续在线或自动成功证明。"]
    for role,label in [('source_record','源记录'),('google_upload','Google上传'),('mac_mirror','Obsidian镜像')]:
        r=rows.get(role)
        lines.append(f"- {label}："+(f"{r['status']}；记录时点 {r['recorded_at']}；`{r['path']}`；SHA256 `{r['sha256']}`。" if r else '未证明，缺少本轮绑定回执。'))
    lines.append(f"- 无人发布：Hub本地摘要由原observer生成；Hub→Google {value['publication_auth']}。有会话上传回执不等于长期无人发布；Mac回执也不证明Mac离线可镜像。")
    for role,label in [('coordination','当前协调记录'),('native_approval','原生审批事件')]:
        r=rows.get(role)
        if r:lines.append(f"- {label}：{r['status']}；{r['recorded_at']}；`{r['path']}`；SHA256 `{r['sha256']}`。")
    lines.append('审批事件不等于批准或正式验收。停止的会话不自动恢复；仅Owner明确在场后才安排原生提示。预算、经济研究与自然观察义务仍保留。')
    return '\n'.join(lines).replace('canonical接受：None','canonical接受：UNKNOWN').replace('通知ACK：None','通知ACK：UNKNOWN')
