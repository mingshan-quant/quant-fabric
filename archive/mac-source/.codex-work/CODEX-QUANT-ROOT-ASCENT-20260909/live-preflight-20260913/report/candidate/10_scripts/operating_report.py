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
    return result


def _text(value, limit=180):
    return str(value if value is not None else UNKNOWN).replace('\n', ' ').replace('\r', ' ').replace('|', '/')[:limit]


def render_markdown(report):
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
    budget_done = any(p.get('status') == 'BUDGET_COMPLETE' for p in programs)
    lines.append('- 现有研究计划预算已结清；下一计划未见绑定的 Admission/执行回执。消费者名称不证明治理已运行。'
                 if budget_done else '- 下一计划的预算与裁定：UNKNOWN。')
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
              '- Owner决定：UNKNOWN；本报告不新增预算、任务或交易授权。', '', '## 数据与证据']
    if report['gaps'] or not report['coverage_complete']:
        lines.append('- 源覆盖不完整；缺失项保持 UNKNOWN，不以新生成时间刷新旧证据。')
    lines.append(f"- 计划状态源时点：{_text(state.get('programs_source_at'))}。")
    lines.append('- 无人值守云端发布能力：UNKNOWN；当前会话上传不代证 Hub 后台授权。')
    lines.append(f"- Root {_text(report['identities']['root']['version'])}；报告 schema {SCHEMA}；"
                 '交付 R3。研究计划、Worker 和引擎版本分别记录，不代表 Root 升降级。')
    lines.append(f"- 完整入口：`04_reports/operating_daily/{report['report_id']}/current.json`；"
                 'JSON 保存源水位、事件身份、历史样本期、迟到补正与缺口。')
    if 'seven_dimensions' in report:
        from reporting_dimensions import render_dimensions
        lines.insert(5, render_dimensions(report))
    return '\n'.join(lines)+'\n'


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
        if report['report_id'] != report_id(end) or report['window'] != window_for(end) or report['schema_version'] != SCHEMA:
            return None
        sealed = json.loads((folder/'seal.json').read_bytes())
        if report.get('seal') != sealed or sealed.get('report_id') != report_id(end) or sealed.get('window') != window_for(end):
            return None
        if pointer.get('source_identity') != report['source_identity']:
            return None
        if contents['md'].decode() != render_markdown(report):
            return None
        return report, contents['md'], pointer
    except (OSError, ValueError, KeyError, TypeError):
        return None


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
    return digest(facts)


def generate(root, *, end=None, now=None, revise=False, collector=collect_snapshot, output=None,
             if_changed=False, existing_only=False, publish_compat=True):
    real_clock = now is None
    now = stamp(now or datetime.now(timezone.utc))
    end = stamp(end or window_for(now)['end'])
    if now < end:
        raise ValueError('CANNOT_SEAL_FUTURE')
    folder = directory(root, end)
    with locked(folder/'generation.lock'):
        ready = read_ready(folder, end)
        if existing_only and ready is None:
            raise ValueError('PREVIOUS_REPORT_NOT_READY')
        sealed = seal(folder, end, now)
        if ready and not revise:
            return ready[0]
        snapshot = collector(root, window_end=end, observed_at=now)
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
        atomic_write(folder/'current.json', json_bytes(pointer))
        legacy = Path(output) if output else Path(root)/'04_reports'/f'daily_report_{end.astimezone(BJT):%Y%m%d}.md'
        if publish_compat and end >= stamp(FIRST_ACTIVE_END):
            atomic_write(legacy, markdown)
        return report


def revise_previous_window(root, *, current_end, now=None, collector=collect_snapshot):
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
                               if_changed=True, existing_only=True, publish_compat=False)
            receipt.update(status='CHECKED', revision=revised['revision'],
                           closed_fact_sha256=closed_fact_identity(revised), source_identity=revised['source_identity'])
    except Exception:
        receipt.update(status=UNKNOWN, reason='PREVIOUS_WINDOW_LOCK_SOURCE_OR_PUBLICATION_UNAVAILABLE')
    try:
        atomic_write(directory(root, current_end)/'previous_window_revision.json', json_bytes(receipt))
    except OSError:
        print('Previous-window revision check receipt unavailable; current report remains published.', file=sys.stderr)
    return receipt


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


