"""Same-JSON owner summary and collection provenance; no collection or authority."""
import copy
import hashlib
from pathlib import Path
from reporting_snapshot import UNKNOWN, digest, iso, stamp


def source_files(files):
    result = {}
    for name, supplied in sorted(files.items()):
        path = Path(supplied).resolve(strict=True)
        if not path.is_file() or path.suffix != '.py' or path.stat().st_size > 1024 * 1024:
            raise ValueError('GENERATION_SOURCE_FILE_BOUND')
        raw = path.read_bytes()
        result[name] = {'path': str(path), 'size_bytes': len(raw),
                        'sha256': hashlib.sha256(raw).hexdigest()}
    return result


def generation_binding(snapshot, before, after, *, completed_at, clock):
    if before != after or not before or 'generator' not in before or 'collector' not in before:
        raise ValueError('GENERATION_CODE_DRIFT_OR_MISSING')
    sources = snapshot.get('source_watermarks')
    if not isinstance(sources, dict) or digest(sources) != snapshot.get('source_identity'):
        raise ValueError('GENERATION_WATERMARK_IDENTITY')
    completed = stamp(completed_at)
    if completed < stamp(snapshot['source_observed_at']):
        raise ValueError('COLLECTION_COMPLETION_BEFORE_OBSERVATION')
    reads = {name: {'status': source.get('status', UNKNOWN),
                   'successful_read_completed_at': source.get('successful_read_completed_at') if source.get('status') in ('READ','OK') else None,
                   'read_clock': source.get('read_clock','UNOBSERVED_DO_NOT_USE_COLLECTOR_RETURN'),
                   'original_watermark': copy.deepcopy(source)}
             for name, source in sources.items() if isinstance(source, dict)}
    return {'schema': 'quant-fabric/report-generation-provenance/1',
        'code_sources': copy.deepcopy(before), 'source_identity': snapshot['source_identity'],
        'collection_returned_at': iso(completed), 'clock': clock,
        'source_reads': reads,
        'semantics': 'COLLECTOR_RETURN_IS_UPPER_BOUND_NOT_EACH_SOURCE_READ_OR_EVENT_CLOCK',
        'runtime_qualification': 'NOT_ESTABLISHED_BY_SOURCE_FILE_HASHES'}


def text(value, limit=80):
    return str(UNKNOWN if value is None else value).replace('\n', ' ').replace('\r', ' ').replace('|', '/')[:limit]


def human_bytes(value):
    if type(value) is not int:
        return UNKNOWN
    for factor, unit in ((1024**3, 'GiB'), (1024**2, 'MiB'), (1024, 'KiB')):
        if abs(value) >= factor:
            return f'{value / factor:.2f} {unit}（{value}B）'
    return f'{value} B'


def clock(value):
    try:
        return iso(stamp(value))
    except (ValueError, TypeError, AttributeError, OverflowError, OSError):
        return UNKNOWN


def current_source_states(records,category):
    """Latest reported event per scoped task, never index-order or native claim.

    The original ABI has no bound native version selector. Equal event clocks
    with contradictory statuses therefore conflict; a forged record ID/version
    cannot choose a winner. Full originals remain in report_source_context.
    """
    groups={}
    for row in records:
        value=row.get('value') or {}
        if value.get('category')!=category:continue
        key=(row.get('scope'),value.get('task_id'))
        groups.setdefault(key,[]).append(row)
    selected=[]
    for (scope,task_id),rows in groups.items():
        latest=max(stamp(row['event_at']) for row in rows)
        current=[row for row in rows if stamp(row['event_at'])==latest]
        statuses=sorted({row['value']['status'] for row in current})
        conflict=len(statuses)!=1
        selected.append(dict(scope=scope,task_id=task_id,event_at=iso(latest),
            status=UNKNOWN if conflict else statuses[0],
            selection='CONFLICT_SAME_EVENT_CLOCK_UNBOUND_VERSION' if conflict else 'LATEST_REPORTED_EVENT',
            source_record_ids=sorted({row['id'] for row in current}),reported_statuses=statuses,
            version_ordering='NOT_BOUND_NOT_INFERRED_FROM_INDEX_ID',
            authority='DERIVED_SOURCE_REPORTED_STATE_NOT_CLAIM_OR_ACCEPTANCE'))
    return sorted(selected,key=lambda row:(stamp(row['event_at']),row['scope'] or '',row['task_id'] or ''))


