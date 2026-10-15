"""Shared JSON/Markdown report, immutable revisions and one reserved delivery lane."""
from __future__ import annotations

import argparse
import contextlib
import copy
import fcntl
import hashlib
import json
import os
import subprocess
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from reporting_snapshot import (BJT, SCHEMA, UNKNOWN, collect_snapshot, digest,
                                iso, json_bytes, report_id, stamp, window_for)

JOB_ID = 'fa3182fe5911'
FIRST_ACTIVE_END = '2026-09-10T22:00:00Z'  # September 11 06:00 BJT; September 10 was already sent by legacy.


def event_report_id(event_time):
    return report_id(stamp(window_for(event_time)['end']) + timedelta(days=1))


def project_report(snapshot, *, as_of, generated_at, revision=1):
    """Pure projection. Arrival and supersession never create a second economic execution."""
    result = copy.deepcopy(snapshot)
    start, end, known_at = stamp(result['window']['start']), stamp(result['window']['end']), stamp(as_of)
    if result['report_id'] != report_id(end) or start != end-timedelta(days=1):
        raise ValueError('WINDOW_ID_MISMATCH')
    if not end <= known_at <= stamp(generated_at) or known_at > stamp(snapshot['source_observed_at']):
        raise ValueError('INVALID_KNOWLEDGE_CUTOFF')
    latest = {}
    for event in sorted(result.pop('events'), key=lambda e: (stamp(e['received_at']), e['commit_seq'])):
        if max(stamp(event['received_at']), stamp(event['committed_at'])) > known_at:
            continue
        previous = latest.get(event['event_id'])
        event = copy.deepcopy(event)
        event['target_report_id'] = event_report_id(event['event_time'])
        event['late'] = max(stamp(event['received_at']), stamp(event['committed_at'])) >= stamp(window_for(stamp(event['event_time'])+timedelta(days=1))['end'])
        if previous and previous['payload_sha256'] != event['payload_sha256']:
            event['correction_of_payload_sha256'] = previous['payload_sha256']
        latest[event['event_id']] = event
    changes, corrections = [], []
    for event in latest.values():
        occurred = stamp(event['event_time'])
        if start <= occurred < end:
            changes.append(event)
        elif occurred < start and start <= max(stamp(event['received_at']), stamp(event['committed_at'])) < end:
            corrections.append(event)
    changes.sort(key=lambda e: (e['event_time'], e['event_id']))
    result.update(schema_version=SCHEMA, scheduled_at=iso(end), as_of=iso(known_at),
                  generated_at=iso(generated_at), sent_at=None, revision=revision,
                  changes=changes, corrections=corrections,
                  revision_kind='INITIAL_AS_KNOWN_AT_SEAL' if known_at == end else 'LATE_CORRECTION',
                  status='PARTIAL',
                  implementation_gaps=['FORMAL_ACCEPTED_AT_NOT_INTEGRATED', 'COMPARABLE_TRENDS_NOT_INTEGRATED',
                                       'OTHER_RESEARCH_SCOPES_NOT_AUTHORIZED', 'NEXT_GOVERNANCE_RECEIPT_NOT_BOUND'],
                  notification_required=False)
    extension = None
    if snapshot.get('operating_input', {}).get('schema') == 'operating_dimensions_input_v1':
        from reporting_dimensions import build_dimensions, when
        extension = build_dimensions(snapshot, as_of=known_at)
        result['coverage_complete'] = extension['retrospective']['1d']['economic_coverage_complete']
        result['gaps'] = [g for g in result['gaps'] if when(g.get('received_at')) is None or
                         max(stamp(g['received_at']), when(g.get('committed_at')) or stamp(g['received_at'])) <= known_at]
    complete = result['coverage_complete']
    if 'coverage_catalog' in result:
        result['coverage_catalog']['selected_canonical_complete']=complete
    metrics = {}
    for name, kind in [('economic_runs', 'research_run'), ('engineering_failures', 'engineering_failure'),
                       ('discovery_tasks', 'discovery_task'), ('readonly_attestations', 'readonly_attestation'),
                       ('control_attempts_without_result', 'control_attempt_without_result')]:
        selected = [e for e in changes if e['kind'] == kind]
        metrics[name] = {'value': len(selected) if complete else None, 'observed_count': len(selected),
                         'numerator': len(selected) if complete else None, 'denominator': None,
                         'definition': ('unique_task_claim_result_canonical_terminal_metadata_not_economic'
                                        if kind in {'discovery_task', 'readonly_attestation'}
                                        else 'unique_task_claim_expired_without_result_execution_unknown'
                                        if name == 'control_attempts_without_result'
                                        else 'unique_task_claim_run_by_actual_termination'),
                         'window': result['window'], 'evidence_level': 'CANONICAL_RECEIVED_NOT_ACCEPTED',
                         'scope': result.get('coverage_scope','BOUND_CANONICAL_ONLY_NOT_ALL_MISSION'),
                         'source_identity': result['source_identity'], 'baseline': UNKNOWN}
    metrics['independently_accepted'] = {'value': None, 'reason': 'ACCEPTED_AT_SOURCE_NOT_INTEGRATED'}
    metrics['account_profit_usdt'] = {'value': None, 'reason': 'NO_ACCOUNT_TRADE_SOURCE'}
    metrics['trends'] = {k: UNKNOWN for k in ['previous_period', '7d', '30d']}
    result['metrics'] = metrics
    canonical = snapshot.get('source_watermarks', {}).get('canonical', {})
    failure = {k: canonical.get(k) for k in ('path', 'status', 'reason', 'failure_reason',
        'failure_stage', 'error_class', 'sqlite_errorname', 'read_budget', 'read_elapsed_ms')}
    result['reporting_health'] = {
        'schema': 'reporting_source_health_v1', 'source_identity': snapshot['source_identity'],
        'canonical': failure,
        'first_blocker': ('REPORT_CANONICAL_SOURCE_UNAVAILABLE' if canonical.get('status') != 'READ'
                          else 'REPORT_SOURCE_COVERAGE_INCOMPLETE' if not complete else None),
        'scope': 'REPORT_SOURCE_ONLY_NOT_GLOBAL_RESEARCH_OR_BUDGET_STATE',
        'global_first_blocker': UNKNOWN, 'global_first_blocker_reason': 'CURRENT_GOVERNANCE_AND_EXECUTION_RECEIPT_JOIN_NOT_BOUND',
        'owner': 'EXISTING_DAILY_REPORT_PRODUCER',
        'next_action': 'NEXT_NATURAL_0600_SEAL_THEN_0605_DELIVERY_AND_09_21_EVOLUTION_RECHECK',
        'sealed_history_policy': 'PRESERVE_OLD_SEALS_AND_APPEND_ONLY_APPLICABLE_CORRECTIONS',
    }
    if extension is not None:
        result.pop('operating_input', None)
        result['seven_dimensions'] = extension
        result['metrics']['trends'] = {'previous_period': 'seven_dimensions.dimensions',
            '7d': 'seven_dimensions.retrospective.7d', '30d': 'seven_dimensions.retrospective.30d'}
        result['implementation_gaps'].remove('COMPARABLE_TRENDS_NOT_INTEGRATED')
        result['implementation_gaps'] += ['SCOPED_SUBMETRIC_GAPS_EXPLICIT_IN_SEVEN_DIMENSIONS']
    from reporting_evidence import project
    result['owner_evidence'] = project(result, result.pop('owner_evidence_input', None))
    from reporting_evidence import project_bindings as project_sources
    result['report_source_context'] = project_sources(result,result.pop('report_source_input',
        {'status':'FIELD_NOT_CONNECTED','records':[],'reads':{},'full_mission_coverage_complete':False}))
    result['owner_operating_summary'] = owner_operating_summary(result)
    return result


def _text(value, limit=180):
    return str(value if value is not None else UNKNOWN).replace('\n', ' ').replace('\r', ' ').replace('|', '/')[:limit]


def _result_dispositions():
    """Source-bound per-result disposition annotations for display; display-only."""
    path = Path('/opt/quant-fabric/04_reports/development_result_dispositions.json')
    try:
        raw = path.read_bytes()
        if len(raw) > 65536:
            return {}
        data = json.loads(raw)
        if isinstance(data, dict) and data.get('schema') == 'development_result_dispositions_v1' and isinstance(data.get('entries'), dict):
            return {str(k): v for k, v in data['entries'].items() if isinstance(v, dict)}
    except (OSError, ValueError, TypeError):
        pass
    return {}


def _disposition_lines(disp, task_id, text):
    row = disp.get(str(task_id)) if task_id else None
    if not row or not row.get('note'):
        return []
    return [f"  · 处置（有源）：{text(row.get('note'), 170)}"]


def _blocker_lines(supply, text):
    """Source-bound cause / unlock / receiver for an active WAIT blocker."""
    b = supply.get('blocker') or {}
    if not b:
        return []
    lines = [f"- 已知原因（有源）：{text(b.get('cause'), 150)}。"]
    if b.get('unlock_conditions'):
        lines.append('- 解除条件：' + text('；'.join(map(str, b['unlock_conditions'])), 170) + '。')
    if b.get('receiver'):
        lines.append('- 接收：' + text(b.get('receiver'), 90) + '。')
    return lines


def _pause_lines(supply, text):
    pause = supply.get('pause') or {}
    if not pause:
        return []
    lines = [f"- 供给暂停（已知原因）：{text(pause.get('reason'), 120)}；恢复条件：{text('；'.join(map(str, pause.get('resume_condition') or [])), 120)}。"]
    advances = pause.get('advances') or []
    natural = [a for a in advances if a.get('mode') == 'scheduled_tick_natural']
    manual = [a for a in advances if a.get('mode') == 'agent_manual_ingest']
    if advances:
        lines.append(f"- 推进分类（分列，不合并）：自然触发 {len(natural)}；Agent手动推进 {len(manual)}"
                     + (f"（{text('；'.join(str(a.get('task')) for a in manual), 90)}）" if manual else '') + '。')
        if pause.get('counts_dedupe'):
            lines.append(f"- 轮次口径（去重核对）：{text(pause.get('counts_dedupe'), 80)}。")
    return lines


def owner_operating_summary(report):
    """Evidence levels and scoped blockers, not a new control-plane decision."""
    state = report.get('current_state') or {}
    health = report.get('reporting_health') or {}
    programs = state.get('programs') or []
    current = False
    try:
        age = (stamp(state['observed_at'])-stamp(state['programs_source_at'])).total_seconds()
        current = 0 <= age <= 1800
    except (KeyError, ValueError, TypeError):
        age = None
    active = state.get('active_tasks')
    supply = state.get('research_supply') or {}
    blocking = [p for p in programs if p.get('status') not in
        (None, UNKNOWN, 'PROGRAM_COMPLETE', 'BUDGET_COMPLETE', 'READY', 'WAIT_IN_FLIGHT')]
    if health.get('first_blocker'):
        barrier = {'scope': 'REPORT_SOURCE_ONLY', 'status': health['first_blocker'],
                   'reason': health.get('canonical', {}).get('failure_reason') or
                             health.get('canonical', {}).get('reason') or UNKNOWN,
                   'next_consumer': health.get('owner') or UNKNOWN}
    elif supply.get('freshness') == 'FRESH' and supply.get('status') not in (None, UNKNOWN):
        barrier = {'scope': 'RESEARCH_DEVELOPMENT_SUPPLY_NOT_GLOBAL', 'status': supply['status'],
                   'reason': supply.get('reason') or UNKNOWN,
                   'next_consumer': supply.get('next_consumer') or UNKNOWN,
                   'task_id': supply.get('task_id'), 'reopen_if': supply.get('reopen_if', []),
                   'standing_recheck': supply.get('standing_recheck', {})}
    elif current and blocking:
        barrier = {'scope': 'REGISTERED_PROGRAM_NOT_GLOBAL', 'status': blocking[0]['status'],
                   'program_id': blocking[0].get('program_id'),
                   'reason': blocking[0].get('reason') or blocking[0].get('error') or UNKNOWN,
                   'next_consumer': blocking[0].get('next_consumer') or UNKNOWN}
    elif active:
        barrier = {'scope': 'BOUND_ACTIVE_TASK', 'status': active[0].get('status'),
                   'task_id': active[0].get('task_id'), 'reason': 'AWAIT_EXISTING_TASK_RECEIPT',
                   'next_consumer': active[0].get('target_node') or UNKNOWN}
    else:
        barrier = {'scope': 'NEXT_RESEARCH_ADMISSION', 'status': UNKNOWN,
                   'reason': 'NEW_SUPPLY_ADMISSION_RECEIPT_NOT_BOUND' if current else 'PROGRAM_SOURCE_STALE_OR_UNAVAILABLE',
                   'next_consumer': programs[0].get('next_consumer', UNKNOWN) if current and programs else UNKNOWN}
    return {'schema': 'owner_operating_summary_v1',
        'real_account_orders': {'value': None, 'reason': 'NO_ACCOUNT_ORDER_SOURCE'},
        'realized_account_net_usdt': {'value': None, 'reason': 'NO_ACCOUNT_TRADE_SOURCE'},
        'research_level': 'EXPOSED_DEVELOPMENT_NOT_INDEPENDENT_OOS_OR_LIVE',
        'first_observed_barrier': barrier, 'global_first_barrier': UNKNOWN,
        'consumer_execution_proven': False, 'program_source_age_seconds': age,
        'research_supply': supply,
        'owner_action': UNKNOWN, 'owner_action_reason': 'NO_BOUND_RESERVED_DECISION_RECORD'}


def _front_metric(report, name):
    return ((report.get('seven_dimensions') or {}).get('retrospective', {})
            .get('1d', {}).get('metrics', {}).get(name) or {})


def _front_time(value):
    try:
        if type(value) in (int, float):
            return iso(datetime.fromtimestamp(value, timezone.utc))
        return iso(stamp(value))
    except (ValueError, TypeError, OverflowError, OSError, AttributeError):
        return UNKNOWN


def _owner_first_screen(report):
    from reporting_front import first_screen, render_first_screen
    view = first_screen(report, owner_operating_summary(report))
    if 'owner_first_screen' in report and report['owner_first_screen'] != view:
        raise ValueError('OWNER_FIRST_SCREEN_JSON_DRIFT')
    return render_first_screen(view)


def _generation_source_files(collector):
    import reporting_snapshot
    import reporting_dimensions
    import reporting_evidence
    import reporting_front
    source_module = sys.modules.get(getattr(collector, '__module__', ''))
    files = {name: Path(module.__file__) for name, module in (
        ('generator', sys.modules[__name__]), ('snapshot', reporting_snapshot),
        ('dimensions', reporting_dimensions), ('evidence', reporting_evidence),
        ('front', reporting_front))}
    if source_module is None or not getattr(source_module, '__file__', None):
        raise ValueError('COLLECTOR_SOURCE_NOT_BOUND')
    files['collector'] = Path(source_module.__file__)
    return files


def _owner_first_screen_details(report):
    owner_layer = "owner_evidence" in report
    """Same sealed JSON for both layouts; no new collection, authority or counts."""
    summary = owner_operating_summary(report)
    state = report.get('current_state') or {}
    barrier = summary['first_observed_barrier']
    supply = summary.get('research_supply') or {}
    ext = report.get('seven_dimensions') or {}
    cutoff = _front_time(report.get('as_of'))
    runs = report.get('metrics', {}).get('economic_runs', {})
    lines = ['', '## 经营首屏', '### 经济结果与实盘',
        f"- G1 经济等级：开发经济执行 {_text(runs.get('value'), 20)}（观察 {_text(runs.get('observed_count'), 20)}）；封口知识截止 {cutoff}。",
        '- 实盘缺口：真实账户下单／已实现净收益 UNKNOWN（缺订单/成交账本）；独立OOS／前向模拟 UNKNOWN（缺分级验证源）。开发结果不自动晋级。']
    selected = [e for e in report.get('changes', []) if e.get('kind') == 'research_run']
    for event in selected[-2:]:
        economic = event.get('economic') or {}
        lines.append(f"- {_text(event.get('identity', {}).get('task_id'), 76)} [{_text(event.get('economic_level'), 28)}]："
                     f"{_text(economic.get('trades'), 12)}笔；成本后 {_text(economic.get('net_usdt'), 32)} USDT／压力后 {_text(economic.get('stress_net_usdt'), 32)}；非账户收益。"
                     f"发生 {_front_time(event.get('event_time'))}／入库 {_front_time(event.get('committed_at'))}。")
    lines.append(f"- 本窗结果 {len(selected)}条（最多列2条）；旧窗补正 {len(report.get('corrections', []))}条分列。负结果是负证据，不是赚钱改善；可比变化见七维。")
    lines.append('### 改法采用与后效')
    from reporting_evidence import field_status, UNKNOWN_LABELS, summary_lines
    adopted = _front_metric(report, 'lessons_adopted_and_regression_verified')
    if owner_layer:
        adoption_status = field_status(report, 'lessons_adopted_and_regression_verified', 'owner_evidence')
        lines.append(f"- G2 采用＋回归 {_text(adopted.get('value'), 16)}［{UNKNOWN_LABELS.get(adoption_status, adoption_status)}］；后效仍需采用→未调优后续结果关联，原件阶段事实分列。")
    else:
        lines.append(f"- G2 改法采用＋回归 {_text(adopted.get('value'), 16)}；后效 UNKNOWN（缺新任务采用→未调优后续结果关联）；采用事实时点 UNKNOWN。"
                     f"缺源 {_text(adopted.get('reason') or 'ADOPTION_RESULT_JOIN_NOT_BOUND', 72)}；评价截止 {cutoff}，不以写心得代证。")
    # A projection's refreshed envelope is not a field-level program fact clock.
    lines.append('### 当前阻塞与后继')
    status, reason = barrier['status'], barrier['reason']
    if barrier['scope'] == 'REGISTERED_PROGRAM_NOT_GLOBAL':
        status, reason = UNKNOWN, 'PROGRAM_FIELD_FACT_TIME_NOT_BOUND'
    barrier_at = ((report.get('source_watermarks') or {}).get('canonical') or {}).get('source_observed_at') if barrier['scope'] == 'REPORT_SOURCE_ONLY' else (
        supply.get('generated_at') if barrier['scope'] == 'RESEARCH_DEVELOPMENT_SUPPLY_NOT_GLOBAL' else state.get('observed_at'))
    lines.append(f"- 首阻塞投影 [{_text(barrier['scope'], 48)}]：{_text(status, 58)}；{_text(reason, 90)}。投影时点 {_front_time(barrier_at)}；状态事实时点 UNKNOWN；全局首因未证。")
    if barrier['scope'] in ('REGISTERED_PROGRAM_NOT_GLOBAL', 'NEXT_RESEARCH_ADMISSION'):
        lines.append(f"- 计划包生成 {_front_time(state.get('programs_source_at'))}；程序字段事实时点 UNKNOWN（合同未携带）；外层刷新不重证旧状态、阻塞或接收者。")
    task_id = barrier.get('task_id')
    received = []
    for task in state.get('active_tasks') or []:
        at = _front_time(task.get('status_at'))
        if (task_id and task.get('task_id') == task_id and task.get('status') in ('claimed', 'running')
                and at != UNKNOWN and _front_time(state.get('observed_at')) != UNKNOWN
                and stamp(at) <= stamp(state['observed_at'])):
            received.append(task)
    receipt = received[0] if received else None
    actual = (f"{_text(receipt.get('target_node'), 40)}／{_text(receipt.get('status'), 16)}／{_front_time(receipt.get('status_at'))}"
              if receipt else 'UNKNOWN（缺同任务领取/执行回执及事实时点）')
    lines.append(f"- 下一接收者（计划指向）：{_text(barrier['next_consumer'], 140)}；实际接收 {actual}。名称、心跳、ACK不代证领取。")
    lines.append('### Jev与模型成本')
    cost = ext.get('cost_observation') or {}
    pricing = cost.get('projection') or {}
    lines.append(f"- Jev UNKNOWN（合同未绑定价值评价及分母）；模型 {_text(pricing.get('window_days'), 8)}日滚动计数估计 {_text(pricing.get('estimated_cost_cny_derived'), 20)} CNY，"
                 f"源 {_front_time(pricing.get('generated_at'))}；非实付/本窗成本。归因完成 {_text(pricing.get('value_attributed_sessions'), 12)}／待归因 {_text(pricing.get('value_attribution_pending'), 12)}，不代证价值。")
    lines.append('### 资源与本人动作')
    capacity = ext.get('capacity_observation') or {}
    latest = capacity.get('latest') or {}
    lines.append(f"- 资源样本 {_front_time(latest.get('at'))}：可用 {_text(latest.get('available_bytes'), 20)}B／恢复底线 {_text(latest.get('recovery_floor_bytes'), 20)}B／inode {_text(latest.get('free_inodes'), 12)}；"
                 f"样本占用净变化 {_text(capacity.get('whole_mount_net_change'), 20)}B，非清理净回收/封口累计。")
    if owner_layer:
        lines += summary_lines(report, _text)
        lines.append('- 动作记录不代Owner必要决定；日报不新增预算/授权。')
    else:
        lines.append('- Owner必要动作 UNKNOWN（缺保留决定及动作台账、事实时点）；不能写成“无需处理”，日报不新增预算/授权。')
    lines.append('### 知识覆盖与接受')
    if owner_layer:
        lines.append('- 知识字段覆盖不代全Mission保全/同内容云端及Mac镜像验收。')
    else:
        lines.append('- 知识覆盖 UNKNOWN（缺本轮应存清单分母、同内容云端读回及Mac镜像关联、事实时点）；发布链可用或旧读回不代证本轮全覆盖。')
    accepted = _front_metric(report, 'registry_recorded_acceptance')
    registry = (report.get('source_watermarks') or {}).get('acceptance_registry') or {}
    lines.append(f"- Registry按同交付身份＋验收证据去重 {_text(accepted.get('value'), 16)}（登记事件口径）；源末条 {_front_time(registry.get('last_recorded_at'))}。"
                 + ('登记非新增独验；accepted_at须独立原字段，ACK不相加。' if owner_layer else
                  '最终接受/accepted_at UNKNOWN（缺正式接受时点关联）；ACK分列不相加，登记数非新增独验。'))
    registry_rows = (ext.get('registry_observation') or {}).get('records') or []
    if owner_layer and registry_rows:
        row = registry_rows[-1]
        lines.append(f"- 登记原件 {_text(row.get('manifest_path'), 56)}；reviewed_at {_front_time(row.get('reviewed_at'))}，非accepted_at；证据SHA {_text(row.get('acceptance_evidence_sha256'), 16)}，本轮未重验签名。")
    return lines