def native_sender(root):
    """Resolve only the reserved job's current origin; use the installed Hermes send CLI."""
    root = Path(root)
    hermes_root = root/'06_services/hermes/hermes-agent'
    sys.path.insert(0, str(hermes_root))
    from cron.scheduler_delivery import _resolve_delivery_targets
    jobs = json.loads((root/'09_configs/hermes/cron/jobs.json').read_bytes())['jobs']
    matched = [j for j in jobs if j.get('id') == JOB_ID]
    if len(matched) != 1:
        raise ValueError('RESERVED_JOB_MISSING_OR_DUPLICATE')
    job = matched[0]
    if not job.get('enabled') or not job.get('no_agent') or job.get('script') != 'daily_report_deliver_existing.sh':
        raise ValueError('RESERVED_JOB_IDENTITY_DRIFT')
    targets = _resolve_delivery_targets(job)
    if len(targets) != 1 or targets[0].get('platform') != 'qqbot' or not targets[0].get('chat_id'):
        raise ValueError('SINGLE_QQ_ORIGIN_REQUIRED')
    target = 'qqbot:'+targets[0]['chat_id']

    def send(path, timeout):
        env = dict(os.environ, HERMES_HOME=str(root/'09_configs/hermes'))
        run = subprocess.run([str(hermes_root/'venv/bin/hermes'), 'send', '--to', target,
                              '--file', str(path), '--json'], capture_output=True, text=True,
                             timeout=timeout, env=env)
        payload = json.loads(run.stdout)
        if run.returncode != 0 or not isinstance(payload, dict):
            return {'success': False}
        # Do not retain raw response, recipient, tokens, env or config in the derived report.
        return {k: payload.get(k) for k in ['success', 'skipped', 'error', 'message_id', 'delivered',
                                           'verified', 'status', 'unverified', 'verification_status']}
    send.destination_identity = digest({'platform': 'qqbot', 'target': target})
    return send


def run_delivery(root, *, sender_factory=native_sender, now=lambda: datetime.now(timezone.utc),
                 sleep=time.sleep, monotonic=time.monotonic, first_active_end=FIRST_ACTIVE_END):
    """Bounded pre-send retries; failures remain visible to the existing Hermes incident lane."""
    end = stamp(window_for(now())['end'])
    if end < stamp(first_active_end) or stamp(now()) < end+timedelta(minutes=5):
        return 0
    sender = None
    for attempt in range(1, 4):
        try:
            sender = sender_factory(root)
            break
        except Exception:
            if attempt < 3:
                sleep(2)
    if sender is None:
        atomic_write(directory(root, end)/'delivery_preflight.json', json_bytes({
            'report_id': report_id(end), 'observed_at': iso(now()), 'status': 'BLOCKED_PRE_SEND',
            'attempts': 3, 'sent_at': None, 'reason': 'RESERVED_JOB_OR_TRANSPORT_CONFIGURATION',
            'failure_consumer': 'existing_Hermes_no_agent_nonzero_incident_lane'}))
        print(f'日报 {report_id(end)} 投递入口未就绪，3次有界预检失败；尚未尝试发送。')
        return 3
    try:
        receipt = deliver(root, sender=sender, now=now, sleep=sleep, monotonic=monotonic,
                          first_active_end=first_active_end)
    except Exception:
        print(f'日报 {report_id(end)} 投递状态写入或校验失败；可能已尝试发送，禁止盲目重发。')
        return 4
    if receipt['status'] == 'UNKNOWN':
        print(f'日报 {report_id(end)} 发送结果未知；请核对平台回执，未标记送达且不会盲目重发。')
        return 2
    return 0 if receipt['status'] in ['SENT', 'SHADOW_LEGACY_WINDOW', 'NOT_DUE', 'ALREADY_OWNED'] else 4


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['generate', 'deliver'], nargs='?', default='generate')
    parser.add_argument('--root', default='/opt/quant-fabric')
    parser.add_argument('--window-end')
    parser.add_argument('--revise', action='store_true')
    parser.add_argument('--output')
    parser.add_argument('--drilldown')  # Retired compatibility argument, never read or run.
    args = parser.parse_args(argv)
    if args.action == 'generate':
        current = generate(args.root, end=args.window_end, revise=args.revise, output=args.output)
        if not args.revise and not args.window_end:
            revise_previous_window(args.root, current_end=current['window']['end'])
    else:
        return run_delivery(args.root)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