def first_screen(report, summary):
    metrics = report.get('metrics') or {}
    state = report.get('current_state') or {}
    ext = report.get('seven_dimensions') or {}
    one_day = (ext.get('retrospective') or {}).get('1d') or {}
    adoption = (one_day.get('metrics') or {}).get('lessons_adopted_and_regression_verified') or {}
    barrier = copy.deepcopy(summary['first_observed_barrier'])
    if barrier.get('scope') == 'REGISTERED_PROGRAM_NOT_GLOBAL':
        barrier.update(status=UNKNOWN, reason='PROGRAM_FIELD_FACT_TIME_NOT_BOUND')
    barrier.update(owner=UNKNOWN,
                   next_action='核同任务接收及当前适用治理原件；不自动放行',
                   status_fact_at=UNKNOWN)
    handoff = None
    for task in state.get('active_tasks') or []:
        at, observed = clock(task.get('status_at')), clock(state.get('observed_at'))
        if (barrier.get('task_id') and task.get('task_id') == barrier['task_id']
                and task.get('status') in ('claimed', 'running') and task.get('target_node')
                and at != UNKNOWN and observed != UNKNOWN and stamp(at) <= stamp(observed)):
            handoff = copy.deepcopy(task)
            break
    pricing = (ext.get('cost_observation') or {}).get('projection') or {}
    capacity = ext.get('capacity_observation') or {}
    latest = capacity.get('latest') or {}
    watermarks = report.get('source_watermarks') or {}
    provenance = report.get('generation_provenance') or {}
    sep = report.get('separations') or {}
    evidence = report.get('owner_evidence') or {}
    # Preserve all original evidence facts and their scopes; an index is not a paid bill or grant.
    actions = [copy.deepcopy(f) for f in evidence.get('facts', []) if f.get('category') == 'owner_action']
    costs = [copy.deepcopy(f) for f in evidence.get('facts', []) if f.get('category') == 'actual_api_cost']
    context=report.get('report_source_context') or {}
    records=[copy.deepcopy(r) for r in context.get('records',[]) if r.get('value') is not None]
    def latest_record(kind):
        selected=[r for r in records if r.get('kind')==kind]
        return max(selected,key=lambda r:r.get('event_at') or r.get('observed_at') or '') if selected else None
    installed, runtime, approval = latest_record('receiver_install'),latest_record('runtime_state_return'),latest_record('owner_fee_source')
    native=[r for r in records if r.get('value',{}).get('category')=='native_task_state']
    material=[r for r in records if r.get('value',{}).get('category')=='material_semantics']
    native_current=current_source_states(native,'native_task_state')
    material_current=current_source_states(material,'material_semantics')
    engineering=[r for r in records if r.get('value',{}).get('category')=='engineering_failure']
    g1 = {'id': 'G1', 'economic_runs': copy.deepcopy(metrics.get('economic_runs') or {}),
          'engineering_failures': copy.deepcopy(metrics.get('engineering_failures') or {}),
          'scope': 'BOUND_DECLARED_DEVELOPMENT_NOT_ALL_MISSION',
          'other_work': copy.deepcopy(sep.get('buckets')) if sep.get('status') == 'READ' else None,
          'real_account_net_usdt': None, 'independent_oos': UNKNOWN}
    g1.update(canonical_coverage_complete=report.get('coverage_complete'),
              full_mission_coverage_complete=False,coverage_catalog=copy.deepcopy(report.get('coverage_catalog')),
              zero_semantics='ZERO_IN_SELECTED_CANONICAL_BUCKETS_NOT_ALL_ENGINEERING_FAILURES')
    g1['source_reported_engineering_failures']=engineering
    g1['display'] = ('G1 研究/经济：声明开发执行 '+text(g1['economic_runs'].get('value'), 16)+
        '、工程失败 '+text(g1['engineering_failures'].get('value'), 16)+
        '（仅声明Canonical桶）；Cloud/桶外失败 UNKNOWN；全Mission覆盖未证。实盘/OOS UNKNOWN。')
    if engineering:
        closed=sum(r['period']=='CLOSED_WINDOW_SOURCE_REPORTED_FACT' for r in engineering)
        later=sum(r['period']=='POST_WINDOW_CONTEXT_NOT_OLD_WINDOW_FACT' for r in engineering)
        g1['display'] += '；有源失败原件本窗'+str(closed)+'/窗后'+str(later)+'（仅已接原件，非全量）。'
    g2 = {'id': 'G2', 'adoption_and_regression': copy.deepcopy(adoption),
          'aftereffect': UNKNOWN, 'reason': 'ADOPTION_TO_UNTUNED_FOLLOWON_RESULT_NOT_BOUND'}
    g2['display'] = ('G2 改进：采用＋回归 '+text(adoption.get('value'), 16)+
        '；后效 UNKNOWN（缺未调优后续结果关联）。负结果不等于赚钱改善。')
    g2.update(source_reported_adoption=installed,material_semantics=material,material_current_states=material_current,
              collection_status=context.get('status','FIELD_NOT_CONNECTED'))
    if installed:
        g2['display'] += '；采用原件 '+text(installed['value']['status'],18)+'/'+clock(installed['event_at'])+'（'+text(installed['period'],45)+'，非回归接受）。'
    if material_current:
        g2['display'] += ('；材料 '+text(material_current[-1]['status'],64)+'（非经济执行'+
            ('；同事件钟状态冲突' if material_current[-1]['selection']=='CONFLICT_SAME_EVENT_CLOCK_UNBOUND_VERSION' else '')+'）。')
    o1 = {'id': 'O1', 'planned_consumer': barrier.get('next_consumer') or UNKNOWN,
          'observed_handoff': handoff, 'scope': 'CURRENT_BOUND_TASK_RECEIPT_NOT_CLOSED_WINDOW_TOTAL'}
    o1['display'] = ('O1 接棒：计划 '+text(o1['planned_consumer'], 40)+'；原回执 '+
        (text(handoff.get('status'), 16)+'/'+text(handoff.get('target_node'), 30)+'/'+clock(handoff.get('status_at'))
         if handoff else 'UNKNOWN（无同任务领取/执行回执）')+'；ACK/名称不代执行。')
    o1.update(runtime_state_observation=runtime,native_task_source_records=native,native_task_current_states=native_current)
    if runtime:
        o1['display'] += '；状态回传 '+text(runtime['value']['status'],25)+'/'+clock(runtime['observed_at'])+'（只读观测，非领取）。'
    if native_current:
        o1['display'] += ('；原卡 '+text(native_current[-1]['task_id'],24)+'/'+text(native_current[-1]['status'],24)+
            ('（同事件钟状态冲突，无绑定版本）' if native_current[-1]['selection']=='CONFLICT_SAME_EVENT_CLOCK_UNBOUND_VERSION' else '')+'。')
    blockers = {'id': 'BLOCKERS', 'items': [barrier], 'global_first_cause': UNKNOWN}
    blockers['display'] = ('阻塞≤3：'+text(barrier.get('status'), 50)+' ['+text(barrier.get('scope'), 48)+
        ']；实际负责 UNKNOWN（未绑定领取）；采集缺源由原发布者补机器原件。全局首因 UNKNOWN。')
    blockers['missing_source_providers']=copy.deepcopy((report.get('coverage_catalog') or {}).get('missing_source_providers',[]))
    resource = {'id': 'COST_RESOURCE_OWNER', 'estimated_cost': copy.deepcopy(pricing),
        'actual_cost_facts': costs, 'actual_paid_cny': None, 'jev': UNKNOWN,
        'available_bytes': latest.get('available_bytes'), 'recovery_floor_bytes': latest.get('recovery_floor_bytes'),
        'resource_observed_at': latest.get('at'), 'owner_action_facts': actions,
        'owner_required_decision': UNKNOWN, 'resource_grant': UNKNOWN}
    resource['source_reported_approval']=approval
    resource['display'] = ('费用/资源/Owner：'+text(pricing.get('window_days'), 8)+'日估计 '+
        text(pricing.get('estimated_cost_cny_derived'), 22)+' CNY（非本窗/实付）；实付/Jev UNKNOWN。可用 '+
        human_bytes(resource['available_bytes'])+'；恢复底线 '+human_bytes(resource['recovery_floor_bytes'])+
        '；样本 '+clock(resource['resource_observed_at'])+'；Owner必要决定 UNKNOWN，原件动作见JSON；不新增授权。')
    if approval:
        v=approval['value']
        resource['display'] += '；具体批准记录 ≤'+text(v['maximum_cny'],16)+' CNY/'+text(v['maximum_physical_requests'],4)+'次，至'+clock(v['expires_at'])+'（转述原件；非grant/余款/实付）。'
    return {'schema': 'quant-fabric/owner-first-screen/1', 'report_id': report['report_id'],
        'revision': report['revision'], 'source_identity': report['source_identity'],
        'as_of': report['as_of'], 'items': [g1, g2, o1, blockers, resource],
        'collection': {'completed_at': provenance.get('collection_returned_at'),
            'generator_sha256': (provenance.get('code_sources') or {}).get('generator', {}).get('sha256'),
            'canonical_last_recorded_at': ((watermarks.get('canonical') or {}).get('watermark') or {}).get('created_at'),
            'registry_last_recorded_at': (watermarks.get('acceptance_registry') or {}).get('last_recorded_at'),
            'successful_source_reads':copy.deepcopy(provenance.get('source_reads') or {}),
            'explicit_machine_source_reads':copy.deepcopy(context.get('reads') or {}),
            'context_collection_status':context.get('status','FIELD_NOT_CONNECTED'),
            'collection_capability': 'SCOPED_SOURCE_READS_ONLY_NOT_BUSINESS_EXECUTION'}}


def render_first_screen(view):
    if [item.get('id') for item in view['items']] != ['G1', 'G2', 'O1', 'BLOCKERS', 'COST_RESOURCE_OWNER']:
        raise ValueError('FIVE_ITEM_SUMMARY_SHAPE')
    collection = view['collection']
    note = ('采集返回 '+clock(collection.get('completed_at'))+'；Canonical末条 '+
        clock(collection.get('canonical_last_recorded_at'))+'；Registry末条 '+
        clock(collection.get('registry_last_recorded_at'))+'；生成器 '+
        text(collection.get('generator_sha256'), 16)+'。读时点不刷新事实，哈希不代运行资格。')
    reads=collection.get('successful_source_reads') or {}
    read_note='源最后成功读取（本次）：'+'；'.join(name+' '+clock((reads.get(name) or {}).get('successful_read_completed_at'))
        for name in ('canonical','acceptance_registry','programs','workers'))+'。未观察读取时刻保留UNKNOWN；不是末条事件。'
    return ['', '## 经营首屏（同源五项）', note,read_note] + ['- '+item['display'] for item in view['items']]
