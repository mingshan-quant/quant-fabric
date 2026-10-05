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
                   'successful_read_completed_at': iso(completed) if source.get('status') == 'READ' else None,
                   'original_watermark': copy.deepcopy(source)}
             for name, source in sources.items() if isinstance(source, dict)}
    return {'schema': 'quant-fabric/report-generation-provenance/1',
        'code_sources': copy.deepcopy(before), 'source_identity': snapshot['source_identity'],
        'collection_returned_at': iso(completed), 'clock': clock,
        'source_reads': reads,
        'semantics': 'READ_RETURN_CONFIRMED_BY_COLLECTOR_NOT_NEW_FACT_OR_ACCEPTANCE',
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


def first_screen(report, summary):
    metrics = report.get('metrics') or {}
    state = report.get('current_state') or {}
    ext = report.get('seven_dimensions') or {}
    one_day = (ext.get('retrospective') or {}).get('1d') or {}
    adoption = (one_day.get('metrics') or {}).get('lessons_adopted_and_regression_verified') or {}
    barrier = copy.deepcopy(summary['first_observed_barrier'])
    if barrier.get('scope') == 'REGISTERED_PROGRAM_NOT_GLOBAL':
        barrier.update(status=UNKNOWN, reason='PROGRAM_FIELD_FACT_TIME_NOT_BOUND')
    barrier.update(owner=barrier.get('next_consumer') or UNKNOWN,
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
    g1 = {'id': 'G1', 'economic_runs': copy.deepcopy(metrics.get('economic_runs') or {}),
          'engineering_failures': copy.deepcopy(metrics.get('engineering_failures') or {}),
          'scope': 'BOUND_DECLARED_DEVELOPMENT_NOT_ALL_MISSION',
          'other_work': copy.deepcopy(sep.get('buckets')) if sep.get('status') == 'READ' else None,
          'real_account_net_usdt': None, 'independent_oos': UNKNOWN}
    g1['display'] = ('G1 研究/经济：声明开发执行 '+text(g1['economic_runs'].get('value'), 16)+
        '、工程失败 '+text(g1['engineering_failures'].get('value'), 16)+
        '；实盘/OOS UNKNOWN。运营/未分类分列，覆盖不代表全项目。')
    g2 = {'id': 'G2', 'adoption_and_regression': copy.deepcopy(adoption),
          'aftereffect': UNKNOWN, 'reason': 'ADOPTION_TO_UNTUNED_FOLLOWON_RESULT_NOT_BOUND'}
    g2['display'] = ('G2 改进：采用＋回归 '+text(adoption.get('value'), 16)+
        '；后效 UNKNOWN（缺未调优后续结果关联）。负结果不等于赚钱改善。')
    o1 = {'id': 'O1', 'planned_consumer': barrier.get('next_consumer') or UNKNOWN,
          'observed_handoff': handoff, 'scope': 'CURRENT_BOUND_TASK_RECEIPT_NOT_CLOSED_WINDOW_TOTAL'}
    o1['display'] = ('O1 接棒：计划 '+text(o1['planned_consumer'], 40)+'；原回执 '+
        (text(handoff.get('status'), 16)+'/'+text(handoff.get('target_node'), 30)+'/'+clock(handoff.get('status_at'))
         if handoff else 'UNKNOWN（无同任务领取/执行回执）')+'；ACK/名称不代执行。')
    blockers = {'id': 'BLOCKERS', 'items': [barrier], 'global_first_cause': UNKNOWN}
    blockers['display'] = ('阻塞≤3：'+text(barrier.get('status'), 50)+' ['+text(barrier.get('scope'), 48)+
        ']；负责 '+text(barrier['owner'], 40)+'；下一步核原治理及接收回执。全局首因 UNKNOWN。')
    resource = {'id': 'COST_RESOURCE_OWNER', 'estimated_cost': copy.deepcopy(pricing),
        'actual_cost_facts': costs, 'actual_paid_cny': None, 'jev': UNKNOWN,
        'available_bytes': latest.get('available_bytes'), 'recovery_floor_bytes': latest.get('recovery_floor_bytes'),
        'resource_observed_at': latest.get('at'), 'owner_action_facts': actions,
        'owner_required_decision': UNKNOWN, 'resource_grant': UNKNOWN}
    resource['display'] = ('费用/资源/Owner：'+text(pricing.get('window_days'), 8)+'日估计 '+
        text(pricing.get('estimated_cost_cny_derived'), 22)+' CNY（非本窗/实付）；实付/Jev UNKNOWN。可用 '+
        human_bytes(resource['available_bytes'])+'；恢复底线 '+human_bytes(resource['recovery_floor_bytes'])+
        '；Owner必要决定 UNKNOWN，原件动作见JSON；不新增授权。')
    return {'schema': 'quant-fabric/owner-first-screen/1', 'report_id': report['report_id'],
        'revision': report['revision'], 'source_identity': report['source_identity'],
        'as_of': report['as_of'], 'items': [g1, g2, o1, blockers, resource],
        'collection': {'completed_at': provenance.get('collection_returned_at'),
            'generator_sha256': (provenance.get('code_sources') or {}).get('generator', {}).get('sha256'),
            'canonical_last_recorded_at': ((watermarks.get('canonical') or {}).get('watermark') or {}).get('created_at'),
            'registry_last_recorded_at': (watermarks.get('acceptance_registry') or {}).get('last_recorded_at'),
            'collection_capability': 'SCOPED_SOURCE_READS_ONLY_NOT_BUSINESS_EXECUTION'}}


def render_first_screen(view):
    if [item.get('id') for item in view['items']] != ['G1', 'G2', 'O1', 'BLOCKERS', 'COST_RESOURCE_OWNER']:
        raise ValueError('FIVE_ITEM_SUMMARY_SHAPE')
    collection = view['collection']
    note = ('采集返回 '+clock(collection.get('completed_at'))+'；Canonical末条 '+
        clock(collection.get('canonical_last_recorded_at'))+'；Registry末条 '+
        clock(collection.get('registry_last_recorded_at'))+'；生成器 '+
        text(collection.get('generator_sha256'), 16)+'。读时点不刷新事实，哈希不代运行资格。')
    return ['', '## 经营首屏（同源五项）', note] + ['- '+item['display'] for item in view['items']]