def _separations_md(report):
    """Additive rendering of the in-window execution separation. Never edits the counters."""
    sep = report.get('separations') or {}
    if sep.get('status') != 'READ':
        return ['', '## 执行范围与分离（增量投影）', f"- 状态：{_text(sep.get('status'))}；原因：{_text(sep.get('reason') or 'UNKNOWN')}。"]
    buckets = sep.get('buckets') or {}
    order = ['development_declared', 'development_undeclared', 'research_run_non_economic', 'operations', 'other_unclassified']
    label = {'development_declared': '声明开发集（计入头条口径）', 'development_undeclared': '未声明开发形状执行（不计入头条口径）',
             'research_run_non_economic': '研究运行（非经济）', 'operations': '运营/自检执行', 'other_unclassified': '未分类执行'}
    taken = '、'.join(f"{label[k]} {buckets[k]}" for k in order if buckets.get(k))
    lines = ['', '## 执行范围与分离（增量投影，不改头条计数）',
             f"- 按桶：{taken or '无'}；待分类/口径复核 {sep.get('needs_acceptance_count', 0)} 项（非正式验收待办，不累加）。",
             "- 覆盖范围：仅声明开发集＋绑定发现＋只读元数据＋本分离块；其余明示 UNKNOWN。",
             "- 排除原因：未声明开发形状＝不在声明集内；研究运行＝非经济；运营/自检＝非经济。"]
    for it in (sep.get('items') or [])[:2]:
        lines.append(f"- [{it['bucket']}] {it['task_id'][:66]} · {it['task_type']} · {it['terminal_status']} · {str(it['finished_at'])[:19]}Z")
    return lines


def _summary_five(report):
    """Compact five-element summary index. New lead, no new metric definitions."""
    sep = report.get('separations') or {}
    if sep.get('status') != 'READ':
        return []
    m = report.get('metrics') or {}
    b = sep.get('buckets') or {}
    n = sum(int(v) for v in b.values())
    runs = (m.get('economic_runs') or {}).get('value')
    return ['', '## 本期汇总（五要素）',
        f"- 经济证据（本窗）：声明口径经济执行 {_text(runs)}；全项目已知工作 {n} 项（未声明开发形状 {b.get('development_undeclared',0)}／研究运行 {b.get('research_run_non_economic',0)}／运营自检 {b.get('operations',0)}／未分类 {b.get('other_unclassified',0)}）。",
        f"- 有效研究与改进：研究运行 {b.get('research_run_non_economic',0)} 次（非经济）；工程/机制改进随台账，本窗不改经济口径。",
        f"- 运行密度（本窗；非“今日”）：工蜂终态执行 {n} 件；窗内未逐任务计量时长（UNKNOWN），不得记为等待。",
        "- 回归·成本·人工：回归 UNKNOWN（无绑定回归台账）；成本见“封口后容量观测”计数估计；人工动作见“当前阻塞与接续”。",
        "- 下一行动：见“当前阻塞与接续”。本段为汇总索引，不新增口径。"]


def _publication_status_line():
    """R69C: Google knowledge-publication status for the daily; defensive, never raises."""
    try:
        cs = json.loads(Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/knowledge/native-publication/consumer-state.json').read_bytes())
        issued = json.loads(Path('/opt/quant-fabric/04_reports/knowledge_publication_20260916/publication-state.json').read_bytes()).get('token_lifecycle', {}).get('issued_at')
        if issued:
            age = (time.time() - datetime.fromisoformat(issued.replace('Z', '+00:00')).timestamp()) / 86400.0
            agesrc = '自签发'
        else:
            tok = Path('/opt/quant-fabric/09_configs/hermes/google_token.json')
            age = (time.time() - tok.stat().st_mtime) / 86400.0
            agesrc = '按文件mtime'
        pend = Path('/opt/quant-fabric/04_reports/knowledge_publication_20260916/pending_inventory.json')
        if pend.exists():
            p = json.loads(pend.read_bytes())
            pt = f"{p.get('count')}件/{p.get('bytes')}B" + (f"/最老{p.get('oldest_age_days')}天" if p.get('oldest_age_days') is not None else "")
        else:
            pt = 'UNKNOWN（无队列结构）'
        return f"- Google 知识发布链：{_text(cs.get('status'),24)}／凭据龄（{agesrc}）{age:.1f}天／读回{_text(cs.get('readback_verified'),6)}／待传{pt}。"
    except Exception:
        return '- Google 知识发布链：UNKNOWN（源不可读）；不推断已同步。'


def _compact_operating_markdown(report):
    """Bounded semantic summary of the same snapshot, not a clipped channel body."""
    end = stamp(report['window']['end']).astimezone(BJT)
    start = stamp(report['window']['start']).astimezone(BJT)
    s = owner_operating_summary(report); barrier = s['first_observed_barrier']
    m = report['metrics']; state = report['current_state']
    ext = report.get('seven_dimensions') or {}
    text = lambda v, n=90: _text(v, n)
    lines = [f'# 截至{end:%Y年%m月%d日}06:00的过去24小时',
        f'北京时间 [{start:%m-%d %H:%M}, {end:%m-%d %H:%M})。',
        f"报告 `{text(report['report_id'],60)}`／修订{text(report['revision'],10)}／来源{text(report['source_identity'],16)}",
        '经营摘要；暂停/阻塞详情截短标记…，完整事件、原因、条件、分母与哈希见同源JSON；统计口径不变。']
    lines += _owner_first_screen(report)
    lines += ['## 七维经营简表（本期／基线／变化）']
    from reporting_dimensions import groups
    dimensions = ext.get('dimensions',[])[:7]
    paired = any('paired_development_receipts' in (d.get('metrics') or {}) for d in dimensions)
    for dimension, group in zip(dimensions, groups(paired)):
        coverage=dimension.get('coverage') or {}; metrics=dimension.get('metrics') or {}
        # Preserve declared semantic priority across sorted JSON serialization.
        order = [key for key in group if key in metrics] + sorted(set(metrics)-set(group))
        ordered = [(key, metrics[key]) for key in order]
        known=[(k,v) for k,v in ordered if isinstance(v,dict) and v.get('value') is not None]
        if known:
            key,value=known[0]
            fact=f"{text(key,42)}={text(value.get('value'),20)}/{text(value.get('baseline'),20)}/{text(value.get('absolute_change'),20)}"
        else:
            reasons=[v.get('reason') for _,v in ordered if isinstance(v,dict) and v.get('reason')]
            fact='UNKNOWN：'+text(reasons[0] if reasons else 'SOURCE_NOT_BOUND',70)
        coverage_label = '已知字段/应有字段' if 'owner_evidence' in report else '已知'
        lines.append(f"- {text(dimension.get('name'),12)}：{text(coverage.get('known'),4)}/{text(coverage.get('total'),4)}{coverage_label}，{text(dimension.get('direction'),8)}；{fact}")
    if not ext.get('dimensions'):
        lines.append('- 七维 UNKNOWN：SEVEN_DIMENSION_SOURCE_NOT_BOUND。')
    lines += ['- 方向仅适用已知可比分项，非总评分。',
        '## 当前阻塞与接续',
        f"- 当前观测{text(state.get('observed_at'),32)}，非封口累计。"]
    supply=s.get('research_supply') or {}; recheck=supply.get('standing_recheck') or {}
    lines.append(f"- 供给 {text(supply.get('status'),50)}／{text(supply.get('freshness'),12)}；重查 {text(recheck.get('status'),45)}，{text(recheck.get('schedule'),40)}。")
    if supply.get('reopen_if'):
        lines.append('- 重开条件：'+text('; '.join(map(str,supply['reopen_if'])),120)+'；全量见JSON。')
    # These are display excerpts only; the sealed JSON and control rules remain intact.
    def detail(value, limit=90):
        limit = min(limit, 64)
        excerpt = text(value, limit + 1)
        return excerpt[:limit - 1] + '…' if len(excerpt) > limit else excerpt
    lines += _pause_lines(supply, detail)
    lines += _blocker_lines(supply, detail)
    active=state.get('active_tasks')
    lines.append('- 当前绑定任务：'+('UNKNOWN，缺源。' if active is None else
        f'{len(active)}项；非全局机会数。'))
    lines += ['## 执行与证据']
    sep=report.get('separations') or {}
    if sep.get('status')=='READ':
        lines.append('- 执行分桶：'+text(json.dumps(sep.get('buckets',{}),ensure_ascii=False,sort_keys=True),200)+
            f"；非终态回执 {text(sep.get('nonterminal_receipt_count',0),10)}，不计经济终态。")
    else:
        lines.append('- 执行分离 UNKNOWN：'+text(sep.get('reason'),100))
    capacity=ext.get('capacity_observation') or {}; latest=capacity.get('latest') or {}
    if ext.get('batch_capacity') is not None:
        lines.append('- 历史冻结清理仅列同源JSON/详情，非今日成果或本窗累计。')
    lines += [f"- 声明Canonical桶覆盖={text(report.get('coverage_complete'),8)}；全Mission覆盖未证；桶外失败/执行UNKNOWN。计划源{text(state.get('programs_source_at'),32)}，不以报告时间刷新旧证据。",
        f"- 完整入口：`04_reports/operating_daily/{text(report['report_id'],60)}/current.json`。Root {text(report['identities']['root']['version'],12)}；{text(report['schema_version'],30)}。"]
    result='\n'.join(lines)+'\n'
    if len(result)>3900:
        raise ValueError('BOUNDED_REPORT_SUMMARY_EXCEEDS_REVIEWED_LIMIT')
    return result


def render_markdown(report):
    # Use the persisted JSON representation before either rendering or mode selection.
    report = json.loads(json_bytes(report))
    end = stamp(report['window']['end']).astimezone(BJT)
    start = stamp(report['window']['start']).astimezone(BJT)
    runs = report['metrics']['economic_runs']
    failures = report['metrics']['engineering_failures']
    attempts = report['metrics']['control_attempts_without_result']
    lines = [f"# 截至{end:%Y年%m月%d日}今日06:00的过去24小时", '',
             f"北京时间 [{start:%m月%d日 %H:%M}, {end:%m月%d日 %H:%M})。",
             f"报告 `{report['report_id']}` · 修订 {report['revision']} · "
             f"来源身份 `{report['source_identity'][:16]}`", '',
             '## 本期实际变化',
             f"- 经济执行：{_text(runs['value'])}；工程失败：{_text(failures['value'])}。"
             f"当前可核实记录分别为 {runs['observed_count']}、{failures['observed_count']}。",
             f"- 已领取后过期且无结果的控制尝试：{_text(attempts['value'])}。"
             "该口径表示执行状态 UNKNOWN，不计经济执行，也不冒充已证明的工程终态。"]
    for event in report['changes'][:8]:
        if event['kind'] != 'research_run':
            continue
        scope, economic = event['scope'], event['economic']
        at = stamp(event['event_time']).astimezone(BJT)
        late = '（晚到补正）' if event.get('late') or event.get('correction_of_payload_sha256') else ''
        lines.append(f"- {_text(scope['research_program'])}：{at:%m-%d %H:%M:%S} 完成，"
                     f"{_text(economic['trades'])} 笔；成本后 {_text(economic['net_usdt'])} USDT，"
                     f"压力后 {_text(economic['stress_net_usdt'])} USDT{late}。开发证据，未代证独立验收。")
    for event in report['changes']:
        if event['kind'] in {'discovery_task', 'readonly_attestation'}:
            label = 'Discovery' if event['kind'] == 'discovery_task' else '只读认证'
            lines.append(f"- {label} {_text(event['identity']['task_id'])}："
                         f"任务 {_text(event.get('status'))}，结果 {_text(event.get('result_status'))}；"
                         "非经济证据，任务完成不代证认证通过或独立验收。")
        if event['kind'] != 'control_attempt_without_result':
            continue
        at = stamp(event['event_time']).astimezone(BJT)
        lines.append(f"- {_text(event['identity']['task_id'])}：{at:%m-%d %H:%M:%S} 结算为领取后无结果；"
                     "控制传输失败有证，Worker引擎是否启动仍 UNKNOWN，未自动重试。")
    if len(report['changes']) > 8:
        lines.append('- 其余事件见同源 JSON，不在摘要重复铺开。')
    lines += ['- 以上是历史样本上的研究结果，不是本期实盘收益。独立接受与实盘收益：UNKNOWN。',
              f"- 旧窗口补正 {len(report['corrections'])} 项，不计入本期新经济执行。", '',
              '## 当前阻塞与接续']
    state = report['current_state']
    lines.append(f"- 当前状态另行观测于 {_text(state['observed_at'])}，不混入上述累计。")
    health = state.get('owner_delivery_failures') or {}
    counts = health.get('counts') if health.get('counts_complete') else health.get('counts_lower_bound')
    if isinstance(counts, dict):
        prefix = '' if health.get('counts_complete') else '至少'
        lines.append(f"- 保留的通知回执异常：{prefix}失败 {_text(counts.get('failed'))}、结果未知 {_text(counts.get('unknown'))}；"
                     '旧失败不会因最新 job 静默而消失，未知发送不盲重发。')
        if counts.get('unresolved_total', 0):
            lines.append('- 待核对的执行 ID、原始哈希/文档候选引用见 JSON 当前状态；文档候选不等于送达回执。')
    else:
        lines.append('- 保留的通知失败/未知回执：UNKNOWN（可选只读源未齐）；不阻断主报。')
    programs = state.get('programs', [])
    budget_done = sum(p.get('status') == 'BUDGET_COMPLETE' for p in programs)
    lines.append(f'- 已观察到 {budget_done} 个计划预算结清；不推成所有研究预算耗尽。下一计划按实际 Admission/执行回执判定。'
                 if budget_done else '- 本报告未绑定下一计划的预算与裁定；UNKNOWN不是未授权结论。')
    active = state.get('active_tasks')
    if active is None:
        lines.append('- 实际任务接收/执行：UNKNOWN，当前源未齐。')
    elif not active:
        lines.append('- 本 Mission 已绑定开发/Discovery/只读任务范围内未见待执行或执行中任务；其他范围 UNKNOWN，不据此推断工蜂故障，也不推断全局无机会。'
                     if 'discovery_tasks' in report['metrics'] else
                     '- 本 Mission 开发任务范围内未见待执行或执行中任务；其他范围 UNKNOWN，不据此推断工蜂故障。')
    else:
        names = {'pending': '已登记，待领取', 'claimed': '已领取', 'running': '执行中'}
        for task in active[:3]:
            proven = task.get('status_at') not in [None, UNKNOWN]
            label = names.get(task.get('status'), UNKNOWN) if proven else '状态回执缺失'
            lines.append(f"- {_text(task['task_id'])}：{label}，回执 {_text(task.get('status_at'))}。")
    lines += ['- 独立验收缺口：尚未绑定 accepted_at 与正式验收证据；通知 ACK 不等于 Acceptance。',
              '- Owner决定：UNKNOWN；本报告不新增预算、任务或交易授权。'] + _separations_md(report) + ['', '## 数据与证据']
    if report['gaps'] or not report['coverage_complete']:
        lines.append('- 源覆盖不完整；缺失项保持 UNKNOWN，不以新生成时间刷新旧证据。')
    lines.append(f"- 计划状态源时点：{_text(state.get('programs_source_at'))}。")
    lines.append('- 无人值守云端发布能力：UNKNOWN；当前会话上传不代证 Hub 后台授权。')
    lines.append(f"- Root {_text(report['identities']['root']['version'])}；报告 schema {_text(report['schema_version'])}。"
                 '研究计划、Worker 和引擎版本分别记录，不代表 Root 升降级。')
    lines.append(f"- 完整入口：`04_reports/operating_daily/{report['report_id']}/current.json`；"
                 'JSON 保存源水位、事件身份、历史样本期、迟到补正与缺口。')
    lines[5:5] = _summary_five(report)
    if 'seven_dimensions' in report:
        from reporting_dimensions import render_dimensions
        lines.insert(5, render_dimensions(report))
    lines[5:5] = _owner_first_screen(report)
    md = '\n'.join(lines)+'\n'
    if len(md) > 3900:
        md = _compact_operating_markdown(report)
    return md


def atomic_write(path, raw):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name('.'+path.name+'.'+uuid.uuid4().hex)
    try:
        with temp.open('xb') as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        temp.unlink(missing_ok=True)


@contextlib.contextmanager
def locked(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('a+b') as stream:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            yield
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def directory(root, end):
    return Path(root)/'04_reports/operating_daily'/report_id(end)


def seal(folder, end, now):
    path = folder/'seal.json'
    expected = {'report_id': report_id(end), 'window': window_for(end), 'scheduled_at': iso(end)}
    if path.exists():
        value = json.loads(path.read_bytes())
        if any(value.get(k) != v for k, v in expected.items()):
            raise ValueError('IMMUTABLE_SEAL_CONFLICT')
        return value
    value = dict(expected, sealed_at=iso(now), schedule_lag_seconds=(stamp(now)-stamp(end)).total_seconds(),
                 authority='DERIVED_REPORT_ID_NOT_CANONICAL', immutable=True)
    atomic_write(path, json_bytes(value))
    return value


_KNOWN_LEGACY_FRONT_SOURCE = '"""Same-JSON owner summary and collection provenance; no collection or authority."""\nimport copy\nimport hashlib\nfrom pathlib import Path\nfrom reporting_snapshot import UNKNOWN, digest, iso, stamp\n\n\ndef source_files(files):\n    result = {}\n    for name, supplied in sorted(files.items()):\n        path = Path(supplied).resolve(strict=True)\n        if not path.is_file() or path.suffix != \'.py\' or path.stat().st_size > 1024 * 1024:\n            raise ValueError(\'GENERATION_SOURCE_FILE_BOUND\')\n        raw = path.read_bytes()\n        result[name] = {\'path\': str(path), \'size_bytes\': len(raw),\n                        \'sha256\': hashlib.sha256(raw).hexdigest()}\n    return result\n\n\ndef generation_binding(snapshot, before, after, *, completed_at, clock):\n    if before != after or not before or \'generator\' not in before or \'collector\' not in before:\n        raise ValueError(\'GENERATION_CODE_DRIFT_OR_MISSING\')\n    sources = snapshot.get(\'source_watermarks\')\n    if not isinstance(sources, dict) or digest(sources) != snapshot.get(\'source_identity\'):\n        raise ValueError(\'GENERATION_WATERMARK_IDENTITY\')\n    completed = stamp(completed_at)\n    if completed < stamp(snapshot[\'source_observed_at\']):\n        raise ValueError(\'COLLECTION_COMPLETION_BEFORE_OBSERVATION\')\n    reads = {name: {\'status\': source.get(\'status\', UNKNOWN),\n                   \'successful_read_completed_at\': iso(completed) if source.get(\'status\') == \'READ\' else None,\n                   \'original_watermark\': copy.deepcopy(source)}\n             for name, source in sources.items() if isinstance(source, dict)}\n    return {\'schema\': \'quant-fabric/report-generation-provenance/1\',\n        \'code_sources\': copy.deepcopy(before), \'source_identity\': snapshot[\'source_identity\'],\n        \'collection_returned_at\': iso(completed), \'clock\': clock,\n        \'source_reads\': reads,\n        \'semantics\': \'READ_RETURN_CONFIRMED_BY_COLLECTOR_NOT_NEW_FACT_OR_ACCEPTANCE\',\n        \'runtime_qualification\': \'NOT_ESTABLISHED_BY_SOURCE_FILE_HASHES\'}\n\n\ndef text(value, limit=80):\n    return str(UNKNOWN if value is None else value).replace(\'\\n\', \' \').replace(\'\\r\', \' \').replace(\'|\', \'/\')[:limit]\n\n\ndef human_bytes(value):\n    if type(value) is not int:\n        return UNKNOWN\n    for factor, unit in ((1024**3, \'GiB\'), (1024**2, \'MiB\'), (1024, \'KiB\')):\n        if abs(value) >= factor:\n            return f\'{value / factor:.2f} {unit}（{value}B）\'\n    return f\'{value} B\'\n\n\ndef clock(value):\n    try:\n        return iso(stamp(value))\n    except (ValueError, TypeError, AttributeError, OverflowError, OSError):\n        return UNKNOWN\n\n\ndef first_screen(report, summary):\n    metrics = report.get(\'metrics\') or {}\n    state = report.get(\'current_state\') or {}\n    ext = report.get(\'seven_dimensions\') or {}\n    one_day = (ext.get(\'retrospective\') or {}).get(\'1d\') or {}\n    adoption = (one_day.get(\'metrics\') or {}).get(\'lessons_adopted_and_regression_verified\') or {}\n    barrier = copy.deepcopy(summary[\'first_observed_barrier\'])\n    if barrier.get(\'scope\') == \'REGISTERED_PROGRAM_NOT_GLOBAL\':\n        barrier.update(status=UNKNOWN, reason=\'PROGRAM_FIELD_FACT_TIME_NOT_BOUND\')\n    barrier.update(owner=barrier.get(\'next_consumer\') or UNKNOWN,\n                   next_action=\'核同任务接收及当前适用治理原件；不自动放行\',\n                   status_fact_at=UNKNOWN)\n    handoff = None\n    for task in state.get(\'active_tasks\') or []:\n        at, observed = clock(task.get(\'status_at\')), clock(state.get(\'observed_at\'))\n        if (barrier.get(\'task_id\') and task.get(\'task_id\') == barrier[\'task_id\']\n                and task.get(\'status\') in (\'claimed\', \'running\') and task.get(\'target_node\')\n                and at != UNKNOWN and observed != UNKNOWN and stamp(at) <= stamp(observed)):\n            handoff = copy.deepcopy(task)\n            break\n    pricing = (ext.get(\'cost_observation\') or {}).get(\'projection\') or {}\n    capacity = ext.get(\'capacity_observation\') or {}\n    latest = capacity.get(\'latest\') or {}\n    watermarks = report.get(\'source_watermarks\') or {}\n    provenance = report.get(\'generation_provenance\') or {}\n    sep = report.get(\'separations\') or {}\n    evidence = report.get(\'owner_evidence\') or {}\n    # Preserve all original evidence facts and their scopes; an index is not a paid bill or grant.\n    actions = [copy.deepcopy(f) for f in evidence.get(\'facts\', []) if f.get(\'category\') == \'owner_action\']\n    costs = [copy.deepcopy(f) for f in evidence.get(\'facts\', []) if f.get(\'category\') == \'actual_api_cost\']\n    g1 = {\'id\': \'G1\', \'economic_runs\': copy.deepcopy(metrics.get(\'economic_runs\') or {}),\n          \'engineering_failures\': copy.deepcopy(metrics.get(\'engineering_failures\') or {}),\n          \'scope\': \'BOUND_DECLARED_DEVELOPMENT_NOT_ALL_MISSION\',\n          \'other_work\': copy.deepcopy(sep.get(\'buckets\')) if sep.get(\'status\') == \'READ\' else None,\n          \'real_account_net_usdt\': None, \'independent_oos\': UNKNOWN}\n    g1[\'display\'] = (\'G1 研究/经济：声明开发执行 \'+text(g1[\'economic_runs\'].get(\'value\'), 16)+\n        \'、工程失败 \'+text(g1[\'engineering_failures\'].get(\'value\'), 16)+\n        \'；实盘/OOS UNKNOWN。运营/未分类分列，覆盖不代表全项目。\')\n    g2 = {\'id\': \'G2\', \'adoption_and_regression\': copy.deepcopy(adoption),\n          \'aftereffect\': UNKNOWN, \'reason\': \'ADOPTION_TO_UNTUNED_FOLLOWON_RESULT_NOT_BOUND\'}\n    g2[\'display\'] = (\'G2 改进：采用＋回归 \'+text(adoption.get(\'value\'), 16)+\n        \'；后效 UNKNOWN（缺未调优后续结果关联）。负结果不等于赚钱改善。\')\n    o1 = {\'id\': \'O1\', \'planned_consumer\': barrier.get(\'next_consumer\') or UNKNOWN,\n          \'observed_handoff\': handoff, \'scope\': \'CURRENT_BOUND_TASK_RECEIPT_NOT_CLOSED_WINDOW_TOTAL\'}\n    o1[\'display\'] = (\'O1 接棒：计划 \'+text(o1[\'planned_consumer\'], 40)+\'；原回执 \'+\n        (text(handoff.get(\'status\'), 16)+\'/\'+text(handoff.get(\'target_node\'), 30)+\'/\'+clock(handoff.get(\'status_at\'))\n         if handoff else \'UNKNOWN（无同任务领取/执行回执）\')+\'；ACK/名称不代执行。\')\n    blockers = {\'id\': \'BLOCKERS\', \'items\': [barrier], \'global_first_cause\': UNKNOWN}\n    blockers[\'display\'] = (\'阻塞≤3：\'+text(barrier.get(\'status\'), 50)+\' [\'+text(barrier.get(\'scope\'), 48)+\n        \']；负责 \'+text(barrier[\'owner\'], 40)+\'；下一步核原治理及接收回执。全局首因 UNKNOWN。\')\n    resource = {\'id\': \'COST_RESOURCE_OWNER\', \'estimated_cost\': copy.deepcopy(pricing),\n        \'actual_cost_facts\': costs, \'actual_paid_cny\': None, \'jev\': UNKNOWN,\n        \'available_bytes\': latest.get(\'available_bytes\'), \'recovery_floor_bytes\': latest.get(\'recovery_floor_bytes\'),\n        \'resource_observed_at\': latest.get(\'at\'), \'owner_action_facts\': actions,\n        \'owner_required_decision\': UNKNOWN, \'resource_grant\': UNKNOWN}\n    resource[\'display\'] = (\'费用/资源/Owner：\'+text(pricing.get(\'window_days\'), 8)+\'日估计 \'+\n        text(pricing.get(\'estimated_cost_cny_derived\'), 22)+\' CNY（非本窗/实付）；实付/Jev UNKNOWN。可用 \'+\n        human_bytes(resource[\'available_bytes\'])+\'；恢复底线 \'+human_bytes(resource[\'recovery_floor_bytes\'])+\n        \'；Owner必要决定 UNKNOWN，原件动作见JSON；不新增授权。\')\n    return {\'schema\': \'quant-fabric/owner-first-screen/1\', \'report_id\': report[\'report_id\'],\n        \'revision\': report[\'revision\'], \'source_identity\': report[\'source_identity\'],\n        \'as_of\': report[\'as_of\'], \'items\': [g1, g2, o1, blockers, resource],\n        \'collection\': {\'completed_at\': provenance.get(\'collection_returned_at\'),\n            \'generator_sha256\': (provenance.get(\'code_sources\') or {}).get(\'generator\', {}).get(\'sha256\'),\n            \'canonical_last_recorded_at\': ((watermarks.get(\'canonical\') or {}).get(\'watermark\') or {}).get(\'created_at\'),\n            \'registry_last_recorded_at\': (watermarks.get(\'acceptance_registry\') or {}).get(\'last_recorded_at\'),\n            \'collection_capability\': \'SCOPED_SOURCE_READS_ONLY_NOT_BUSINESS_EXECUTION\'}}\n\n\ndef render_first_screen(view):\n    if [item.get(\'id\') for item in view[\'items\']] != [\'G1\', \'G2\', \'O1\', \'BLOCKERS\', \'COST_RESOURCE_OWNER\']:\n        raise ValueError(\'FIVE_ITEM_SUMMARY_SHAPE\')\n    collection = view[\'collection\']\n    note = (\'采集返回 \'+clock(collection.get(\'completed_at\'))+\'；Canonical末条 \'+\n        clock(collection.get(\'canonical_last_recorded_at\'))+\'；Registry末条 \'+\n        clock(collection.get(\'registry_last_recorded_at\'))+\'；生成器 \'+\n        text(collection.get(\'generator_sha256\'), 16)+\'。读时点不刷新事实，哈希不代运行资格。\')\n    return [\'\', \'## 经营首屏（同源五项）\', note] + [\'- \'+item[\'display\'] for item in view[\'items\']]\n'
_LEGACY_SOURCE_PINS = {
    'generator': ('eb3ffc603441dddc12bbda69dc806d6540605e5a556821f56476b92b1649daf7',91934),
    'snapshot': ('e327ddf7393f6fa33c2d1562aa5acc9b999567be961f822c578c1c60ffba2c24',69037),
    'collector': ('e327ddf7393f6fa33c2d1562aa5acc9b999567be961f822c578c1c60ffba2c24',69037),
    'dimensions': ('c34ba68901ba097ca1dcc0226fab2bb37677d458521ef9d7c02aff7f1e2c79c1',41637),
    'evidence': ('3ba5d041d40b392892072dde75dec1cc71028bd89a767e0465f720c69d853fa6',15597),
    'front': ('ebf535f8a4ae9344c81511aa4817a6555a85f76b313ad0486fe55a114d7ffe76',8687),
}


def _known_legacy_front(report):
    """Exact known R9 structure/code semantics, still requiring delivery custody.

    Does not execute supplied source paths. The literal is fixed original pure
    front code; current source-context semantics cannot become historical here.
    """
    try:
        if (report.get('schema_version')!='operating_snapshot_v3'
                or type(report.get('revision')) is not int
                or any(k in report for k in ('report_source_context','report_source_input','source_bindings'))):
            return False
        front=report.get('owner_first_screen');provenance=report.get('generation_provenance')
        if (type(front) is not dict or set(front)!={'schema','report_id','revision','source_identity','as_of','items','collection'}
                or type(front['revision']) is not int
                or type(front['collection']) is not dict or set(front['collection'])!={'completed_at','generator_sha256',
                    'canonical_last_recorded_at','registry_last_recorded_at','collection_capability'}
                or type(front['items']) is not list or len(front['items'])!=5
                or type(provenance) is not dict
                or provenance.get('schema')!='quant-fabric/report-generation-provenance/1'
                or provenance.get('source_identity')!=report.get('source_identity')):
            return False
        sources=provenance.get('code_sources')
        if type(sources) is not dict or set(sources)!=set(_LEGACY_SOURCE_PINS):return False
        for role,(sha,size) in _LEGACY_SOURCE_PINS.items():
            row=sources[role]
            if (type(row) is not dict or set(row)!={'path','sha256','size_bytes'}
                    or row['sha256']!=sha or type(row['size_bytes']) is not int or row['size_bytes']!=size):
                return False
        original=_KNOWN_LEGACY_FRONT_SOURCE.encode()
        if _sha(original)!='ebf535f8a4ae9344c81511aa4817a6555a85f76b313ad0486fe55a114d7ffe76':
            return False
        namespace={'__name__':'_qf_known_legacy_front_r9'}
        exec(compile(original,'<fixed-legacy-front-r9>','exec'),namespace)
        # JSON identity must distinguish bool/int/float, including nested values.
        return json_bytes(front)==json_bytes(namespace['first_screen'](report,owner_operating_summary(report)))
    except (ValueError,KeyError,TypeError,AttributeError,OverflowError):
        return False


def read_ready(folder, end):
    """Reject stale date, partial publication, changed bytes and newly-touched old cache."""
    try:
        pointer = json.loads((folder/'current.json').read_bytes())
        if pointer['report_id'] != report_id(end):
            return None
        contents = {}
        for kind in ['json', 'md']:
            item = pointer[kind]
            relative = Path(item['path'])
            if relative.is_absolute() or '..' in relative.parts or len(relative.parts) != 2 or relative.parts[0] != 'revisions':
                return None
            raw = (folder/relative).read_bytes()
            if hashlib.sha256(raw).hexdigest() != item['sha256']:
                return None
            contents[kind] = raw
        report = json.loads(contents['json'])
        if report['report_id'] != report_id(end) or report['window'] != window_for(end) or report['schema_version'] not in (SCHEMA, 'operating_snapshot_v2'):
            return None
        sealed = json.loads((folder/'seal.json').read_bytes())
        if report.get('seal') != sealed or sealed.get('report_id') != report_id(end) or sealed.get('window') != window_for(end):
            return None
        if (pointer.get('source_identity') != report['source_identity']
                or type(report.get('revision')) is not int or not 1 <= report['revision'] <= 9999
                or any(pointer[k]['path'] != f"revisions/{report['revision']:04d}.{k}" for k in ('json', 'md'))):
            return None
        # Even an exact renderer does not authenticate a delivery identity.
        # MAIN may refer to an earlier revision; bind it to its own frozen pair.
        if (folder/'delivery.json').exists() and not _main_delivery_bound(folder, report, end):
            return None
        correction = folder/'revision_delivery'/f"{report['revision']:04d}"
        if any((correction/name).exists() for name in ('intent.json', 'terminal.json')):
            if not _correction_delivery_bound(folder, report, contents, end):
                return None
        try:
            renderer_matches = contents['md'].decode() == render_markdown(report)
        except ValueError as exc:
            # Historical front algorithms share schema /1. An exact stored pair
            # may require its already validated MAIN/correction custody rather
            # than today's renderer. Generation still enforces the front guard.
            if str(exc) != 'OWNER_FIRST_SCREEN_JSON_DRIFT':
                raise
            if not _known_legacy_front(report):
                return None
            renderer_matches = False
        if not renderer_matches:
            # Historical renderers may change. Only an already-bound original
            # delivery pair may replace today's renderer as historical custody.
            # Custody sources: (a) the MAIN delivery.json natural delivery, or
            # (b) the correction-delivery record for this exact revision
            # (revision_delivery/<rev>/, produced by the Hub correction flow).
            bound = False
            try:
                delivered = json.loads((folder/'delivery.json').read_bytes())
                artifact = delivered.get('artifact') or {}
                bound = not (
                    delivered.get('report_id') != report_id(end) or delivered.get('revision') != report['revision']
                    or delivered.get('job_id') != JOB_ID
                    or artifact.get('json_sha256') != _sha(contents['json'])
                    or artifact.get('md_sha256') != _sha(contents['md'])
                    or artifact.get('seal_sha256') != _sha((folder/'seal.json').read_bytes())
                    or delivered.get('message_sha256') != _sha(contents['md'])
                    or (folder/'delivery_message.md').read_bytes() != contents['md'])
            except (OSError, ValueError, KeyError, TypeError):
                bound = False
            if not bound:
                bound = _correction_delivery_bound(folder, report, contents, end)
            if not bound:
                return None
        return report, contents['md'], pointer
    except (OSError, ValueError, KeyError, TypeError):
        return None



def _main_delivery_bound(folder, current, end):
    """Validate identity of an existing MAIN receipt, without claiming delivery.

    A newer current correction need not equal the MAIN revision/source. The
    immutable MAIN receipt must instead match its own stored revision exactly.
    """
    try:
        delivered = json.loads(_safe_file(folder/'delivery.json'))
        if type(delivered) is not dict:
            return False
        rev = delivered.get('revision')
        if (delivered.get('kind') != 'MAIN' or delivered.get('report_id') != report_id(end)
                or delivered.get('job_id') != JOB_ID or delivered.get('window') != window_for(end)
                or type(rev) is not int or not 1 <= rev <= current['revision']):
            return False
        data = _safe_file(folder/'revisions'/f'{rev:04d}.json')
        body = _safe_file(folder/'revisions'/f'{rev:04d}.md')
        report = json.loads(data)
        sealed_raw = _safe_file(folder/'seal.json')
        if (report.get('report_id') != report_id(end) or type(report.get('revision')) is not int
                or report['revision'] != rev or report.get('window') != window_for(end)
                or report.get('seal') != json.loads(sealed_raw)
                or not _hash_value(report.get('source_identity'))
                or delivered.get('source_identity') != report['source_identity']):
            return False
        artifact = delivered.get('artifact')
        if type(artifact) is not dict:
            return False
        if (artifact.get('json_sha256') != _sha(data) or artifact.get('md_sha256') != _sha(body)
                or artifact.get('seal_sha256') != _sha(sealed_raw)
                or delivered.get('message_sha256') != _sha(body)):
            return False
        message = folder/'delivery_message.md'
        if message.exists() and _safe_file(message) != body:
            return False
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False

def _correction_delivery_bound(folder, report, contents, end):
    """A bound correction-delivery record for this exact revision may serve as
    historical renderer custody. Same guarantees: the delivered message bytes
    equal the stored md (terminal + intent + message.md), and the revision's
    provider receipt (if present) references those exact bytes."""
    try:
        record_dir = folder/'revision_delivery'/f"{int(report['revision']):04d}"
        request = json.loads(_safe_file(record_dir/'request.json'))
        validated, body = _validate_request(folder, end, request)
        if (type(request.get('revision')) is not int or request['revision'] != report['revision']
                or validated != report or body != contents['md']
                or request.get('json_sha256') != _sha(contents['json'])):
            return False
        intent, terminal = _correction_state(record_dir, request)
        if (intent is None or terminal is None
                or terminal.get('status') not in ('SENT', 'ALREADY_DELIVERED_BY_MAIN')
                or intent.get('report_id') != report_id(end)
                or type(intent.get('revision')) is not int or intent['revision'] != report['revision']
                or terminal.get('report_id') != report_id(end)
                or type(terminal.get('revision')) is not int or terminal['revision'] != report['revision']
                or terminal.get('message_sha256') != _sha(contents['md'])):
            return False
        return True
    except (OSError, ValueError, KeyError, TypeError):
        return False


def closed_fact_identity(report):
    """Exclude observation/current-state churn from automatic historical revisions."""
    facts = {'window': report['window'], **{
        key: sorted(report[key], key=lambda event: event['event_id'])
        for key in ['changes', 'corrections']}}
    if 'seven_dimensions' in report:
        facts['retrospective'] = {name: {
            'metrics': {k: {field: m.get(field) for field in ('value', 'observed', 'numerator', 'denominator', 'reason', 'scope')}
                for k, m in period['metrics'].items()}, 'economic_results': period['economic_results'],
            'coverage_complete': period['coverage_complete'], 'economic_coverage_complete': period['economic_coverage_complete']}
            for name, period in report['seven_dimensions']['retrospective'].items() if period}
    if 'owner_evidence' in report:
        # Business facts form an unordered set. Empty/disconnected observations
        # must retain the legacy digest, and read/provenance churn is not a fact.
        closed = [{key: f[key] for key in ('id', 'category', 'scope', 'event_at',
                                          'status', 'value', 'unit') if key in f and (key != 'unit' or f[key] is not None)}
            for f in report['owner_evidence'].get('facts', [])
            if f.get('period') in ('CLOSED_WINDOW_SOURCE_REPORTED_FACT', 'HISTORICAL_SEPARATE_NOT_NEW_WINDOW_FACT')
            and f.get('status') in ('SOURCE_REPORTED', 'NO_OBSERVED_OCCURRENCE_IN_BOUND_SCOPE')]
        if closed:
            facts['source_reported_closed_facts'] = sorted(closed, key=json_bytes)
    closed=[{k:r.get(k) for k in ('id','kind','scope','event_at','value')}
            for r in report.get('report_source_context',{}).get('records',[])
            if r.get('period')=='CLOSED_WINDOW_SOURCE_REPORTED_FACT' and r.get('value') is not None]
    if closed:facts['bound_machine_source_facts']=sorted(closed,key=json_bytes)
    return digest(facts)


def generate(root, *, end=None, now=None, revise=False, collector=collect_snapshot, output=None,
             if_changed=False, existing_only=False, publish_compat=True, evidence_index=None, source_bindings=None):
    real_clock = now is None
    now = stamp(now or datetime.now(timezone.utc))
    end = stamp(end or window_for(now)['end'])
    if now < end:
        raise ValueError('CANNOT_SEAL_FUTURE')
    folder = directory(root, end)
    with locked(folder/'generation.lock'):
        ready = read_ready(folder, end)
        if ready is None:
            pointer_present = os.path.lexists(folder/'current.json')
            revisions = folder/'revisions'
            prior_revision = (os.path.lexists(revisions) and
                (not revisions.is_dir() or revisions.is_symlink() or any(revisions.iterdir())))
            prior_delivery = any(os.path.lexists(folder/name) for name in
                ('delivery.json', 'delivery_message.md', 'revision_delivery'))
            if pointer_present or prior_revision or prior_delivery:
                raise ValueError('EXISTING_REPORT_IDENTITY_NOT_READY')
        if existing_only and ready is None:
            raise ValueError('PREVIOUS_REPORT_NOT_READY')
        sealed = seal(folder, end, now)
        if ready and not revise:
            return ready[0]
        from reporting_front import source_files, generation_binding, first_screen
        generation_files = _generation_source_files(collector)
        before = source_files(generation_files)
        inputs={k:v for k,v in (('evidence_index',evidence_index),('source_bindings',source_bindings)) if v is not None}
        snapshot = collector(root, window_end=end, observed_at=now,**inputs)
        collection_completed = datetime.now(timezone.utc) if real_clock else now
        after = source_files(generation_files)
        generation = generation_binding(snapshot, before, after,
            completed_at=iso(collection_completed), clock='UTC_REAL' if real_clock else 'EXPLICIT_OFFLINE_CLOCK')
        if if_changed and snapshot.get('source_watermarks', {}).get('canonical', {}).get('status') != 'READ':
            raise ValueError('PREVIOUS_WINDOW_SOURCE_UNKNOWN')
        if if_changed and ready and snapshot['source_watermarks']['canonical'].get('authorized_task_ids') != ready[0].get(
                'source_watermarks', {}).get('canonical', {}).get('authorized_task_ids'):
            raise ValueError('PREVIOUS_WINDOW_SCOPE_CHANGED')
        # A delayed initial run reconstructs facts known at the logical seal, not at its new mtime.
        as_of = now if revise else end
        revision = max([int(p.stem) for p in (folder/'revisions').glob('*.json') if p.stem.isdigit()] or [0])+1
        generated_at = datetime.now(timezone.utc) if real_clock else now
        report = project_report(snapshot, as_of=as_of, generated_at=generated_at, revision=revision)
        report['generation_provenance'] = generation
        report['owner_first_screen'] = first_screen(report, owner_operating_summary(report))
        if if_changed and ready and closed_fact_identity(report) == closed_fact_identity(ready[0]):
            return ready[0]
        if if_changed:
            report['revision_trigger'] = 'EXISTING_NEXT_0600_GENERATOR'
        report['seal'] = sealed
        report['delivery_migration'] = {'first_active_window_end': iso(FIRST_ACTIVE_END),
                                        'mode': 'SHADOW_LEGACY_WINDOW' if end < stamp(FIRST_ACTIVE_END) else 'ACTIVE_WINDOW',
                                        'legacy_receipt_imported': False}
        if ready:
            report['supersedes_revision'] = ready[0]['revision']
        markdown = render_markdown(report).encode()
        raw = json_bytes(report)
        pointer = {'report_id': report['report_id'], 'source_identity': report['source_identity']}
        for kind, content in [('json', raw), ('md', markdown)]:
            relative = f'revisions/{revision:04d}.{kind}'
            atomic_write(folder/relative, content)
            pointer[kind] = {'path': relative, 'sha256': hashlib.sha256(content).hexdigest()}
        # Queue before moving the pointer: a publication crash cannot hide a
        # completed material revision from the existing delivery owner.
        if ready and closed_fact_identity(report) != closed_fact_identity(ready[0]):
            with locked(folder/'delivery.lock'):
                _queue_correction(folder, end, report, markdown, raw, ready[0],
                                  trigger='MATERIAL_FACT_CORRECTION', now=generated_at)
        atomic_write(folder/'current.json', json_bytes(pointer))
        legacy = Path(output) if output else Path(root)/'04_reports'/f'daily_report_{end.astimezone(BJT):%Y%m%d}.md'
        if publish_compat and end >= stamp(FIRST_ACTIVE_END):
            atomic_write(legacy, markdown)
        return report


def revise_previous_window(root, *, current_end, now=None, collector=collect_snapshot, evidence_index=None, source_bindings=None):
    """One existing previous report, one bounded read, no send and no recursive catch-up."""
    previous_end = stamp(current_end)-timedelta(days=1)
    receipt = {'registry_role': 'HISTORICAL_ATTACHMENT', 'consumer': 'EXISTING_DAILY_GENERATOR_ENTRYPOINT',
               'current_report_id': report_id(current_end), 'target_report_id': report_id(previous_end),
               'observed_at': iso(now or datetime.now(timezone.utc)), 'status': UNKNOWN,
               'scope': 'IMMEDIATELY_PREVIOUS_EXISTING_WINDOW_EVENT_FACTS_ONLY', 'qq_sent': False,
               'older_windows': 'EXPLICIT_REVISE_ONLY', 'natural_schedule_proven': False}
    try:
        if read_ready(directory(root, previous_end), previous_end) is None:
            receipt.update(status='NOT_READY', reason='NO_COMPLETE_PREVIOUS_PAIR_NO_NEW_REPORT_CREATED')
        else:
            revised = generate(root, end=previous_end, now=now, revise=True, collector=collector,
                               if_changed=True, existing_only=True, publish_compat=False,
                               evidence_index=evidence_index,source_bindings=source_bindings)
            receipt.update(status='CHECKED', revision=revised['revision'],
                           closed_fact_sha256=closed_fact_identity(revised), source_identity=revised['source_identity'])
    except Exception:
        receipt.update(status=UNKNOWN, reason='PREVIOUS_WINDOW_LOCK_SOURCE_OR_PUBLICATION_UNAVAILABLE')
    try:
        atomic_write(directory(root, current_end)/'previous_window_revision.json', json_bytes(receipt))
    except OSError:
        print('Previous-window revision check receipt unavailable; current report remains published.', file=sys.stderr)
    return receipt


CORRECTION_SCHEMA = 'operating_report_revision_delivery_v1'
CORRECTION_ENTRY_LIMIT = 64
CORRECTION_BYTE_LIMIT = 2*1024*1024


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


def _hash_value(value):
    return isinstance(value, str) and len(value) == 64 and all(c in '0123456789abcdef' for c in value)


def _safe_file(path):
    path = Path(path)
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('CORRECTION_SYMLINK')
    with path.open('rb') as handle:
        raw = handle.read(CORRECTION_BYTE_LIMIT+1)
    if len(raw) > CORRECTION_BYTE_LIMIT:
        raise ValueError('CORRECTION_BYTE_LIMIT')
    return raw


def _immutable(path, raw):
    """Publish complete bytes exclusively; both content and directory are durable."""
    path = Path(path)
    if len(raw) > CORRECTION_BYTE_LIMIT or any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('CORRECTION_PATH_OR_SIZE')
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if _safe_file(path) != raw:
            raise ValueError('CORRECTION_IMMUTABLE_CONFLICT')
        return
    temp = path.with_name('.'+path.name+'.'+uuid.uuid4().hex)
    try:
        with temp.open('xb') as handle:
            handle.write(raw); handle.flush(); os.fsync(handle.fileno())
        try:
            os.link(temp, path)
        except FileExistsError:
            if _safe_file(path) != raw:
                raise ValueError('CORRECTION_IMMUTABLE_CONFLICT')
        fd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        temp.unlink(missing_ok=True)


def _revision(folder, end, revision):
    if type(revision) is not int or not 2 <= revision <= 9999:
        raise ValueError('CORRECTION_REVISION_REQUIRED')
    raw = _safe_file(folder/'revisions'/f'{revision:04d}.json')
    body = _safe_file(folder/'revisions'/f'{revision:04d}.md')
    report = json.loads(raw)
    sealed_raw = _safe_file(folder/'seal.json')
    sealed = json.loads(sealed_raw)
    if (report['report_id'] != report_id(end) or report['revision'] != revision
            or report['schema_version'] != SCHEMA or report['window'] != window_for(end)
            or report.get('seal') != sealed or sealed.get('report_id') != report_id(end)):
        raise ValueError('CORRECTION_REVISION_BINDING')
    return report, body, raw, sealed_raw


def _request_binding(request):
    return {k: request[k] for k in ('schema', 'report_id', 'revision', 'job_id',
        'json_sha256', 'message_sha256', 'seal_sha256', 'source_identity',
        'closed_fact_sha256', 'baseline_revision', 'baseline_closed_fact_sha256', 'baseline_json_sha256', 'trigger',
        'destination_identity', 'initial_delivery_sha256')}


def _correction_folder(folder, revision):
    if type(revision) is not int or not 2 <= revision <= 9999:
        raise ValueError('CORRECTION_REVISION_REQUIRED')
    return folder/'revision_delivery'/f'{revision:04d}'


def _validate_request(folder, end, request):
    revision = request['revision']
    report, body, raw, sealed_raw = _revision(folder, end, revision)
    baseline_revision = request['baseline_revision']
    if type(baseline_revision) is not int or not 1 <= baseline_revision < revision:
        raise ValueError('CORRECTION_BASELINE_REQUIRED')
    baseline_raw = _safe_file(folder/'revisions'/f'{baseline_revision:04d}.json')
    baseline = json.loads(baseline_raw)
    if (baseline.get('report_id') != report_id(end) or baseline.get('revision') != baseline_revision
            or request.get('baseline_json_sha256') != _sha(baseline_raw)
            or request.get('baseline_closed_fact_sha256') != closed_fact_identity(baseline)):
        raise ValueError('CORRECTION_BASELINE_BINDING')
    if (request.get('schema') != CORRECTION_SCHEMA or request.get('report_id') != report_id(end)
            or request.get('job_id') != JOB_ID or request.get('request_id') != digest(_request_binding(request))
            or request.get('json_sha256') != _sha(raw) or request.get('message_sha256') != _sha(body)
            or request.get('seal_sha256') != _sha(sealed_raw)
            or request.get('source_identity') != report['source_identity']
            or request.get('closed_fact_sha256') != closed_fact_identity(report)
            or request.get('trigger') not in ('MATERIAL_FACT_CORRECTION','EXPLICIT_READABILITY_CORRECTION')
            or request.get('destination_identity') is not None and not _hash_value(request['destination_identity'])):
        raise ValueError('CORRECTION_REQUEST_TAMPER_OR_BINDING')
    if request['trigger'] == 'MATERIAL_FACT_CORRECTION' and request['closed_fact_sha256'] == request['baseline_closed_fact_sha256']:
        raise ValueError('NON_MATERIAL_CORRECTION')
    if _safe_file(_correction_folder(folder,revision)/'message.md') != body:
        raise ValueError('CORRECTION_BODY_TAMPER')
    return report, body


def _queue_correction(folder, end, report, body, raw, baseline, *, trigger, now):
    revision = report['revision']
    target = _correction_folder(folder,revision)
    if (target/'request.json').exists():
        request = json.loads(_safe_file(target/'request.json'))
        _validate_request(folder,end,request)
        if request['message_sha256'] != _sha(body) or request['json_sha256'] != _sha(raw):
            raise ValueError('CORRECTION_REVISION_CONFLICT')
        return request
    main_raw = _safe_file(folder/'delivery.json') if (folder/'delivery.json').exists() else None
    main = json.loads(main_raw) if main_raw else {}
    destination = main.get('destination_identity') if main.get('status') == 'SENT' else None
    if destination is not None and not _hash_value(destination):
        raise ValueError('INITIAL_DESTINATION_UNBOUND')
    request = {'schema':CORRECTION_SCHEMA, 'report_id':report_id(end), 'revision':revision,
        'job_id':JOB_ID, 'json_sha256':_sha(raw), 'message_sha256':_sha(body),
        'seal_sha256':_sha(_safe_file(folder/'seal.json')), 'source_identity':report['source_identity'],
        'closed_fact_sha256':closed_fact_identity(report), 'baseline_revision':baseline['revision'],
        'baseline_json_sha256':_sha(_safe_file(folder/'revisions'/f"{baseline['revision']:04d}.json")),
        'baseline_closed_fact_sha256':closed_fact_identity(baseline), 'destination_identity':destination,
        'initial_delivery_sha256':_sha(main_raw) if destination else None,
        'trigger':trigger, 'requested_at':iso(now),
        'destination_policy':'SAME_RESERVED_JOB_AND_CONFIRMED_INITIAL_DESTINATION',
        'authority':'CORRECTION_REQUEST_NOT_SEND_OR_CHANNEL_RECEIPT'}
    request['request_id'] = digest(_request_binding(request))
    _immutable(target/'message.md',body)
    _immutable(target/'request.json',json_bytes(request))
    return request


def request_correction(root, *, end, revision, expected_md_sha256, now=None):
    """Explicit readability request for the current exact revision; never sends."""
    end = stamp(end); folder = directory(root,end)
    if not _hash_value(expected_md_sha256):
        raise ValueError('EXACT_CURRENT_MARKDOWN_SHA256_REQUIRED')
    with locked(folder/'generation.lock'), locked(folder/'delivery.lock'):
        ready = read_ready(folder,end)
        if ready is None or ready[0]['revision'] != revision or ready[2]['md']['sha256'] != expected_md_sha256:
            raise ValueError('CURRENT_REVISION_OR_HASH_MISMATCH')
        report,body,_ = ready
        baseline_revision = report.get('supersedes_revision',revision-1)
        if type(baseline_revision) is not int or not 1 <= baseline_revision < revision:
            raise ValueError('CORRECTION_BASELINE_REQUIRED')
        baseline = json.loads(_safe_file(folder/'revisions'/f'{baseline_revision:04d}.json'))
        if baseline['report_id'] != report_id(end):
            raise ValueError('CORRECTION_BASELINE_BINDING')
        return _queue_correction(folder,end,report,body,_safe_file(folder/'revisions'/f'{revision:04d}.json'),
            baseline,trigger='EXPLICIT_READABILITY_CORRECTION',now=now or datetime.now(timezone.utc))


def _confirmed(outcome):
    return (isinstance(outcome,dict) and outcome.get('success') is True and not outcome.get('skipped')
        and not outcome.get('error') and outcome.get('delivered') in (None,True)
        and outcome.get('verified') in (None,True) and not outcome.get('unverified')
        and str(outcome.get('status','')).upper() not in ('UNVERIFIED','PARTIAL','FAILED','UNKNOWN')
        and str(outcome.get('verification_status','')).upper() != 'UNVERIFIED'
        and isinstance(outcome.get('message_id'),str) and bool(outcome['message_id'].strip()))


def _provider_bound(outcome, intent):
    return (_confirmed(outcome) and all(outcome.get(k) == intent[k]
            for k in ('job_id','destination_identity','message_sha256')))


def _single_body_guard(raw, cleaned, registry_max):
    source = raw.decode('utf-8')
    if registry_max is not None and (type(registry_max) is not int or registry_max <= 0):
        raise ValueError('NATIVE_REGISTRY_LIMIT_INVALID')
    cap = min(4000, registry_max or 4000)
    if cleaned not in (source, source.strip()) or not cleaned.strip():
        raise ValueError('NATIVE_BODY_TRANSFORMATION_UNSUPPORTED')
    if len(cleaned) > cap:
        raise ValueError('FULL_BODY_EXCEEDS_NATIVE_CAP_NOT_TRUNCATED')
    return {'schema':'report_native_single_body_v1','source_sha256':_sha(raw),
        'source_bytes':len(raw),'source_characters':len(source),
        'payload_sha256':_sha(cleaned.encode()),'payload_bytes':len(cleaned.encode()),
        'payload_characters':len(cleaned),'registry_max_characters':registry_max,
        'effective_character_cap':cap,'normalization':'EXACT' if source == cleaned else 'OUTER_WHITESPACE_ONLY',
        'native_chunks':1,'http_request_count':'NOT_OBSERVED_NATIVE_ENDPOINT_FALLBACK',
        'recipient_read':UNKNOWN}


def _verify_single_body(message_path, intent, outcome):
    """A single native payload, never the last ID of an unobserved multipart send."""
    proof = outcome.get('full_content_proof') or {}
    raw = _safe_file(message_path)
    text = raw.decode() if proof.get('normalization') == 'EXACT' else raw.decode().strip()
    expected = _single_body_guard(raw,text,proof.get('registry_max_characters'))
    if (any(proof.get(k) != v for k,v in expected.items())
            or proof.get('native_payload_calls') != 1 or proof.get('provider_message_id') != outcome.get('message_id')
            or proof.get('destination_identity') != intent['destination_identity']
            or proof.get('source_sha256') != intent['message_sha256']):
        raise ValueError('NATIVE_SINGLE_BODY_RECEIPT_BINDING')
    return proof


def _native_report_child_impl(root, message_path, target, expected_binding, expected_closure):
    """Observe the installed CLI's one native payload; no replacement chunk loop."""
    import argparse as argument_parser
    import io
    root=Path(root); message_path=Path(message_path)
    raw=_safe_file(message_path); source=raw.decode('utf-8')
    intent_path=message_path.parent/('intent.json' if message_path.name == 'message.md' else 'delivery.json')
    owner=json.loads(_safe_file(intent_path))
    destination=digest({'platform':'qqbot','target':target})
    if owner.get('job_id') != JOB_ID or owner.get('message_sha256') != _sha(raw) or owner.get('destination_identity') != destination:
        raise ValueError('NATIVE_OWNER_INTENT_BINDING')
    _native_need(expected_binding == digest(_native_binding()) and expected_closure == digest(globals().get('_QF_REPORT_CLOSURE_IDENTITY',{})), 'CHILD_CUSTODY', 'PARENT_CHILD_SOURCE_BINDING')
    binding, bodies = _native_dependencies(root)
    with _report_pm_no_bootstrap('SDK_IMPORT'):
        symbols = _native_sender_symbols(binding, bodies)
    import tools.send_message_tool as tool
    cmd_send = symbols['cmd_send']
    original_route=tool._send_to_platform; original_chunks=tool._send_chunks
    captured={}; calls=[]
    async def route(platform,pconfig,chat_id,message,*args,**kwargs):
        name=platform.value if hasattr(platform,'value') else str(platform)
        if name != 'qqbot' or digest({'platform':'qqbot','target':'qqbot:'+str(chat_id)}) != destination or kwargs.get('media_files'):
            raise ValueError('NATIVE_DESTINATION_OR_MEDIA_DRIFT')
        captured.update(proof=_single_body_guard(raw,message,tool._platform_max_length(platform)),payload=message)
        return await original_route(platform,pconfig,chat_id,message,*args,**kwargs)
    async def observe_chunks(chunks,send_one):
        if not captured or chunks != [captured['payload']]:
            raise ValueError('NATIVE_MULTIPART_OR_CONTENT_DRIFT_NOT_SENT')
        async def observed_send(chunk,is_last):
            if calls or not is_last or chunk != captured['payload']:
                raise ValueError('NATIVE_SINGLE_CALL_REQUIRED')
            calls.append(True)
            return await send_one(chunk,is_last)
        return await original_chunks(chunks,observed_send)
    tool._send_to_platform=route; tool._send_chunks=observe_chunks
    output=io.StringIO(); exit_code=0; first_failure=None
    try:
        with contextlib.redirect_stdout(output):
            cmd_send(argument_parser.Namespace(to=target,message=None,file=str(message_path),
                     subject=None,json=True,quiet=False,list_targets=False))
    except SystemExit as exc:
        exit_code=exc.code
        if exit_code != 0:
            first_failure=_native_failure(ReportNativeFailure('NATIVE_CLI','ORIGINAL_CLI_NONZERO'))
    except Exception as exc:
        first_failure=_native_failure(exc,'NATIVE_CLI'); exit_code=1
    result={'success':False,'job_id':JOB_ID,'destination_identity':destination,'message_sha256':_sha(raw),
            'status':'UNKNOWN' if calls else 'BLOCKED_PRE_SEND','native_send_attempted':bool(calls)}
    if first_failure is not None:
        first_failure['native_send_attempted'] = bool(calls)
        result['native_failure'] = first_failure
    try:
        payload=json.loads(output.getvalue())
        if exit_code == 0 and _confirmed(payload) and len(calls)==1 and captured:
            result.update({k:payload.get(k) for k in ('success','message_id','delivered','verified','status','skipped',
                'unverified','verification_status')})
            result['full_content_proof']=dict(captured['proof'],native_payload_calls=1,
                provider_message_id=payload['message_id'],destination_identity=destination)
            _verify_single_body(message_path,owner,result)
            if _safe_file(message_path) != raw:
                raise ValueError('NATIVE_SOURCE_CHANGED')
    except Exception:
        result.update(success=False,status='UNKNOWN' if calls else 'BLOCKED_PRE_SEND')
        if first_failure is None:
            first_failure=_native_failure(ReportNativeFailure('NATIVE_CLI','NATIVE_RECEIPT_BINDING_FAILED'))
    if not result.get('success') and first_failure is None:
        first_failure=_native_failure(ReportNativeFailure('NATIVE_CLI',
            'ORIGINAL_CLI_NONZERO' if exit_code != 0 else 'NATIVE_RECEIPT_MISSING_OR_UNCONFIRMED'))
    if first_failure is not None:
        first_failure['native_send_attempted']=bool(calls)
        result['native_failure']=first_failure
    print(json.dumps(result))


def _native_report_child(root, message_path, target, expected_binding=None, expected_closure=None):
    try:
        return _native_report_child_impl(root, message_path, target, expected_binding, expected_closure)
    except Exception as exc:
        failure = _native_failure(exc, 'CHILD_PRE_SEND_OR_CUSTODY')
        failure['native_send_attempted'] = None
        print(json.dumps({'success': False, 'status': 'UNKNOWN',
                          'native_failure': failure, 'native_send_attempted': None}))


def _correction_state(target, request):
    request_sha = _sha(_safe_file(target/'request.json'))
    if not (target/'intent.json').exists():
        if (target/'terminal.json').exists() or (target/'provider-response.json').exists():
            raise ValueError('CORRECTION_ORPHAN_TERMINAL')
        return None, None
    intent_raw = _safe_file(target/'intent.json'); intent = json.loads(intent_raw)
    if (intent.get('request_id') != request['request_id'] or intent.get('request_sha256') != request_sha
            or intent.get('message_sha256') != request['message_sha256'] or intent.get('job_id') != JOB_ID
            or not _hash_value(intent.get('destination_identity'))):
        raise ValueError('CORRECTION_INTENT_TAMPER')
    if not (target/'terminal.json').exists():
        return intent, None
    terminal = json.loads(_safe_file(target/'terminal.json'))
    if (terminal.get('intent_sha256') != _sha(intent_raw) or terminal.get('request_id') != request['request_id']
            or terminal.get('status') not in ('SENT','UNKNOWN','ALREADY_DELIVERED_BY_MAIN')):
        raise ValueError('CORRECTION_TERMINAL_TAMPER')
    if terminal['status'] == 'SENT':
        provider_raw = _safe_file(target/'provider-response.json'); provider = json.loads(provider_raw)
        if terminal.get('provider_receipt_sha256') != _sha(provider_raw) or not _provider_bound(provider,intent):
            raise ValueError('CORRECTION_PROVIDER_RECEIPT_BINDING')
        _verify_single_body(target/'message.md',intent,provider)
    return intent,terminal


def _terminal(target, request, intent, status, now, **fields):
    value = {'schema':CORRECTION_SCHEMA,'request_id':request['request_id'],
        'report_id':request['report_id'],'revision':request['revision'],'status':status,
        'recorded_at':iso(now()),'intent_sha256':_sha(_safe_file(target/'intent.json')),
        'destination_identity':intent['destination_identity'],'message_sha256':request['message_sha256'],
        'automatic_retry_allowed':False,'recipient_read':UNKNOWN, **fields}
    _immutable(target/'terminal.json',json_bytes(value))
    return value


def _deliver_correction(folder, end, request, sender, now):
    """Caller owns the existing delivery.lock; every send uses its immutable body."""
    _,body = _validate_request(folder,end,request)
    target = _correction_folder(folder,request['revision'])
    intent,terminal = _correction_state(target,request)
    if terminal:
        return terminal
    if intent:
        return _terminal(target,request,intent,'UNKNOWN',now,
            reason='RESTART_AFTER_DURABLE_CORRECTION_INTENT_NO_BLIND_RETRY')
    main_raw = _safe_file(folder/'delivery.json') if (folder/'delivery.json').exists() else None
    main = json.loads(main_raw) if main_raw else {}
    if main.get('status') != 'SENT':
        return {'status':'BLOCKED_PRE_SEND','reason':'INITIAL_SEND_NOT_CONFIRMED','request_id':request['request_id']}
    try:
        sender.preflight(body)
    except Exception:
        return {'status':'BLOCKED_PRE_SEND','reason':'FULL_BODY_GUARD_NOT_SENT_OR_TRUNCATED','request_id':request['request_id']}
    destination = getattr(sender,'destination_identity',None)
    if (main.get('report_id') != report_id(end) or main.get('job_id') != JOB_ID
            or not _hash_value(destination) or main.get('destination_identity') != destination
            or request['destination_identity'] not in (None,destination)
            or request['initial_delivery_sha256'] not in (None,_sha(main_raw))
            or not _confirmed(main.get('transport_receipt'))
            or main.get('transport_receipt_sha256') != digest(main['transport_receipt'])
            or main.get('message_sha256') != _sha(_safe_file(folder/'delivery_message.md'))):
        raise ValueError('CORRECTION_INITIAL_RECEIPT_OR_DESTINATION_BINDING')
    intent = {'schema':CORRECTION_SCHEMA,'request_id':request['request_id'],
        'request_sha256':_sha(_safe_file(target/'request.json')), 'job_id':JOB_ID,
        'report_id':request['report_id'],'revision':request['revision'],
        'message_sha256':request['message_sha256'],'destination_identity':destination,
        'initial_delivery_sha256':_sha(main_raw),'attempted_at':iso(now()),
        'transport_deadline_seconds':30,'idempotency_key':digest({'request_id':request['request_id'],
            'destination_identity':destination,'job_id':JOB_ID}), 'status':'ATTEMPTING',
        'provider_idempotency_support':'UNKNOWN_LOCAL_INTENT_PREVENTS_REPLAY'}
    _immutable(target/'intent.json',json_bytes(intent))
    if main.get('message_sha256') == request['message_sha256']:
        return _terminal(target,request,intent,'ALREADY_DELIVERED_BY_MAIN',now,
            initial_delivery_sha256=_sha(main_raw),new_channel_send=False)
    try:
        outcome = sender(target/'message.md',30)
        _validate_request(folder,end,request)
        if _provider_bound(outcome,intent):
            _verify_single_body(target/'message.md',intent,outcome)
            provider = {k:outcome.get(k) for k in ('success','message_id','delivered','verified','status',
                'skipped','unverified','verification_status','job_id','destination_identity','message_sha256','full_content_proof')}
            provider_raw = json_bytes(provider)
            _immutable(target/'provider-response.json',provider_raw)
            return _terminal(target,request,intent,'SENT',now,sent_at=iso(now()),
                provider_receipt_sha256=_sha(provider_raw),
                evidence_level='BOUND_NATIVE_PROVIDER_SEND_RESPONSE_NOT_RECIPIENT_READ')
        reason = 'NO_BOUND_CONFIRMED_PROVIDER_RECEIPT'
    except Exception:
        reason = 'TRANSPORT_OR_POST_SEND_CUSTODY_UNCERTAIN_NO_BLIND_RETRY'
    return _terminal(target,request,intent,'UNKNOWN',now,reason=reason)


def deliver_corrections(root, *, sender, now=lambda:datetime.now(timezone.utc), requested=None):
    """At most one pending revision in each of current and immediately previous ID."""
    current_end = stamp(window_for(now())['end'])
    outputs = []
    for end in (current_end,current_end-timedelta(days=1)):
        if end < stamp(FIRST_ACTIVE_END):
            continue
        folder = directory(root,end)
        queue = folder/'revision_delivery'
        if not queue.exists():
            continue
        try:
            with locked(folder/'delivery.lock'):
                revisions = []
                with os.scandir(queue) as entries:
                    for index,entry in enumerate(entries):
                        if index >= CORRECTION_ENTRY_LIMIT:
                            raise ValueError('CORRECTION_QUEUE_BOUND')
                        if entry.is_symlink() or not entry.is_dir(follow_symlinks=False) or not entry.name.isdigit() or len(entry.name) != 4:
                            raise ValueError('CORRECTION_QUEUE_ENTRY')
                        revisions.append(int(entry.name))
                for revision in sorted(revisions):
                    target = _correction_folder(folder,revision)
                    # A crash before request publication has no send authority.
                    if not (target/'request.json').exists():
                        continue
                    request = json.loads(_safe_file(target/'request.json'))
                    if request['revision'] != revision:
                        raise ValueError('CORRECTION_QUEUE_REVISION_BINDING')
                    if requested and request.get('request_id') != requested:
                        continue
                    _validate_request(folder,end,request)
                    _,terminal = _correction_state(target,request)
                    if terminal:
                        if requested:
                            outputs.append(terminal)
                        continue
                    outputs.append(_deliver_correction(folder,end,request,sender,now))
                    break
        except BlockingIOError:
            outputs.append({'status':'ALREADY_OWNED','report_id':report_id(end)})
    return outputs


def reconcile_correction(root, *, end, revision, sender):
    """No arbitrary receipt-file import and no SENT edit. Native lookup is required.

    The current native_sender has no provider lookup API, so it cannot reconcile
    unknown outcomes. Keep that real capability gap explicit instead of replaying.
    """
    folder=directory(root,stamp(end))
    with locked(folder/'delivery.lock'):
        target=_correction_folder(folder,revision)
        request=json.loads(_safe_file(target/'request.json'))
        _validate_request(folder,stamp(end),request)
        intent,terminal=_correction_state(target,request)
        return {'status':'BLOCKED_RECONCILIATION','request_id':request['request_id'],
            'existing_status':terminal['status'] if terminal else 'ATTEMPTING' if intent else 'QUEUED',
            'reason':'NO_SUPPORTED_NATIVE_PROVIDER_RECEIPT_LOOKUP',
            'required_binding':['job_id','destination_identity','message_sha256','provider_message_id'],
            'local_file_is_channel_receipt':False,'automatic_retry_allowed':False}


def deliver(root, *, sender, now=lambda: datetime.now(timezone.utc), sleep=time.sleep, monotonic=time.monotonic,
            first_active_end=FIRST_ACTIVE_END):
    """No collection/generation. One initial send per report; uncertain attempts never replay."""
    start = stamp(now())
    end = stamp(window_for(start)['end'])
    if end < stamp(first_active_end):
        return {'status': 'SHADOW_LEGACY_WINDOW', 'report_id': report_id(end), 'sent_at': None}
    folder = directory(root, end)
    if start < end+timedelta(minutes=5):
        return {'status': 'NOT_DUE'}
    try:
        with locked(folder/'delivery.lock'):
            receipt_path = folder/'delivery.json'
            if receipt_path.exists():
                previous = json.loads(receipt_path.read_bytes())
                if previous['report_id'] != report_id(end):
                    raise ValueError('DELIVERY_ID_CONFLICT')
                if previous['status'] == 'ATTEMPTING':
                    previous.update(status='UNKNOWN', reason='RESTART_AFTER_DURABLE_SEND_INTENT_NO_BLIND_RETRY')
                    atomic_write(receipt_path, json_bytes(previous))
                if previous['status'] in ['SENT', 'UNKNOWN']:
                    return previous
            wait_until = end+timedelta(minutes=9, seconds=20)
            budget = min(260, max(0, (wait_until-start).total_seconds()))
            stop = monotonic()+budget
            ready = read_ready(folder, end)
            while ready is None and monotonic() < stop and stamp(now()) < wait_until:
                sleep(min(5, max(0, stop-monotonic())))
                ready = read_ready(folder, end)
            if ready:
                report, message, pointer = ready
                kind, source_identity = 'MAIN', report['source_identity']
                revision = report['revision']
                artifact = {'json_sha256': pointer['json']['sha256'], 'md_sha256': pointer['md']['sha256'],
                            'source_observed_at': report['source_observed_at'], 'generated_at': report['generated_at'],
                            'seal_sha256': hashlib.sha256((folder/'seal.json').read_bytes()).hexdigest()}
            else:
                kind, revision, source_identity = 'DEGRADED', None, UNKNOWN
                artifact = None
                message = (f"截至今日06:00的过去24小时：日报延迟/降级\n"
                           f"报告 {report_id(end)}；北京时间固定窗口 "
                           f"{(end-timedelta(days=1)).astimezone(BJT):%m-%d %H:%M} 至 {end.astimezone(BJT):%m-%d %H:%M}（不含终点）。\n"
                           '本期完整 JSON/Markdown 或校验尚未就绪，源数据覆盖 UNKNOWN；没有发送昨日成功报。\n'
                           '不重新算账；补齐后保留同一报告编号的修订，重要更正另经原通知入口处理。\n').encode()
            if hasattr(sender,'preflight'):
                try:
                    sender.preflight(message)
                except Exception:
                    return {'status':'BLOCKED_PRE_SEND','reason':'FULL_BODY_GUARD_NOT_SENT_OR_TRUNCATED'}
            message_path = folder/'delivery_message.md'
            atomic_write(message_path, message)
            receipt = {'report_id': report_id(end), 'window': window_for(end), 'scheduled_at': iso(end+timedelta(minutes=5)),
                       'attempted_at': iso(now()), 'sent_at': None, 'status': 'ATTEMPTING', 'kind': kind,
                       'revision': revision, 'source_identity': source_identity, 'artifact': artifact,
                       'message_sha256': hashlib.sha256(message).hexdigest(),
                       'deadline_at': iso(end+timedelta(minutes=10)), 'transport_deadline_seconds': 30,
                       'late_start': start > end+timedelta(minutes=10), 'job_id': JOB_ID,
                       'destination_identity': getattr(sender, 'destination_identity', UNKNOWN)}
            # This durable intent precedes the external side effect. A crash leaves UNKNOWN, never a retry.
            atomic_write(receipt_path, json_bytes(receipt))
            try:
                outcome = sender(message_path, 30)
                confirmed = (outcome.get('success') is True and not outcome.get('skipped') and not outcome.get('error')
                             and outcome.get('delivered') in (None, True) and outcome.get('verified') in (None, True)
                             and not outcome.get('unverified')
                             and str(outcome.get('status', '')).upper() != 'UNVERIFIED'
                             and str(outcome.get('verification_status', '')).upper() != 'UNVERIFIED'
                             and isinstance(outcome.get('message_id'), str) and bool(outcome['message_id'].strip()))
                if confirmed:
                    provider_receipt = {k: outcome.get(k) for k in ['success', 'message_id', 'delivered',
                                        'verified', 'status', 'skipped', 'unverified', 'verification_status']}
                    receipt.update(status='SENT', sent_at=iso(now()),
                                   transport_receipt=provider_receipt,
                                   transport_receipt_sha256=digest(provider_receipt))
                else:
                    receipt.update(status='UNKNOWN', reason='NO_CONFIRMED_TRANSPORT_RECEIPT')
            except Exception:
                receipt.update(status='UNKNOWN', reason='TIMEOUT_OR_TRANSPORT_EXCEPTION_NO_BLIND_RETRY')
            atomic_write(receipt_path, json_bytes(receipt))
            return receipt
    except BlockingIOError:
        return {'status': 'ALREADY_OWNED'}


# This fragment is embedded into the five-module operating_report source.
# Fixed from Main original source and retained physical interpreter identities.
# Runtime must recheck these exact bytes; production alias is not a selector.
_REPORT_NATIVE_BINDING = {'schema': 'report_native_legacy_sdk_binding_v1', 'role': 'RESERVED_REPORT_QQ_SENDER_ONLY_NOT_AGENT_OR_UPGRADE', 'sdk_root': '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate/final/hermes-agent', 'sdk_sources': {'pm/environments.py': {'bytes': 27544, 'sha256': '36f1365f0691d8108114642bfb9aa7f10bbfb28853f5202b3b06f3e4f6e10953'}, 'cron/scheduler_delivery.py': {'bytes': 109864, 'sha256': '571ffadc2632d8e36ccb45add30740e69aa7b1005adcce67850e4fc42ca61197'}, 'tools/send_message_tool.py': {'bytes': 43013, 'sha256': '2e3ea0f4c314e1d5ec91ad3c4bcb97b8955b7a1aa3df388e695e9e203afb96f2'}, 'hermes_cli/send_cmd.py': {'bytes': 14957, 'sha256': '7a0bfae4da94e0cc70735c635eee52fb35722d983e96a5f22702f3f82dec2cc3'}, 'gateway/platforms/base.py': {'bytes': 278947, 'sha256': '015b34fcef10fec1ba5632325e51c601a0f3277b06cb19e9380baf64ed73e1db'}, 'gateway/config.py': {'bytes': 47093, 'sha256': '413d01c0ecca49c450e248cca64f89ab7ee0191905722104eef3a6b6c68c3cd8'}, 'hermes_cli/runtime_state.py': {'bytes': 10649, 'sha256': '95927323553bc0b5e62b9a56ae1d45ecf367b22887491ea6c767b48d83e4b805'}, 'hermes_constants.py': {'bytes': 63744, 'sha256': '5d43e6102c69748a2e64fc91623a49e1b0d76623416ce4ec37f23f216c3ce91f'}}, 'python': '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate/final/tools/python-3.14.7+20260901-linux-x64/bin/python3.14', 'python_sha256': '8dfa9757a52b9c3edf1dedaaa2a7a8c40ea4beb058f20e90bdd47b48f3b1b176', 'python_version': [3, 14], 'hermes_home': '/opt/quant-fabric/09_configs/hermes', 'job_id': 'fa3182fe5911'}
_REPORT_SDK_LEGACY_ROOT = '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate/final/hermes-agent'
_REPORT_SDK_FILES = ('pm/environments.py', 'cron/scheduler_delivery.py',
                     'tools/send_message_tool.py', 'hermes_cli/send_cmd.py',
                     'gateway/platforms/base.py', 'gateway/config.py',
                     'hermes_cli/runtime_state.py','hermes_constants.py')
_REPORT_SDK_PINS = {
    'pm/environments.py': {'bytes':27544,'sha256':'36f1365f0691d8108114642bfb9aa7f10bbfb28853f5202b3b06f3e4f6e10953'},
    'cron/scheduler_delivery.py': {'bytes':109864,'sha256':'571ffadc2632d8e36ccb45add30740e69aa7b1005adcce67850e4fc42ca61197'},
    'tools/send_message_tool.py': {'bytes':43013,'sha256':'2e3ea0f4c314e1d5ec91ad3c4bcb97b8955b7a1aa3df388e695e9e203afb96f2'},
    'hermes_cli/send_cmd.py': {'bytes':14957,'sha256':'7a0bfae4da94e0cc70735c635eee52fb35722d983e96a5f22702f3f82dec2cc3'},
    'gateway/platforms/base.py': {'bytes':278947,'sha256':'015b34fcef10fec1ba5632325e51c601a0f3277b06cb19e9380baf64ed73e1db'},
    'gateway/config.py': {'bytes':47093,'sha256':'413d01c0ecca49c450e248cca64f89ab7ee0191905722104eef3a6b6c68c3cd8'},
    'hermes_cli/runtime_state.py': {'bytes':10649,'sha256':'95927323553bc0b5e62b9a56ae1d45ecf367b22887491ea6c767b48d83e4b805'},
    'hermes_constants.py': {'bytes':63744,'sha256':'5d43e6102c69748a2e64fc91623a49e1b0d76623416ce4ec37f23f216c3ce91f'},
}
_REPORT_NATIVE_PREDICATES = {
    'CHILD_CUSTODY': frozenset({'PARENT_CHILD_SOURCE_BINDING'}),
    'SDK_SOURCE': frozenset({'SOURCE_OBJECT_OR_BOUND','PROTECTED_SOURCE_REQUIRED','PHYSICAL_SOURCE_REQUIRED',
        'SDK_CHANGED_DURING_ACTIVATION','SDK_CHANGED_DURING_IMPORT','SOURCE_CHANGED','SDK_SOURCE_PIN_DRIFT','SDK_SOURCE_READ_FAILED'}),
    'INTERPRETER': frozenset({'INTERPRETER_BOUND','REPORT_RUNTIME_BINDING','INTERPRETER_PIN_DRIFT',
        'PROTECTED_INTERPRETER_REQUIRED','INTERPRETER_CHANGED','PHYSICAL_INTERPRETER_REQUIRED','INTERPRETER_READ_FAILED'}),
    'CONTRACT': frozenset({'ROLE_OR_SOURCE_SELECTION','BINDING_NOT_MATERIALIZED','ORIGINAL_PM_DELIVERY_IDENTITY',
        'SDK_PIN_OR_BOUND','CLOSED_SDK_SOURCE_FIELDS','ORIGINAL_PHYSICAL_INTERPRETER_PIN','SDK_TOTAL_SOURCE_BOUND','FIXED_SDK_IDENTITY'}),
    'SDK_ABI': frozenset({'LOADED_SYMBOL_CODE_CHANGED','CACHED_FOREIGN_SDK_MODULE','QQ_PLATFORM_TYPE_OR_ORIGIN',
        'LOADED_MODULE_ORIGIN','CACHED_FOREIGN_SDK_PACKAGE','LOADED_SYMBOL_TYPE','LOADED_SYMBOL_MISSING','LOADED_SYMBOL_GLOBALS_CHANGED'}),
    'REPORT_CLOSURE': frozenset({'CLOSED_FIVE_MODULE_LOAD_REQUIRED'}),
    'DEPENDENCY_ENVIRONMENT': frozenset({'SELECTED_NATIVE_DEPENDENCIES_UNBOUND','ORIGINAL_PM_STATE_SCOPE','PM_PUBLICATION_PENDING','HOME_NOOP_IDENTITY_DRIFT','HOME_NOOP_SOURCE_DRIFT','HOME_NOOP_REPAIR_REQUIRED'}),
    'DEPENDENCY_ACTIVATION': frozenset({'REPORT_DEPENDENCY_BOOTSTRAP_FORBIDDEN','ORIGINAL_PM_ACTIVATION_FAILED','PM_WRITE_OUTSIDE_LEASE_SCOPE'}),
    'SDK_IMPORT': frozenset({'REPORT_SDK_PREFLIGHT_EFFECT_FORBIDDEN','SDK_MODULE_IMPORT_FAILED'}),
    'JOB_ORIGIN': frozenset({'RESERVED_JOB_READ_FAILED','ORIGINAL_TARGET_RESOLUTION_FAILED'}),
    'CHILD_PROCESS': frozenset({'NATIVE_CHILD_TIMEOUT','NATIVE_CHILD_PROTOCOL_OR_EXIT','NATIVE_CHILD_LAUNCH_OR_READ_EXCEPTION'}),
    'NATIVE_CLI': frozenset({'ORIGINAL_CLI_NONZERO','NATIVE_RECEIPT_MISSING_OR_UNCONFIRMED','NATIVE_RECEIPT_BINDING_FAILED'}),
}


class ReportNativeFailure(ValueError):
    """Finite source-owned pre-send diagnostics; no raw path/config/error text."""
    def __init__(self, stage, predicate, cause_class=None):
        super().__init__(predicate)
        self.stage = stage
        self.predicate = predicate
        self.cause_class = cause_class


def _native_need(ok, stage, predicate):
    if not ok:
        raise ReportNativeFailure(stage, predicate)


@contextlib.contextmanager
def _native_phase(stage,predicate):
    try:
        yield
    except ReportNativeFailure:
        raise
    except Exception as exc:
        raise ReportNativeFailure(stage,predicate,type(exc).__name__) from None


def _native_failure(exc, stage='SENDER_FACTORY'):
    classes = ('ValueError', 'OSError', 'FileNotFoundError', 'PermissionError',
               'ImportError', 'ModuleNotFoundError', 'TypeError', 'TimeoutError','RuntimeError','AttributeError')
    original_codes = {'RESERVED_JOB_MISSING_OR_DUPLICATE':'JOB_ORIGIN',
        'RESERVED_JOB_IDENTITY_DRIFT':'JOB_ORIGIN', 'SINGLE_QQ_ORIGIN_REQUIRED':'DESTINATION',
        'REPORT_TEXT_ONLY_REQUIRED':'BODY_PREFLIGHT', 'NATIVE_REGISTRY_LIMIT_INVALID':'BODY_PREFLIGHT',
        'NATIVE_BODY_TRANSFORMATION_UNSUPPORTED':'BODY_PREFLIGHT',
        'FULL_BODY_EXCEEDS_NATIVE_CAP_NOT_TRUNCATED':'BODY_PREFLIGHT',
        'NATIVE_OWNER_INTENT_BINDING':'CHILD_CUSTODY'}
    known = exc.args[0] if type(exc) is ValueError and len(exc.args)==1 and type(exc.args[0]) is str and exc.args[0] in original_codes else None
    own = (isinstance(exc,ReportNativeFailure) and type(exc.stage) is str and type(exc.predicate) is str
           and exc.predicate in _REPORT_NATIVE_PREDICATES.get(exc.stage,()))
    stages = set(_REPORT_NATIVE_PREDICATES) | {'SENDER_FACTORY','NATIVE_CLI','CHILD_PRE_SEND_OR_CUSTODY'} | set(original_codes.values())
    return {'schema': 'report_native_first_failure_v1',
            'stage': exc.stage if own else original_codes.get(known, stage if stage in stages else 'SENDER_FACTORY'),
            'predicate': exc.predicate if own else known or 'UNMAPPED',
            'exception_class': ((exc.cause_class if exc.cause_class in classes else 'OTHER') if exc.cause_class else 'ValueError')
                if isinstance(exc,ReportNativeFailure) else type(exc).__name__ if type(exc).__name__ in classes else 'OTHER',
            'raw_error_exported': False, 'first_failure_preserved': True,
            'native_send_attempted': False, 'automatic_send_retry': False}


def _native_read(path, maximum=524288):
    import stat
    path = Path(path)
    _native_need(path.is_absolute() and path.resolve(strict=True) == path,
                 'SDK_SOURCE', 'PHYSICAL_SOURCE_REQUIRED')
    for p in (path, *path.parents):
        st = p.lstat()
        _native_need(not stat.S_ISLNK(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022,
                     'SDK_SOURCE', 'PROTECTED_SOURCE_REQUIRED')
    before = path.lstat()
    _native_need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and 0 < before.st_size <= maximum,
                 'SDK_SOURCE', 'SOURCE_OBJECT_OR_BOUND')
    shape = lambda st: (st.st_dev, st.st_ino, st.st_mode, st.st_nlink, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    with os.fdopen(fd, 'rb') as f:
        _native_need(shape(os.fstat(f.fileno())) == shape(before), 'SDK_SOURCE', 'SOURCE_CHANGED')
        raw = f.read(maximum + 1)
        _native_need(len(raw) == before.st_size and shape(os.fstat(f.fileno())) == shape(before),
                     'SDK_SOURCE', 'SOURCE_CHANGED')
    _native_need(shape(path.lstat()) == shape(before), 'SDK_SOURCE', 'SOURCE_CHANGED')
    return raw


def _native_executable(path, pin):
    import stat
    path = Path(path)
    _native_need(path.is_absolute() and path.resolve(strict=True) == path,
                 'INTERPRETER', 'PHYSICAL_INTERPRETER_REQUIRED')
    for p in (path, *path.parents):
        st = p.lstat()
        _native_need(not stat.S_ISLNK(st.st_mode) and st.st_uid == 0 and not st.st_mode & 0o022,
                     'INTERPRETER', 'PROTECTED_INTERPRETER_REQUIRED')
    before = path.lstat()
    _native_need(stat.S_ISREG(before.st_mode) and before.st_nlink == 1 and
                 0 < before.st_size <= 128*1024*1024, 'INTERPRETER', 'INTERPRETER_BOUND')
    shape = lambda st: (st.st_dev, st.st_ino, st.st_mode, st.st_nlink, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    fd = os.open(path, os.O_RDONLY | os.O_CLOEXEC | os.O_NOFOLLOW)
    h = hashlib.sha256(); count = 0
    with os.fdopen(fd, 'rb') as f:
        _native_need(shape(os.fstat(f.fileno())) == shape(before), 'INTERPRETER', 'INTERPRETER_CHANGED')
        for _ in range(129):
            data = f.read(1024*1024)
            if not data: break
            count += len(data); h.update(data)
        _native_need(count == before.st_size and shape(os.fstat(f.fileno())) == shape(before),
                     'INTERPRETER', 'INTERPRETER_CHANGED')
    _native_need(shape(path.lstat()) == shape(before) and h.hexdigest() == pin,
                 'INTERPRETER', 'INTERPRETER_PIN_DRIFT')


def _native_binding(value=None):
    value = _REPORT_NATIVE_BINDING if value is None else value
    _native_need(type(value) is dict and set(value) == {'schema', 'role', 'sdk_root', 'sdk_sources',
        'python', 'python_sha256', 'python_version', 'hermes_home', 'job_id'}, 'CONTRACT', 'BINDING_NOT_MATERIALIZED')
    _native_need(value['schema'] == 'report_native_legacy_sdk_binding_v1' and
        value['role'] == 'RESERVED_REPORT_QQ_SENDER_ONLY_NOT_AGENT_OR_UPGRADE' and
        value['sdk_root'] == _REPORT_SDK_LEGACY_ROOT and value['hermes_home'] == '/opt/quant-fabric/09_configs/hermes'
        and value['job_id'] == JOB_ID and value['python_version'] == [3, 14], 'CONTRACT', 'ROLE_OR_SOURCE_SELECTION')
    sources = value['sdk_sources']
    _native_need(type(sources) is dict and set(sources) == set(_REPORT_SDK_FILES), 'CONTRACT', 'CLOSED_SDK_SOURCE_FIELDS')
    for row in sources.values():
        _native_need(type(row) is dict and set(row) == {'sha256', 'bytes'} and _hash_value(row['sha256'])
            and type(row['bytes']) is int and 0 < row['bytes'] <= 524288, 'CONTRACT', 'SDK_PIN_OR_BOUND')
    _native_need(sum(row['bytes'] for row in sources.values()) <= 2097152, 'CONTRACT', 'SDK_TOTAL_SOURCE_BOUND')
    _native_need(sources['pm/environments.py'] == {'sha256': '36f1365f0691d8108114642bfb9aa7f10bbfb28853f5202b3b06f3e4f6e10953', 'bytes': 27544}
        and sources['cron/scheduler_delivery.py'] == {'sha256': '571ffadc2632d8e36ccb45add30740e69aa7b1005adcce67850e4fc42ca61197', 'bytes': 109864},
        'CONTRACT', 'ORIGINAL_PM_DELIVERY_IDENTITY')
    _native_need(sources == _REPORT_SDK_PINS, 'CONTRACT', 'FIXED_SDK_IDENTITY')
    py = Path(value['python'])
    _native_need(py.is_absolute() and py.is_relative_to('/opt/quant-fabric/04_reports') and
        value['python_sha256'] == '8dfa9757a52b9c3edf1dedaaa2a7a8c40ea4beb058f20e90bdd47b48f3b1b176',
        'CONTRACT', 'ORIGINAL_PHYSICAL_INTERPRETER_PIN')
    return value


def _native_sources(binding):
    root = Path(binding['sdk_root'])
    bodies = {}
    for rel, pin in binding['sdk_sources'].items():
        with _native_phase('SDK_SOURCE','SDK_SOURCE_READ_FAILED'):
            raw = _native_read(root / rel)
        _native_need(len(raw) == pin['bytes'] and _sha(raw) == pin['sha256'], 'SDK_SOURCE', 'SDK_SOURCE_PIN_DRIFT')
        bodies[rel] = raw
    return bodies


def _native_code_equal(actual,expected):
    """Same-interpreter Code ABI without marshal's object-intern/reference flags."""
    import types
    if type(actual) is not type(expected):return False
    if isinstance(actual,types.CodeType):
        fields=('co_argcount','co_posonlyargcount','co_kwonlyargcount','co_nlocals','co_stacksize','co_flags',
            'co_code','co_names','co_varnames','co_freevars','co_cellvars','co_filename','co_name','co_qualname',
            'co_firstlineno','co_linetable','co_exceptiontable')
        return all(getattr(actual,k,None)==getattr(expected,k,None) for k in fields) and _native_code_equal(actual.co_consts,expected.co_consts)
    if isinstance(actual,tuple):
        return len(actual)==len(expected) and all(_native_code_equal(a,b) for a,b in zip(actual,expected))
    if isinstance(actual,frozenset):
        return {(type(x),x) for x in actual}=={(type(x),x) for x in expected}
    return actual==expected


def _native_symbol(module, symbol, raw, physical):
    """Verify loaded original function Code against pinned source, not just __file__."""
    import types
    _native_need(Path(module.__file__).resolve(strict=True) == physical and Path(module.__file__) == physical,
                 'SDK_ABI', 'LOADED_MODULE_ORIGIN')
    value = module
    for part in symbol.split('.'):
        _native_need(hasattr(value,part), 'SDK_ABI', 'LOADED_SYMBOL_MISSING')
        value = getattr(value, part)
    function=value.__func__ if isinstance(value,types.MethodType) else value
    _native_need(isinstance(function,types.FunctionType) and function.__globals__ is module.__dict__,
                 'SDK_ABI','LOADED_SYMBOL_GLOBALS_CHANGED')
    code = getattr(value, '__code__', getattr(getattr(value, '__func__', None), '__code__', None))
    _native_need(isinstance(code, types.CodeType), 'SDK_ABI', 'LOADED_SYMBOL_TYPE')
    compiled = compile(raw, str(physical), 'exec', dont_inherit=True, optimize=sys.flags.optimize)
    expected = []
    def walk(block):
        for item in block.co_consts:
            if isinstance(item, types.CodeType):
                if item.co_qualname == symbol: expected.append(item)
                walk(item)
    walk(compiled)
    _native_need(len(expected) == 1 and _native_code_equal(code,expected[0]),
                 'SDK_ABI', 'LOADED_SYMBOL_CODE_CHANGED')
    return value


# Embedded by generate_release.py; no runtime sidecar or target override.
_REPORT_PM_STATE_LINK_BINDING = {'schema': 'report216_state_link_binding_v1', 'owner_uid': 0, 'logical_state': '/opt/quant-fabric/09_configs/hermes/installs/f6f3f8b09786d752', 'physical_state': '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate/final/installs/f6f3f8b09786d752', 'identities': {'/opt/quant-fabric/09_configs/hermes/installs/f6f3f8b09786d752': {'dev': 64771, 'ino': 1063781, 'mode': 41471, 'uid': 0, 'gid': 0, 'size': 174, 'symlink': '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate/final/installs/f6f3f8b09786d752'}, '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate/final/installs/f6f3f8b09786d752': {'dev': 64771, 'ino': 2912551, 'mode': 16832, 'uid': 0, 'gid': 0, 'size': 4096, 'symlink': None}, '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate/final/installs': {'dev': 64771, 'ino': 2912545, 'mode': 16832, 'uid': 0, 'gid': 0, 'size': 4096, 'symlink': None}, '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate/final': {'dev': 64771, 'ino': 2886296, 'mode': 16832, 'uid': 0, 'gid': 0, 'size': 4096, 'symlink': None}, '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate': {'dev': 64771, 'ino': 2747549, 'mode': 16832, 'uid': 0, 'gid': 0, 'size': 4096, 'symlink': None}, '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009': {'dev': 64771, 'ino': 2747547, 'mode': 16877, 'uid': 0, 'gid': 0, 'size': 4096, 'symlink': None}, '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926': {'dev': 64771, 'ino': 1467230, 'mode': 16877, 'uid': 0, 'gid': 0, 'size': 4096, 'symlink': None}, '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909': {'dev': 64771, 'ino': 785967, 'mode': 16877, 'uid': 0, 'gid': 0, 'size': 4096, 'symlink': None}, '/opt/quant-fabric/04_reports': {'dev': 64771, 'ino': 654096, 'mode': 16877, 'uid': 0, 'gid': 0, 'size': 143360, 'symlink': None}, '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate/final/installs/f6f3f8b09786d752/facts.json': {'dev': 64771, 'ino': 2920048, 'mode': 33152, 'uid': 0, 'gid': 0, 'size': 721, 'symlink': None}, '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/factory-governance-sop219-20261009/hermes-upgrade-candidate/final/installs/f6f3f8b09786d752/.install.lock': {'dev': 64771, 'ino': 2917621, 'mode': 33152, 'uid': 0, 'gid': 0, 'size': 0, 'symlink': None}}, 'facts_sha256': 'e8ad368c212a2a0121cba4393b40634d5a16c53c2eb962dd1c7114382d183a2b', 'identity_receipt_sha256': 'd19d6e3208c9eaed6d25f3923013b219b4c0f5c2eec1f3185371186b1090c4e8', 'generation_contract': 'fixed_facts.packages.venv.environment_under_environments_one_generation_venv'}


def _report_pm_state_scope(dependency_state):
    """One measured state alias; reconstruct generation from fixed facts bytes."""
    import stat
    binding = _REPORT_PM_STATE_LINK_BINDING
    _native_need(type(binding) is dict and binding.get('schema') == 'report216_state_link_binding_v1',
                 'DEPENDENCY_ENVIRONMENT', 'ORIGINAL_PM_STATE_SCOPE')
    logical, physical = Path(binding['logical_state']), Path(binding['physical_state'])
    _native_need(Path(dependency_state) == logical and os.name == 'posix',
                 'DEPENDENCY_ENVIRONMENT', 'ORIGINAL_PM_STATE_SCOPE')
    owner = binding['owner_uid']
    pins = binding['identities']
    def need(ok):
        _native_need(ok, 'DEPENDENCY_ENVIRONMENT', 'ORIGINAL_PM_STATE_SCOPE')
    def ident(st):
        return {k: getattr(st, 'st_' + k) for k in ('dev', 'ino', 'mode', 'uid', 'gid')}
    def reparse(st):
        return bool(getattr(st, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 1024))
    def protected(path, directory=None):
        need(path.is_absolute() and path.resolve(strict=True) == path)
        for p in (path, *path.parents):
            st = p.lstat()
            need(not stat.S_ISLNK(st.st_mode) and not reparse(st) and
                 st.st_uid in (0, owner) and not st.st_mode & 0o022)
        st = path.lstat()
        if directory is True:need(stat.S_ISDIR(st.st_mode))
        if directory is False:need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1)
        return st
    def stable_read(path, maximum):
        before = protected(path, False)
        need(0 <= before.st_size <= maximum)
        shape = lambda s: (*ident(s).values(), s.st_nlink, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        with os.fdopen(fd, 'rb') as stream:
            need(shape(os.fstat(stream.fileno())) == shape(before))
            raw = stream.read(maximum + 1)
            need(len(raw) == before.st_size and shape(os.fstat(stream.fileno())) == shape(before))
        need(shape(path.lstat()) == shape(before))
        return raw
    def no_pending():
        _native_need(not os.path.lexists(physical / 'publication.json'),
                     'DEPENDENCY_ENVIRONMENT', 'PM_PUBLICATION_PENDING')
    ancestors = {str(p): ident(protected(p, True))
                 for p in {*logical.parents, *physical.parents}}
    def measured():
        protected(logical.parent, True)
        for name, pin in ancestors.items():need(ident(protected(Path(name), True)) == pin)
        for name, pin in pins.items():
            path = Path(name)
            st = path.lstat()
            need(ident(st) == {k: pin[k] for k in ('dev', 'ino', 'mode', 'uid', 'gid')})
            if path == logical:
                need(stat.S_ISLNK(st.st_mode) and not reparse(st) and
                     st.st_size == pin['size'] and os.readlink(path) == str(physical) == pin['symlink'])
            else:
                protected(path, directory=path not in (physical / 'facts.json', physical / '.install.lock'))
                if stat.S_ISREG(st.st_mode):need(st.st_size == pin['size'])
        need(logical.resolve(strict=True) == physical)
        no_pending()
        raw = stable_read(physical / 'facts.json', 16384)
        need(len(raw) == pins[str(physical / 'facts.json')]['size'] and
             hashlib.sha256(raw).hexdigest() == binding['facts_sha256'])
        return raw
    def pairs(rows):
        result = {}
        for key, value in rows:
            need(key not in result)
            result[key] = value
        return result
    raw = measured()
    facts = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=pairs,
                       parse_constant=lambda _: need(False))
    value = facts['packages']['venv']['environment']
    need(type(value) is str)
    environment = Path(value)
    need(environment.is_absolute() and '..' not in environment.parts)
    if environment.is_relative_to(logical):
        environment = physical / environment.relative_to(logical)
    parts = environment.relative_to(physical / 'environments').parts
    need(len(parts) == 2 and parts[1] == 'venv' and parts[0] not in ('', '.', '..'))
    generation = environment.parent
    directories = (physical / 'environments', generation, environment)
    captured = {str(p): ident(protected(p, True)) for p in directories}
    config = environment / 'pyvenv.cfg'
    config_raw = stable_read(config, 16384)
    config_identity = ident(config.lstat())
    marker = generation / '.lease-managed'
    managed = os.path.lexists(marker)
    marker_identity = ident(protected(marker, False)) if managed else None
    marker_raw = stable_read(marker, 16384) if managed else None
    leases = generation / '.leases'
    lease_identity = ident(protected(leases, True)) if os.path.lexists(leases) else None
    def recheck():
        need(measured() == raw)
        for name, pin in captured.items():need(ident(protected(Path(name), True)) == pin)
        need(ident(protected(config, False)) == config_identity and stable_read(config, 16384) == config_raw)
        need(os.path.lexists(marker) == managed)
        if managed:
            need(ident(protected(marker, False)) == marker_identity and stable_read(marker, 16384) == marker_raw)
        nonlocal lease_identity
        if os.path.lexists(leases):
            actual = ident(protected(leases, True))
            if lease_identity is None:lease_identity = actual
            need(actual == lease_identity)
        else:need(lease_identity is None)
    def lexical(value):
        if not isinstance(value, (str, bytes, os.PathLike)):return None
        path = Path(os.fsdecode(value))
        if not path.is_absolute() or '..' in path.parts:return None
        if path.is_relative_to(logical):path = physical / path.relative_to(logical)
        return path
    def allowed(value, operation, args):
        recheck()
        path = lexical(value)
        if path is None:return False
        if operation == 'mkdir':
            if len(args) > 2 and args[2] not in (None, -1):return False
        if operation == 'remove':
            if len(args) > 1 and args[1] not in (None, -1):return False
        if path == physical:return operation == 'mkdir'
        if path == physical / '.install.lock':
            if operation != 'open':return False
            protected(path, False)
        elif path == leases:
            if not managed or operation != 'mkdir':return False
            if os.path.lexists(path):protected(path, True)
            else:protected(path.parent, True)
            return True
        elif path.parent == leases and len(path.name) == 32 and all(c in '0123456789abcdef' for c in path.name):
            if not managed or operation not in ('open', 'remove'):return False
            protected(leases, True)
            if os.path.lexists(path):protected(path, False)
            elif operation == 'remove':return False
        else:return False
        if operation == 'remove':return True
        if operation != 'open':return False
        flags = args[2] if len(args) > 2 else None
        if type(flags) is not int:return False
        extra = os.O_CLOEXEC | os.O_NOFOLLOW
        base = flags & ~extra
        if path == physical / '.install.lock':return base == os.O_CREAT | os.O_RDWR
        return base in (os.O_RDWR, os.O_CREAT | os.O_EXCL | os.O_RDWR)
    return {'logical': logical, 'physical': physical, 'allowed': allowed, 'recheck': recheck}


_REPORT_HOME_NOOP_BINDING = {'schema': 'report216_current_protected_home_noop_v1', 'home': '/opt/quant-fabric/09_configs/hermes', 'owner_uid': 0, 'subdirectories': ('cron', 'sessions', 'logs', 'logs/curator', 'memories', 'pairing', 'hooks', 'image_cache', 'audio_cache', 'skills'), 'unset_environment': ['HERMES_MANAGED', 'HERMES_HOME_MODE', 'HERMES_UID', 'HERMES_GID'], 'init_sources': {'hermes_cli/config_home.py': {'sha256': '85f5e604e745a7b74688b4ae2c930af96f228e661b8100cefd561f2640618e74', 'bytes': 4053}, 'hermes_cli/config.py': {'sha256': 'd8118b064bb442e10ce6a90e8e23c7f347b6ff532781febab206d9c652f3c7dd', 'bytes': 202213}, 'hermes_cli/plugins_discovery.py': {'sha256': '4abc9492d07b5c1ea6d8ee2f174bf95e21fcc39950d4c3ab3aade652f07b3280', 'bytes': 16438}, 'providers/__init__.py': {'sha256': '3c5013938b0a8b186199d9a096b4e0c698b6bd12cf5623bc2ffa0673b5067645', 'bytes': 30506}, 'hermes_cli/config_backups.py': {'sha256': 'a923aeb156eac44b055ebc2cea458dfd4ee1dbfe7cf0694fd7a55da751b3f1aa', 'bytes': 4395}, 'hermes_constants.py': {'sha256': '5d43e6102c69748a2e64fc91623a49e1b0d76623416ce4ec37f23f216c3ce91f', 'bytes': 63744}}, 'loaded_abi': {'hermes_cli/config.py': ['is_managed', '_secure_dir', '_ensure_default_soul_md', 'ensure_hermes_home', '_load_config_impl'], 'hermes_cli/config_home.py': ['_ensure_directory', 'initialize_home'], 'hermes_cli/config_backups.py': ['backup_config', 'list_config_backups', '_sweep_legacy_siblings'], 'hermes_constants.py': ['get_managed_system', 'apply_secure_dir_policy'], 'hermes_cli/plugins_discovery.py': ['_get_enabled_plugins', '_get_disabled_plugins'], 'providers/__init__.py': ['_discover_entry_point_providers']}, 'runtime_capture': 'current_protected_directories_config_SOUL_latest_good_no_legacy_sweep', 'historical_home_hashes_inodes_and_backup_names': 'EVIDENCE_ONLY_NOT_RUNTIME_PINS', 'native_soul_predicate': 'original_config_import_binding_and_loaded_source_ABI_no_heuristic_or_monkeypatch'}


def _report_home_noop_scope():
    """Capture current protected HOME; historical config hashes are not authority."""
    import ast
    import stat
    binding = _REPORT_HOME_NOOP_BINDING
    home = Path(binding['home'])
    sdk = Path(_REPORT_NATIVE_BINDING['sdk_root'])
    owner = binding['owner_uid']
    observation = {'existing_mkdir': 0, 'same_mode_chmod': 0, 'ctime_changed_roles': [],
                   'native_nonlegacy_SOUL_checked': False, 'content_permissions_preserved': False}
    def need(ok, predicate='HOME_NOOP_IDENTITY_DRIFT'):
        _native_need(ok, 'DEPENDENCY_ENVIRONMENT', predicate)
    def ident(st):
        return (st.st_dev, st.st_ino, st.st_mode, st.st_uid, st.st_gid)
    def shape(st):
        return (*ident(st), st.st_nlink, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
    def protected(path, directory):
        need(os.path.lexists(path))
        need(path.is_absolute() and path.resolve(strict=True) == path)
        for parent in (path, *path.parents):
            st = parent.lstat()
            need(not stat.S_ISLNK(st.st_mode) and not getattr(st, 'st_file_attributes', 0) & 1024 and
                 st.st_uid in (0, owner) and not st.st_mode & 0o022)
        st = path.lstat()
        need(stat.S_ISDIR(st.st_mode) if directory else stat.S_ISREG(st.st_mode) and st.st_nlink == 1)
        need(st.st_uid == owner)
        return st
    def read(path, maximum):
        before = protected(path, False)
        need(0 <= before.st_size <= maximum)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
        with os.fdopen(fd, 'rb') as stream:
            need(shape(os.fstat(stream.fileno())) == shape(before))
            raw = stream.read(maximum + 1)
            need(len(raw) == before.st_size and shape(os.fstat(stream.fileno())) == shape(before))
        need(shape(path.lstat()) == shape(before))
        return raw, shape(before)
    def environment():
        need(os.environ.get('HERMES_HOME') == str(home), 'HOME_NOOP_REPAIR_REQUIRED')
        need(all(os.environ.get(k) is None for k in binding['unset_environment']), 'HOME_NOOP_REPAIR_REQUIRED')
        need(not os.path.lexists(home / '.managed'), 'HOME_NOOP_REPAIR_REQUIRED')
    environment()
    skeleton = ('', *binding['subdirectories'])
    roles = (*skeleton, 'backups', 'backups/config')
    directories = {role: protected(home / role, True) for role in roles}
    need(all(stat.S_IMODE(directories[r].st_mode) == 0o700 for r in skeleton), 'HOME_NOOP_REPAIR_REQUIRED')
    ancestors = {p: ident(protected(p, True)) for p in home.parents if p.stat().st_uid == owner}
    files = {role: read(home / role, 1048576) for role in ('config.yaml', 'SOUL.md')}
    need(files['config.yaml'][0] and files['SOUL.md'][0], 'HOME_NOOP_REPAIR_REQUIRED')
    soul = files['SOUL.md'][0].decode('utf-8-sig')
    legacy_patterns = ('config.yaml.bak.[0-9]*', 'config.yaml.corrupt.*.bak', 'config.yaml.bak-pre-migrate-*')
    def no_legacy():
        need(not any(any(home.glob(p)) for p in legacy_patterns), 'HOME_NOOP_REPAIR_REQUIRED')
    def newest():
        names = []
        for p in (home / 'backups/config').iterdir():
            if p.name.startswith('config.yaml.good.'):
                protected(p, False); names.append(p.name)
        need(bool(names), 'HOME_NOOP_REPAIR_REQUIRED')
        return max(names)
    no_legacy()
    good = newest()
    files['backups/config/' + good] = read(home / 'backups/config' / good, 1048576)
    need(files['config.yaml'][0] == files['backups/config/' + good][0], 'HOME_NOOP_REPAIR_REQUIRED')
    sources = {}
    for relative, pin in binding['init_sources'].items():
        raw, st = read(sdk / relative, 524288)
        need(len(raw) == pin['bytes'] and hashlib.sha256(raw).hexdigest() == pin['sha256'], 'HOME_NOOP_SOURCE_DRIFT')
        sources[relative] = (raw, st)
    history = globals().setdefault('_REPORT_HOME_NOOP_OBSERVATIONS', [])
    need(type(history) is list, 'HOME_NOOP_SOURCE_DRIFT')
    history.append(observation)
    del history[:-8]
    config_raw = sources['hermes_cli/config.py'][0]
    checking_native = False
    captured_predicate = None
    def native_soul(required):
        nonlocal checking_native, captured_predicate
        config = sys.modules.get('hermes_cli.config')
        if config is None:
            need(not required, 'HOME_NOOP_SOURCE_DRIFT'); return
        need(not checking_native, 'HOME_NOOP_SOURCE_DRIFT')
        checking_native = True
        try:
            # No SDK replacement: compare actual loaded code with protected source.
            ensure = _native_symbol(config, '_ensure_default_soul_md', config_raw, sdk / 'hermes_cli/config.py')
            predicate = ensure.__globals__['is_legacy_template_soul']
            imports = [n for n in ast.parse(config_raw).body if isinstance(n, ast.ImportFrom)
                       and any((a.asname or a.name) == 'is_legacy_template_soul' for a in n.names)]
            own = any(isinstance(n, ast.FunctionDef) and n.name == 'is_legacy_template_soul'
                      for n in ast.parse(config_raw).body)
            if own:
                module_name, symbol = 'hermes_cli.config', 'is_legacy_template_soul'
            else:
                need(len(imports) == 1, 'HOME_NOOP_SOURCE_DRIFT')
                imp = imports[0]
                prefix = ['hermes_cli'][:2 - imp.level] if imp.level else []
                module_name = '.'.join([*prefix, imp.module] if imp.module else prefix)
                symbol = next(a.name for a in imp.names if (a.asname or a.name) == 'is_legacy_template_soul')
            origin = sys.modules.get(module_name)
            need(origin is not None, 'HOME_NOOP_SOURCE_DRIFT')
            path = Path(origin.__file__)
            candidates = (sdk.joinpath(*module_name.split('.')).with_suffix('.py'),
                          sdk.joinpath(*module_name.split('.')) / '__init__.py')
            need(path in candidates, 'HOME_NOOP_SOURCE_DRIFT')
            raw, st = read(path, 524288)
            need(_native_symbol(origin, symbol, raw, path) is predicate, 'HOME_NOOP_SOURCE_DRIFT')
            pin = (str(path), hashlib.sha256(raw).hexdigest(), st)
            need(captured_predicate is None or captured_predicate == pin, 'HOME_NOOP_SOURCE_DRIFT')
            captured_predicate = pin
            need(predicate(soul) is False, 'HOME_NOOP_REPAIR_REQUIRED')
            observation['native_nonlegacy_SOUL_checked'] = True
            for relative, symbols in binding['loaded_abi'].items():
                name = relative[:-3].replace('/', '.') if not relative.endswith('/__init__.py') else relative[:-12].replace('/', '.')
                loaded = sys.modules.get(name)
                if loaded is not None:
                    for symbol in symbols:_native_symbol(loaded, symbol, sources[relative][0], sdk / relative)
        finally:checking_native = False
    def recheck():
        need(not checking_native, 'HOME_NOOP_SOURCE_DRIFT')
        environment(); no_legacy()
        for p, pin in ancestors.items():need(ident(protected(p, True)) == pin)
        for role, before in directories.items():
            after = protected(home / role, True)
            # Shared directories can gain unrelated children from native writers.
            need(ident(after) == ident(before))
            if after.st_ctime_ns != before.st_ctime_ns and role not in observation['ctime_changed_roles']:
                observation['ctime_changed_roles'].append(role or 'HOME')
        need(newest() == good, 'HOME_NOOP_IDENTITY_DRIFT')
        for role, expected in files.items():need(read(home / role, 1048576) == expected)
        for relative, (_, before) in sources.items():need(shape(protected(sdk / relative, False)) == before, 'HOME_NOOP_SOURCE_DRIFT')
    def allowed(value, operation, args):
        if not isinstance(value, (str, bytes, os.PathLike)):return False
        path = Path(os.fsdecode(value))
        if not path.is_absolute() or '..' in path.parts:return False
        try:role = str(path.relative_to(home))
        except ValueError:return False
        role = '' if role == '.' else role
        if role not in directories:return False
        if len(args) > 2 and args[2] not in (None, -1):return False
        if operation not in ('mkdir', 'home-chmod'):return False
        recheck(); native_soul(True)
        if operation == 'home-chmod':
            if role not in skeleton or len(args) < 2 or type(args[1]) is not int or args[1] != 0o700:return False
            observation['same_mode_chmod'] += 1
        else:observation['existing_mkdir'] += 1
        return True
    def finish():
        recheck()
        native_soul(bool(observation['existing_mkdir'] or observation['same_mode_chmod']))
        observation['content_permissions_preserved'] = True
    return {'allowed': allowed, 'recheck': recheck, 'finish': finish, 'observation': observation}


@contextlib.contextmanager
def _report_pm_no_bootstrap(stage='DEPENDENCY_ACTIVATION', dependency_state=None):
    """Only one pinned state alias; original install lock and selected leases."""
    state = {'active': True, 'denied': False, 'first_failure': None}
    scope = None
    home_scope = None
    def deny(failure_stage, predicate):
        state['denied'] = True
        if state['first_failure'] is None:
            state['first_failure'] = ReportNativeFailure(failure_stage, predicate)
        raise state['first_failure']
    def recheck():
        try:
            if scope is not None:scope['recheck']()
            if home_scope is not None:home_scope['recheck']()
        except ReportNativeFailure as exc:
            deny(exc.stage, exc.predicate)
        except Exception:
            deny('DEPENDENCY_ENVIRONMENT', 'ORIGINAL_PM_STATE_SCOPE')
    def audit(event, args):
        if not state['active']:return
        if event == 'open' and scope is not None and args and isinstance(args[0], (str, bytes, os.PathLike)):
            p = Path(os.fsdecode(args[0])).absolute()
            journal = scope['physical'] / 'publication.json'
            if os.path.lexists(journal) and (p == scope['logical'] / 'publication.json' or
                    p == journal or p.resolve(strict=False) == journal):
                deny('DEPENDENCY_ENVIRONMENT', 'PM_PUBLICATION_PENDING')
        if event in {'os.putenv', 'os.unsetenv'} and args and os.fsdecode(args[0]) in {'HERMES_HOME', 'HERMES_MANAGED', 'HERMES_HOME_MODE', 'HERMES_UID', 'HERMES_GID'}:
            deny('DEPENDENCY_ENVIRONMENT', 'HOME_NOOP_REPAIR_REQUIRED')
        operation = None
        if event == 'open':
            mode = args[1] if len(args) > 1 else None
            flags = args[2] if len(args) > 2 else 0
            if (isinstance(mode, str) and any(x in mode for x in 'wax+')) or (
                    isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND)):
                operation = 'open'
        elif event == 'os.chmod':operation = 'home-chmod'
        elif event in {'os.mkdir', 'os.remove'}:operation = event.split('.')[1]
        elif event in {'os.rename', 'os.rmdir', 'os.link', 'os.symlink', 'os.chmod', 'os.chown',
                       'os.truncate', 'os.utime', 'shutil.rmtree', 'os.fchmod', 'os.fchown'}:
            operation = 'forbidden'
        if operation:
            recheck()
            try:permitted = bool(args) and ((home_scope is not None and home_scope['allowed'](args[0], operation, args)) or (scope is not None and scope['allowed'](args[0], operation, args)))
            except ReportNativeFailure as exc:deny(exc.stage, exc.predicate)
            except Exception:deny('DEPENDENCY_ENVIRONMENT', 'ORIGINAL_PM_STATE_SCOPE')
            if not permitted:deny('DEPENDENCY_ACTIVATION', 'PM_WRITE_OUTSIDE_LEASE_SCOPE')
        if event.startswith('socket.') or event in {'subprocess.Popen', 'os.system', 'os.posix_spawn',
                'os.posix_spawnp', 'os.fork', 'os.forkpty', 'os.exec', 'pty.spawn'}:
            deny(stage, 'REPORT_DEPENDENCY_BOOTSTRAP_FORBIDDEN' if stage == 'DEPENDENCY_ACTIVATION'
                 else 'REPORT_SDK_PREFLIGHT_EFFECT_FORBIDDEN')
    if dependency_state is not None:
        try:scope = _report_pm_state_scope(dependency_state)
        except ReportNativeFailure:raise
        except Exception:
            raise ReportNativeFailure('DEPENDENCY_ENVIRONMENT', 'ORIGINAL_PM_STATE_SCOPE') from None
    home_scope = _report_home_noop_scope()
    state['home_noop'] = home_scope['observation']
    sys.addaudithook(audit)
    try:
        yield state
        recheck()
        home_scope['finish']()
        if state['denied']:raise state['first_failure']
    except BaseException:
        if state['denied']:raise state['first_failure'] from None
        raise
    finally:
        state['active'] = False


def _native_dependencies(root):
    """Report-owned pinned SDK; production Hermes alias is never read or selected."""
    import importlib
    root = Path(root).resolve(strict=True)
    binding = _native_binding()
    captured=globals().get('_QF_REPORT_CLOSURE_IDENTITY')
    _native_need(type(captured) is dict and set(captured.get('files',{})) == {
        'operating_report.py','reporting_dimensions.py','reporting_evidence.py','reporting_front.py','reporting_snapshot.py'}
        and captured['files']['operating_report.py']['sha256'] == globals().get('_QF_CLOSURE_CAPTURED_SHA'),
        'REPORT_CLOSURE', 'CLOSED_FIVE_MODULE_LOAD_REQUIRED')
    _native_need(root == Path('/opt/quant-fabric') and tuple(sys.version_info[:2]) == tuple(binding['python_version'])
        and not sys.flags.no_site and Path(sys.executable).resolve(strict=True) == Path(binding['python'])
        and os.environ.get('HERMES_HOME') == binding['hermes_home'], 'INTERPRETER', 'REPORT_RUNTIME_BINDING')
    with _native_phase('INTERPRETER','INTERPRETER_READ_FAILED'):
        _native_executable(binding['python'], binding['python_sha256'])
    bodies = _native_sources(binding)
    sdk = Path(binding['sdk_root'])
    for package in ('pm','cron','tools','hermes_cli','gateway'):
        old_package=sys.modules.get(package)
        if old_package is not None:
            paths=list(getattr(old_package,'__path__',[]))
            _native_need(paths == [str(sdk/package)], 'SDK_ABI', 'CACHED_FOREIGN_SDK_PACKAGE')
    for name, rel in (('pm.environments', 'pm/environments.py'), ('cron.scheduler_delivery', 'cron/scheduler_delivery.py'),
        ('tools.send_message_tool', 'tools/send_message_tool.py'), ('hermes_cli.send_cmd', 'hermes_cli/send_cmd.py'),
        ('gateway.platforms.base', 'gateway/platforms/base.py'), ('gateway.config', 'gateway/config.py'),
        ('hermes_cli.runtime_state','hermes_cli/runtime_state.py'),('hermes_constants','hermes_constants.py')):
        old = sys.modules.get(name)
        _native_need(old is None or Path(getattr(old, '__file__', '')).absolute() == sdk / rel,
                     'SDK_ABI', 'CACHED_FOREIGN_SDK_MODULE')
    sys.path.insert(0, str(sdk))
    sys.dont_write_bytecode = True
    dependency_state=Path(binding['hermes_home'])/'installs'/hashlib.sha256(str(sdk).encode()).hexdigest()[:16]
    with _report_pm_no_bootstrap(dependency_state=dependency_state):
        with _native_phase('SDK_IMPORT','SDK_MODULE_IMPORT_FAILED'):
            pm = importlib.import_module('pm.environments')
        activate = _native_symbol(pm, 'activate_dependencies', bodies['pm/environments.py'], sdk/'pm/environments.py')
        running = _native_symbol(pm, 'running_from_selected_environment', bodies['pm/environments.py'], sdk/'pm/environments.py')
        state_path = _native_symbol(pm,'install_state_dir',bodies['pm/environments.py'],sdk/'pm/environments.py')
        with _native_phase('SDK_IMPORT','SDK_MODULE_IMPORT_FAILED'):
            constants=importlib.import_module('hermes_constants')
        home_override=_native_symbol(constants,'get_hermes_home_override',bodies['hermes_constants.py'],sdk/'hermes_constants.py')
        _native_need(home_override() is None and state_path(sdk)==dependency_state,
                     'DEPENDENCY_ENVIRONMENT','ORIGINAL_PM_STATE_SCOPE')
        with _native_phase('DEPENDENCY_ACTIVATION','ORIGINAL_PM_ACTIVATION_FAILED'):
            activate(sdk)
    _native_need(running(sdk), 'DEPENDENCY_ENVIRONMENT', 'SELECTED_NATIVE_DEPENDENCIES_UNBOUND')
    _native_need(_native_sources(binding) == bodies, 'SDK_SOURCE', 'SDK_CHANGED_DURING_ACTIVATION')
    return binding, bodies


def _native_sender_symbols(binding, bodies):
    import importlib
    sdk = Path(binding['sdk_root'])
    symbols = {}
    for module_name, rel, names in (
        ('cron.scheduler_delivery', 'cron/scheduler_delivery.py', ('_resolve_delivery_targets',)),
        ('gateway.platforms.base', 'gateway/platforms/base.py', ('BasePlatformAdapter.extract_media',)),
        ('tools.send_message_tool', 'tools/send_message_tool.py', ('_platform_max_length', '_send_to_platform', '_send_chunks')),
        ('hermes_cli.send_cmd', 'hermes_cli/send_cmd.py', ('cmd_send',))):
        with _native_phase('SDK_IMPORT','SDK_MODULE_IMPORT_FAILED'):
            module = importlib.import_module(module_name)
        for name in names: symbols[name] = _native_symbol(module, name, bodies[rel], sdk/rel)
    with _native_phase('SDK_IMPORT','SDK_MODULE_IMPORT_FAILED'):
        config = importlib.import_module('gateway.config')
    _native_need(Path(config.__file__).absolute() == sdk/'gateway/config.py' and
        config.Platform.__module__ == 'gateway.config' and config.Platform.QQBOT.value == 'qqbot', 'SDK_ABI', 'QQ_PLATFORM_TYPE_OR_ORIGIN')
    symbols['Platform'] = config.Platform
    _native_need(_native_sources(binding) == bodies, 'SDK_SOURCE', 'SDK_CHANGED_DURING_IMPORT')
    return symbols


def _native_record_child_failure(message_path, payload, binding, closure):
    """Retain bounded child failure under the existing owner lock and exact intent.

    Original delivery.py still owns UNKNOWN/no replay; this adds no send authority.
    The first file for an intent is immutable and later failed observations do not
    overwrite it. No raw stderr/stdout/target/path is recorded.
    """
    message_path=Path(message_path)
    raw=_safe_file(message_path)
    intent_path=message_path.parent/('intent.json' if message_path.name=='message.md' else 'delivery.json')
    intent_raw=_safe_file(intent_path);intent=json.loads(intent_raw)
    _native_need(intent.get('job_id')==JOB_ID and intent.get('message_sha256')==_sha(raw)
        and _hash_value(intent.get('destination_identity')), 'CHILD_CUSTODY', 'PARENT_CHILD_SOURCE_BINDING')
    failure=payload.get('native_failure')
    _native_need(type(failure) is dict and set(failure)=={'schema','stage','predicate','exception_class',
        'raw_error_exported','first_failure_preserved','native_send_attempted','automatic_send_retry'}
        and failure['schema']=='report_native_first_failure_v1' and failure['raw_error_exported'] is False
        and failure['automatic_send_retry'] is False and failure['first_failure_preserved'] is True
        and (failure['native_send_attempted'] is None or type(failure['native_send_attempted']) is bool),
        'CHILD_PROCESS','NATIVE_CHILD_PROTOCOL_OR_EXIT')
    # Normalize via the same finite source-owned diagnostic projection.
    checked=_native_failure(ReportNativeFailure(failure['stage'],failure['predicate']))
    if checked['predicate'] != failure['predicate']:
        checked=_native_failure(ValueError(failure['predicate']),failure['stage'])
    if failure['predicate']=='UNMAPPED':
        checked=_native_failure(ValueError(),failure['stage'])
    _native_need(checked['stage']==failure['stage'] and checked['predicate']==failure['predicate']
        and failure['exception_class'] in ('ValueError','OSError','FileNotFoundError','PermissionError',
            'ImportError','ModuleNotFoundError','TypeError','TimeoutError','RuntimeError','AttributeError','OTHER'),
        'CHILD_PROCESS','NATIVE_CHILD_PROTOCOL_OR_EXIT')
    record={'schema':'report_native_child_first_failure_v1','job_id':JOB_ID,
        'intent_sha256':_sha(intent_raw),'message_sha256':_sha(raw),
        'destination_identity':intent['destination_identity'],
        'sdk_binding_sha256':digest(binding),'report_closure_sha256':digest(closure),
        'first_failure':failure,'native_send_attempted':failure['native_send_attempted'],
        'raw_error_exported':False,'automatic_send_retry':False}
    path=message_path.parent/('native_first_failure-'+_sha(intent_raw)+'.json')
    if path.exists():
        previous=json.loads(_safe_file(path))
        _native_need(set(previous)==set(record) and all(previous[k]==record[k] for k in
            ('schema','job_id','intent_sha256','message_sha256','destination_identity','sdk_binding_sha256',
             'report_closure_sha256','raw_error_exported','automatic_send_retry')),
            'CHILD_CUSTODY','PARENT_CHILD_SOURCE_BINDING')
        return previous
    _immutable(path,json_bytes(record))
    return record


def native_sender(root):
    """Resolve only the reserved job's current origin; use the installed Hermes send CLI."""
    root = Path(root)
    binding, bodies = _native_dependencies(root)
    with _report_pm_no_bootstrap('SDK_IMPORT'):
        symbols = _native_sender_symbols(binding, bodies)
    _resolve_delivery_targets = symbols['_resolve_delivery_targets']
    with _native_phase('JOB_ORIGIN','RESERVED_JOB_READ_FAILED'):
        jobs = json.loads((root/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs']
    matched = [j for j in jobs if j.get('id') == JOB_ID]
    if len(matched) != 1:
        raise ValueError('RESERVED_JOB_MISSING_OR_DUPLICATE')
    job = matched[0]
    if not job.get('enabled') or not job.get('no_agent') or job.get('script') != 'daily_report_deliver_existing.sh':
        raise ValueError('RESERVED_JOB_IDENTITY_DRIFT')
    with _report_pm_no_bootstrap('SDK_IMPORT'), _native_phase('JOB_ORIGIN','ORIGINAL_TARGET_RESOLUTION_FAILED'):
        targets = _resolve_delivery_targets(job)
    if len(targets) != 1 or targets[0].get('platform') != 'qqbot' or not targets[0].get('chat_id'):
        raise ValueError('SINGLE_QQ_ORIGIN_REQUIRED')
    target = 'qqbot:'+targets[0]['chat_id']

    def preflight(raw):
        Platform = symbols['Platform']
        _platform_max_length = symbols['_platform_max_length']
        with _report_pm_no_bootstrap('SDK_IMPORT'):
            media,cleaned=symbols['BasePlatformAdapter.extract_media'](raw.decode('utf-8'))
            cap=_platform_max_length(Platform.QQBOT)
        if media:
            raise ValueError('REPORT_TEXT_ONLY_REQUIRED')
        return _single_body_guard(raw,cleaned,cap)

    def send(path, timeout):
        env = dict(os.environ, HERMES_HOME=str(root/'09_configs/hermes'))
        code = ('import sys; sys.path.insert(0,sys.argv[1]+"/10_scripts"); '
                'from operating_report import _native_report_child; '
                '_native_report_child(sys.argv[1],sys.argv[2],sys.argv[3],sys.argv[4],sys.argv[5])')
        closure=globals().get('_QF_REPORT_CLOSURE_IDENTITY',{})
        try:
            run = subprocess.run([sys.executable,'-I','-B','-c',code,str(root),str(path),target,digest(binding),digest(closure)],
                                 capture_output=True,text=True,timeout=timeout,env=env)
            payload = json.loads(run.stdout)
            if run.returncode != 0 or not isinstance(payload,dict):
                raise ReportNativeFailure('CHILD_PROCESS','NATIVE_CHILD_PROTOCOL_OR_EXIT')
        except Exception as exc:
            predicate=('NATIVE_CHILD_TIMEOUT' if isinstance(exc,subprocess.TimeoutExpired) else
                       exc.predicate if isinstance(exc,ReportNativeFailure) else 'NATIVE_CHILD_LAUNCH_OR_READ_EXCEPTION')
            failure=_native_failure(ReportNativeFailure('CHILD_PROCESS',predicate))
            failure['native_send_attempted']=None
            payload={'success':False,'status':'UNKNOWN','native_failure':failure,'native_send_attempted':None}
        if payload.get('native_failure') is not None:
            _native_record_child_failure(path,payload,binding,closure)
        # Do not retain raw response, recipient, tokens, env or config in the derived report.
        safe = {k: payload.get(k) for k in ['success', 'skipped', 'error', 'message_id', 'delivered',
            'verified','status','unverified','verification_status','job_id','destination_identity',
            'message_sha256','full_content_proof','native_failure','native_send_attempted']}
        return safe
    send.destination_identity = digest({'platform': 'qqbot', 'target': target})
    send.preflight = preflight
    send.report_sdk_binding_sha256 = digest(binding)
    return send


def run_delivery(root, *, sender_factory=native_sender, now=lambda: datetime.now(timezone.utc),
                 sleep=time.sleep, monotonic=time.monotonic, first_active_end=FIRST_ACTIVE_END,
                 requested_correction=None):
    """Bounded pre-send retries; failures remain visible to the existing Hermes incident lane."""
    end = stamp(window_for(now())['end'])
    if end < stamp(first_active_end) or stamp(now()) < end+timedelta(minutes=5):
        return 0
    sender = None
    failures = []
    for attempt in range(1, 4):
        try:
            sender = sender_factory(root)
            break
        except Exception as exc:
            failures.append(_native_failure(exc))
            if isinstance(exc,ReportNativeFailure):
                break
            if attempt < 3:
                sleep(2)
    if sender is None:
        preflight_path=directory(root,end)/'delivery_preflight.json'
        if preflight_path.exists():
            previous=_safe_file(preflight_path)
            _immutable(directory(root,end)/'delivery_preflight_history'/(_sha(previous)+'.json'),previous)
        atomic_write(directory(root, end)/'delivery_preflight.json', json_bytes({
            'report_id': report_id(end), 'observed_at': iso(now()), 'status': 'BLOCKED_PRE_SEND',
            'attempts': len(failures), 'sent_at': None, 'reason': 'RESERVED_JOB_OR_TRANSPORT_CONFIGURATION',
            'first_failure': failures[0], 'attempt_failures':failures,
            'failure_scope':'REPORT_SENDER_ONLY_NOT_OAUTH_OR_GLOBAL_HERMES_HEALTH',
            'failure_consumer': 'existing_Hermes_no_agent_nonzero_incident_lane'}))
        print(f'日报 {report_id(end)} 投递入口未就绪，有界预检失败；尚未尝试发送。')
        return 3
    try:
        receipt = (deliver(root, sender=sender, now=now, sleep=sleep, monotonic=monotonic,
                           first_active_end=first_active_end) if not requested_correction else {'status':'NOT_DUE'})
        corrections = deliver_corrections(root,sender=sender,now=now,requested=requested_correction)
    except Exception:
        print(f'日报 {report_id(end)} 投递状态写入或校验失败；可能已尝试发送，禁止盲目重发。')
        return 4
    if receipt['status'] == 'UNKNOWN':
        print(f'日报 {report_id(end)} 发送结果未知；请核对平台回执，未标记送达且不会盲目重发。')
        return 2
    if any(row['status'] in ('UNKNOWN','BLOCKED_PRE_SEND') for row in corrections):
        print('日报修订未获绑定渠道回执或仍在发送前阻断；未盲目重发。')
        return 2
    if requested_correction and not corrections:
        print('指定修订不在当前或紧邻上一窗口的有界待投递范围。')
        return 4
    return 0 if receipt['status'] in ['SENT', 'SHADOW_LEGACY_WINDOW', 'NOT_DUE', 'ALREADY_OWNED'] else 4


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['generate', 'deliver', 'request-correction', 'reconcile-correction'], nargs='?', default='generate')
    parser.add_argument('--root', default='/opt/quant-fabric')
    parser.add_argument('--window-end')
    parser.add_argument('--revise', action='store_true')
    parser.add_argument('--output')
    parser.add_argument('--evidence-index',type=json.loads,help='Bounded evidence index reference JSON {path,sha256}; generate only')
    parser.add_argument('--source-bindings',type=json.loads,help='Explicit machine source bindings reference JSON {path,sha256}; generate only')
    parser.add_argument('--drilldown')  # Retired compatibility argument, never read or run.
    parser.add_argument('--revision',type=int)
    parser.add_argument('--expected-md-sha256')
    parser.add_argument('--deliver-requested',action='store_true')
    args = parser.parse_args(argv)
    if args.action!='generate' and (args.evidence_index is not None or args.source_bindings is not None):
        parser.error('Source inputs apply only to existing generate action')
    if args.action == 'generate':
        current = generate(args.root, end=args.window_end, revise=args.revise, output=args.output,
                           evidence_index=args.evidence_index,source_bindings=args.source_bindings)
        if not args.revise and not args.window_end:
            revise_previous_window(args.root, current_end=current['window']['end'],
                                   evidence_index=args.evidence_index,source_bindings=args.source_bindings)
    elif args.action == 'request-correction':
        if not args.window_end or not args.revision or not args.expected_md_sha256:
            parser.error('request-correction requires --window-end --revision --expected-md-sha256')
        request=request_correction(args.root,end=args.window_end,revision=args.revision,
                                   expected_md_sha256=args.expected_md_sha256)
        print(json.dumps({'request_id':request['request_id'],'report_id':request['report_id'],
                          'revision':request['revision'],'status':'REQUEST_RECORDED_NOT_SENT'}))
        if args.deliver_requested:
            return run_delivery(args.root,requested_correction=request['request_id'])
    elif args.action == 'reconcile-correction':
        if not args.window_end or not args.revision:
            parser.error('reconcile-correction requires --window-end --revision')
        print(json.dumps(reconcile_correction(args.root,end=args.window_end,revision=args.revision,
                                             sender=native_sender(args.root))))
        return 2
    else:
        return run_delivery(args.root)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
