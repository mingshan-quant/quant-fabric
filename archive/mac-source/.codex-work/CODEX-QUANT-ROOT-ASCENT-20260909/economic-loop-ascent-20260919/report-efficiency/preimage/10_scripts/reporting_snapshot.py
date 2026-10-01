"""Read-only operating projection. No registry writes, refresh calls or model calls."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

BJT = ZoneInfo("Asia/Shanghai")
SCHEMA = "operating_snapshot_v2"
UNKNOWN = "UNKNOWN"
DEVELOPMENT_TASKS = (
    'root-ascent-20260909-carry-001',
    'root-ascent-20260909-carry-001-r1',
    'root-ascent-20260909-carry-001-r1-compat1',
    'root-ascent-20260909-v7-baseline-001',
    'root-ascent-20260909-v8-direction-control-001',
    'root-ascent-20260909-v8-direction-control-001-io-repair1',
    'root-ascent-20260909-v10-calendar-control-001',
)
CONTROL_ATTEMPT_TASKS = ('root-ascent-20260909-v10-calendar-control-001',)
PAIRED_SAMPLE = 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS'


def read_paired_receipts(root, observed):
    """Reuse the Hub's authenticated, recomputing consumer, never producer summaries.

    This does not call observer_candidate, authorize a task, or read arbitrary
    performance payloads. Expired/disabled registered programs remain reportable.
    """
    root = Path(root).resolve()
    path = root / '09_configs/research_programs_v1.json'
    source = {'path': str(path), 'status': UNKNOWN, 'source_observed_at': iso(observed),
        'scope': 'HASH_BOUND_REGISTERED_MISSION_PAIRED_DEVELOPMENT_RECEIPTS',
        'coverage': 'CURRENT_REGISTRY_NOT_ALL_HISTORICAL_PROGRAMS', 'programs': []}
    started = time.monotonic()
    events = {}
    try:
        with path.open('rb') as stream:
            raw = stream.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError('PAIRED_REGISTRY_SIZE')
        registry = json.loads(raw)
        refs = registry.get('programs')
        if registry.get('schema_version') != 'governed_research_program_registry_v1' or not isinstance(refs, list) or len(refs) > 64:
            raise ValueError('PAIRED_REGISTRY_SCHEMA_OR_LIMIT')
        source.update(sha256=hashlib.sha256(raw).hexdigest(), registry_entries=len(refs))
        seen = {}
        for ref in refs:
            p = (root / ref['path']).resolve(strict=True)
            p.relative_to(root / '11_packages/research_programs')
            with p.open('rb') as stream:
                raw = stream.read(1024 * 1024 + 1)
            if len(raw) > 1024 * 1024 or hashlib.sha256(raw).hexdigest() != ref['sha256']:
                raise ValueError('PAIRED_PROGRAM_HASH_OR_LIMIT')
            program = json.loads(raw)
            if program.get('execution_task_type') != 'research_paired_calibration':
                continue
            if program.get('parent_mission', program.get('owner_contract')) != MISSION:
                continue
            if program.get('sample_class') != PAIRED_SAMPLE or any(program.get(k) is not True for k in
                    ('research_only', 'no_real_funds', 'no_automatic_promotion')):
                raise ValueError('PAIRED_NOT_DEVELOPMENT')
            pid = program['program_id']
            if pid in seen:
                if seen[pid] != ref['sha256']:
                    raise ValueError('PAIRED_CONFLICTING_PROGRAM_REVISION')
                continue
            seen[pid] = ref['sha256']
            if len(seen) > 4 or time.monotonic() - started > 40:
                raise ValueError('PAIRED_READER_BUDGET')
            from research_program_controller import program_runtime
            selection, receipts = program_runtime(program, root, deadline_monotonic=started + 40)
            source['programs'].append({'program_id': pid, 'path': str(p), 'sha256': ref['sha256'],
                                      'status': selection['status']})
            for trial_id, receipt in receipts.items():
                outcome = receipt['development_interpretation']
                # These fields are returned only after Hub attestation/claim checks
                # and core.verify_report. Reading mutable research_program_state is insufficient.
                identity = {k: receipt[k] for k in ('task_id', 'claim_id', 'research_program_id', 'trial_id')}
                if identity['research_program_id'] != pid or identity['trial_id'] != trial_id or not all(identity.values()):
                    raise ValueError('PAIRED_RECEIPT_IDENTITY')
                received, committed = iso(receipt['received_at']), iso(receipt['committed_at'])
                if stamp(committed) < stamp(received) or stamp(received) > stamp(observed):
                    raise ValueError('PAIRED_RECEIPT_CLOCK')
                seq = receipt['kernel_commit_seq']
                if type(seq) is not int or seq <= 0:
                    raise ValueError('PAIRED_RECEIPT_SEQUENCE')
                event = {'event_id': 'paired:' + digest(identity), 'identity': identity,
                    'kind': 'paired_development_receipt', 'event_time': received, 'received_at': received,
                    'committed_at': committed, 'commit_seq': seq, 'payload_sha256': receipt['sha256'],
                    'event_time_semantics': 'AUTHENTICATED_RESULT_RECEIPT_NOT_EXECUTION_END',
                    'economic_level': 'DEVELOPMENT_ONLY', 'status': outcome['status'],
                    'independent_mechanism_increment': False, 'formal_acceptance': False,
                    'receipt_identity': {k: receipt.get(k, UNKNOWN) for k in ('receipt_task_id', 'receipt_claim_id')},
                    'evidence_ref': {k: receipt.get(k) for k in ('path', 'sha256', 'evidence_id')},
                    'program_sha256': ref['sha256']}
                if outcome['status'] == 'COMPLETED':
                    if outcome.get('recomputed') is not True or outcome.get('classification') != PAIRED_SAMPLE:
                        raise ValueError('PAIRED_NOT_RECOMPUTED')
                    envelope = outcome['report']
                    result = envelope['result']
                    if envelope['result_sha256'] != outcome['result_sha256'] or result.get('classification') != PAIRED_SAMPLE or any(
                            result.get(k) is not False for k in ('formal_acceptance', 'independent_mechanism_increment', 'native_freqtrade_export', 'live_execution')):
                        raise ValueError('PAIRED_RESULT_BOUNDARY')
                    event['paired_cashflow'] = {'result_sha256': outcome['result_sha256'],
                        'recomputed': True, 'arms': result['quality']['arms'],
                        'event_count': result['quality']['events'],
                        'legs_per_arm': result['quality']['legs_per_arm'],
                        'unit': 'USDT', 'trade_fill_status': 'THEORETICAL_NOT_BROKER_FILLS',
                        'cases': {k: {field: result['cases'][k][field] for field in
                            ('arm_totals', 'second_minus_first_net', 'reconciled_exactly')} for k in ('base', 'stress')}}
                elif outcome.get('economic_evidence') is not False:
                    raise ValueError('PAIRED_FAILURE_NOT_ECONOMIC_REJECT')
                previous = events.get(event['event_id'])
                if previous and previous.get('paired_cashflow') != event.get('paired_cashflow'):
                    raise ValueError('PAIRED_CONFLICTING_RECEIPTS')
                if previous is None or seq < previous['commit_seq']:
                    events[event['event_id']] = event
        source.update(status='READ', selected_programs=len(seen), outcome_count=len(events))
        return sorted(events.values(), key=lambda e: e['commit_seq']), source
    except Exception as exc:
        # Missing/old consumer, bad custody, or computation failure is observable
        # UNKNOWN, never zero valid results and never a reason to suppress the daily.
        source.update(status=UNKNOWN, reason='PAIRED_CONSUMER_UNAVAILABLE_OR_VERIFICATION_FAILED',
                      error_class=type(exc).__name__)
        return [], source
    finally:
        source['runtime_ms'] = round((time.monotonic() - started) * 1000, 3)


def stamp(value):
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        parsed = datetime.fromtimestamp(value, timezone.utc)
    else:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("NAIVE_TIMESTAMP")
    return parsed.astimezone(timezone.utc)


def iso(value):
    return stamp(value).isoformat()


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def digest(value):
    return hashlib.sha256(json_bytes(value)).hexdigest()


def window_for(now):
    local = stamp(now).astimezone(BJT)
    end = local.replace(hour=6, minute=0, second=0, microsecond=0)
    if local < end:
        end -= timedelta(days=1)
    return {"timezone": "Asia/Shanghai", "start": iso(end-timedelta(days=1)),
            "end": iso(end), "interval": "[start,end)"}


def report_id(end):
    dt = stamp(end).astimezone(BJT)
    if (dt.hour, dt.minute, dt.second, dt.microsecond) != (6, 0, 0, 0):
        raise ValueError("WINDOW_END_MUST_BE_0600_BJT")
    return "qf-daily-" + dt.strftime("%Y%m%d") + "-bj0600"


def _get(data, path, default=None):
    for key in path.split("."):
        if not isinstance(data, dict) or key not in data:
            return default
        data = data[key]
    return data


def _read_projection(root, relative, observed):
    path = root / relative
    source = {"path": str(path), "source_observed_at": iso(observed), "status": UNKNOWN}
    try:
        with path.open("rb") as stream:
            raw = stream.read(4*1024*1024+1)
        if len(raw) > 4*1024*1024:
            raise ValueError("SIZE_LIMIT")
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("NOT_OBJECT")
        source.update(status="READ", sha256=hashlib.sha256(raw).hexdigest(),
                      source_generated_at=data.get("generated_at", data.get("timestamp", UNKNOWN)))
        return data, source
    except (OSError, ValueError):
        source["reason"] = "MISSING_INVALID_OR_OVERSIZE"
        return {}, source


def read_delivery_health(root, observed):
    """Optional Newton-owned API. No queue imports, retries, sends, ACKs or pyc writes."""
    path = Path(root)/'10_scripts/owner_attention_gate.py'
    source = {'path': str(path), 'source_observed_at': iso(observed), 'status': UNKNOWN}
    unknown = {'status': UNKNOWN, 'counts': None, 'counts_lower_bound': None, 'counts_complete': False,
               'records': [], 'automatic_resend_allowed': False, 'confirmed_sent_receipt': False,
               'reason': 'OPTIONAL_DELIVERY_READER_UNAVAILABLE'}
    try:
        raw = path.read_bytes()
        source['sha256'] = hashlib.sha256(raw).hexdigest()
        # Load the reviewed local API without importlib's __pycache__ side effect.
        module = {'__name__': '_qf_reporting_owner_attention', '__file__': str(path)}
        exec(compile(raw, str(path), 'exec'), module)
        value = module['read_owner_delivery_failures'](Path(root), row_limit=20, timeout_seconds=1.0)
        if not isinstance(value, dict) or value.get('status') not in ['OK', 'PARTIAL', UNKNOWN]:
            raise ValueError('INVALID_OPTIONAL_READER_RESULT')
        safe = {k: value.get(k) for k in ['schema_version', 'observed_at', 'status', 'counts',
                'counts_lower_bound', 'counts_complete', 'records_truncated', 'unattributed_terminal_count',
                'reader_fingerprint', 'automatic_resend_allowed', 'confirmed_sent_receipt', 'reason']}
        for key in ['counts', 'counts_lower_bound']:
            counts = safe[key]
            if counts is not None:
                safe[key] = {k: counts[k] for k in ['failed', 'unknown', 'unresolved_total']}
                if any(type(n) is not int or n < 0 for n in safe[key].values()):
                    raise ValueError('INVALID_DELIVERY_COUNTS')
        safe['records'] = []
        for record in value.get('records', [])[:20]:
            row = {k: record.get(k) for k in ['execution_id', 'job_id', 'native_status', 'native_store',
                   'queued_at', 'finished_at', 'payload_sha256', 'payload_hash_status',
                   'output_ref_status', 'delivery_claim', 'automatic_resend_allowed']}
            row['cron_output_refs'] = [{k: ref.get(k) for k in ['path', 'sha256', 'binding', 'hash_status']}
                                      for ref in record.get('cron_output_refs', [])[:3]]
            safe['records'].append(row)
        safe['source'] = {k: value.get('source', {}).get(k) for k in
                          ['deliveries_db', 'executions_db', 'sqlite_mode', 'query_only', 'coverage']}
        source.update(status=safe['status'], source_generated_at=safe.get('observed_at') or UNKNOWN,
                      reader_fingerprint=safe.get('reader_fingerprint') or UNKNOWN)
        return safe, source
    except Exception:
        return unknown, source


# JSON1 projects only allowlisted fields. Payload stdout, env, configs and tokens never leave SQLite.
FIELDS = {
    "task_id": "$.task_id", "timestamp": "$.timestamp", "status": "$.status",
    "result_id": "$.result_id", "completed_at": "$.completed_at", "claimed_at": "$.claimed_at",
    "running_at": "$.running_at", "claim_id": "$.claim_id", "node_id": "$.node_id",
    "stale_at": "$.stale_at", "result_status": "$.result_status",
    "engine_execution_proven": "$.engine_execution_proven", "closure_reason": "$.closure_reason",
    "charged_attempts": "$.charged_attempts", "automatic_retry_authorized": "$.automatic_retry_authorized",
    "target_node": "$.target_node", "task_type": "$.task_type",
    "research_only": "$.params.research_only", "research_program_id": "$.params.research_program_id",
    "created_at": "$.details.created_at", "engine_started": "$.details.engine_started",
    "economic_outcome": "$.details.economic_outcome", "status_ok": "$.details.status_ok",
    "runtime": "$.producer_attestation.runtime_identity",
    "attested": "$.producer_attestation.runtime_identity_match",
    "result_claim_id": "$.producer_attestation.lineage.claim_id",
    "evidence_id": "$.details.evidence_id",
    "run_end": "$.details.structured_backtest_result.native_execution_conformance.report.native_settings.backtest_run_end_ts",
    "run_id": "$.details.structured_backtest_result.native_execution_conformance.report.observed.run_id",
    "runtime_version": "$.details.structured_backtest_result.native_execution_conformance.report.observed.runtime_version",
    "sample_period": "$.details.structured_backtest_result.timerange",
    "cashflow_status": "$.details.structured_backtest_result.trade_cashflow_evidence.status",
    "cashflow_class": "$.details.structured_backtest_result.trade_cashflow_evidence.evidence_class",
    "cashflow_sha256": "$.details.structured_backtest_result.trade_cashflow_evidence.canonical_sha256",
    "cashflow_count": "$.details.structured_backtest_result.trade_cashflow_evidence.count.observed",
    "net": "$.details.structured_backtest_result.trade_cashflow_evidence.totals.net_after_slippage",
    "stress_net": "$.details.structured_backtest_result.trade_cashflow_evidence.totals.stress_net",
    "funding": "$.details.structured_backtest_result.trade_cashflow_evidence.totals.funding_pnl",
}


MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
# Legacy task has no parent_mission. Bind the reviewed task AND input, never a name prefix.
LEGACY_DISCOVERY_INPUTS = {
    'hermes-cross-asset-blind-hypothesis-20260912-003':
        'd2aa4edf66a7a5bc15ebd7e836ea96822444de026599ebce44974d84287de477',
}
NON_ECONOMIC_FIELDS = {k: FIELDS[k] for k in (
    'task_id', 'task_type', 'timestamp', 'status', 'result_id', 'completed_at',
    'claimed_at', 'running_at', 'claim_id', 'target_node', 'result_status')}
NON_ECONOMIC_FIELDS.update(parent_mission='$.params.parent_mission',
    authorization_scope='$.params.authorization_scope',
    input_sha256='$.params.input_artifact.source_artifact_sha256')


def non_economic_kind(row):
    bound = row.get('parent_mission') == MISSION
    if row.get('task_type') == 'deepseek_harness_blind_hypothesis':
        bound = bound or (row.get('task_id') in LEGACY_DISCOVERY_INPUTS and
                          row.get('input_sha256') == LEGACY_DISCOVERY_INPUTS[row['task_id']])
        return 'discovery_task' if bound else None
    if (bound and row.get('task_type') == 'deepseek_harness_attestation' and
            row.get('authorization_scope') == 'read_only_diagnostic_no_model_no_trade'):
        return 'readonly_attestation'
    return None


def _projection_sql(fields):
    # Multi-path JSON1 parses each large payload once, without selecting its body.
    return "json_extract(o.payload_json," + ','.join("'"+p+"'" for p in fields.values()) + ')'


def _projection_row(fields, raw):
    values = json.loads(raw)
    if not isinstance(values, list) or len(values) != len(fields):
        raise ValueError('PROJECTION_SHAPE')
    # Preserve single-path JSON1 scalar boolean and object/text conventions.
    return {key: int(value) if isinstance(value, bool) else
            json.dumps(value, ensure_ascii=False, separators=(',', ':')) if isinstance(value, (dict, list)) else value
            for key, value in zip(fields, values)}


def _read_canonical_once(root, observed, *, row_limit=20000, timeout_seconds=15):
    path = root / "14_ledgers/v8_canonical_core.sqlite3"
    source = {"path": str(path), "source_observed_at": iso(observed), "status": UNKNOWN,
              "coverage": "canonical_core_only_no_legacy_bootstrap_assumption",
              "projection_mode": "SINGLE_JSON1_PARSE_ALLOWLISTED_PATHS",
              "read_budget": {"timeout_seconds": timeout_seconds, "row_limit": row_limit}}
    conn = None
    stage = 'OPEN_READ_ONLY_DATABASE'
    started = time.monotonic()
    deadline = started+timeout_seconds
    stage_marks = [('OPEN_READ_ONLY_DATABASE', started)]
    def mark_stage(name):
        stage_marks.append((name, time.monotonic()))
        return name
    try:
        conn = sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=1)
        conn.execute("PRAGMA query_only=ON")
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        conn.execute("BEGIN")
        stage = mark_stage('READ_SNAPSHOT_WATERMARK')
        first = conn.execute("SELECT created_at FROM commits ORDER BY commit_seq LIMIT 1").fetchone()
        last = conn.execute("SELECT commit_seq,commit_sha256,created_at FROM commits ORDER BY commit_seq DESC LIMIT 1").fetchone()
        epoch = conn.execute("SELECT value FROM kernel_meta WHERE key='writer_epoch'").fetchone()
        source.update(first_commit_at=first[0] if first else UNKNOWN,
                      watermark={"commit_seq": last[0], "commit_sha256": last[1], "created_at": last[2]} if last else None,
                      writer_epoch=epoch[0] if epoch else UNKNOWN)
        # Read ONLY task metadata first. Performance extraction below is SQL-filtered to the
        # Owner-authorized development attempts and their current discovery declarations.
        marks = ','.join('?' for _ in DEVELOPMENT_TASKS)
        stage = mark_stage('READ_DEVELOPMENT_DECLARATIONS')
        metadata = conn.execute(
            "SELECT json_extract(payload_json,'$.task_id'),"
            "json_extract(payload_json,'$.params.candidate_stage'),"
            "json_extract(payload_json,'$.params.evidence_authority_class'),"
            "json_extract(payload_json,'$.task_type') FROM outbox WHERE ledger_path=?"
            " AND json_extract(payload_json,'$.task_id') IN ("+marks+") ORDER BY commit_seq DESC,ordinal DESC",
            (str(root/'14_ledgers/tasks.jsonl'), *DEVELOPMENT_TASKS))
        declarations = {}
        for task_id, stage, authority, task_type in metadata:
            declarations.setdefault(task_id, (stage, authority, task_type))
        authorized = [task_id for task_id, declaration in declarations.items() if declaration == (
            'discovery', 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS', 'freqtrade_min_backtest')]
        source.update(performance_scope='CURRENT_MISSION_EXPOSED_DEVELOPMENT_ONLY',
                      authorized_task_ids=sorted(authorized), other_scopes='UNKNOWN_NOT_READ')
        if not authorized:
            source['reason'] = 'NO_AUTHORIZED_DEVELOPMENT_SCOPE'
        select = _projection_sql(FIELDS)
        rows = []
        query = ("SELECT o.commit_seq,o.ordinal,o.ledger_path,o.payload_sha256,c.created_at,"+select+
                 " FROM outbox o JOIN commits c USING(commit_seq)"
                 " WHERE o.ledger_path IN (?,?) AND json_extract(o.payload_json,'$.task_id') IN ("+
                 ','.join('?' for _ in authorized)+") ORDER BY o.commit_seq DESC,o.ordinal DESC LIMIT ?")
        stage = mark_stage('READ_DEVELOPMENT_ROWS')
        for values in conn.execute(query, (str(root/"14_ledgers/tasks.jsonl"),
                                          str(root/"14_ledgers/results.jsonl"), *authorized, row_limit+1)):
            if len(rows) == row_limit:
                raise ValueError("ROW_LIMIT")
            seq, ordinal, ledger, sha, committed, projected = values
            row = _projection_row(FIELDS, projected)
            if stamp(committed) > stamp(observed):
                continue
            row.update(commit_seq=seq, ordinal=ordinal, ledger=Path(ledger).name,
                       payload_sha256=sha, committed_at=committed)
            if isinstance(row.get("runtime"), str):
                row["runtime"] = json.loads(row["runtime"])
            rows.append(row)
        source.update(status="READ", selected_rows=len(rows), selection_sha256=digest(rows))
        # Separate metadata-only query: no discovery output or performance fields are read.
        fields = _projection_sql(NON_ECONOMIC_FIELDS)
        query = ("SELECT o.commit_seq,o.ordinal,o.payload_sha256,c.created_at,"+fields+
                 " FROM outbox o JOIN commits c USING(commit_seq) WHERE o.ledger_path=?"
                 " AND json_extract(o.payload_json,'$.task_type') IN (?,?)"
                 " ORDER BY o.commit_seq DESC,o.ordinal DESC LIMIT ?")
        latest = {}
        history = []
        stage = mark_stage('READ_NON_ECONOMIC_METADATA')
        for index, values in enumerate(conn.execute(query, (str(root/'14_ledgers/tasks.jsonl'),
                'deepseek_harness_blind_hypothesis', 'deepseek_harness_attestation', row_limit+1))):
            if index == row_limit:
                raise ValueError('NON_ECONOMIC_ROW_LIMIT')
            seq, ordinal, sha, committed, projected = values
            if stamp(committed) > stamp(observed):
                continue
            row = _projection_row(NON_ECONOMIC_FIELDS, projected)
            row.update(commit_seq=seq, ordinal=ordinal, ledger='tasks.jsonl',
                       payload_sha256=sha, committed_at=committed)
            latest.setdefault(row.get('task_id'), row)
            history.append(row)
            if len(latest) > row_limit:
                raise ValueError('NON_ECONOMIC_ROW_LIMIT')
        bound_ids = {row['task_id'] for row in latest.values() if non_economic_kind(row)}
        extra = [row for row in history if row.get('task_id') in bound_ids]
        rows.extend(extra)
        source.update(non_economic_scope='EXPLICIT_MISSION_OR_REVIEWED_LEGACY_INPUT',
                      selected_rows=len(rows), selection_sha256=digest(rows),
                      non_economic_unbound_task_count=sum(not bool(non_economic_kind(r)) for r in latest.values()))
        return sorted(rows, key=lambda row: (row['commit_seq'], row['ordinal'])), source
    except (sqlite3.Error, OSError, ValueError, TypeError) as exc:
        source['status'] = UNKNOWN
        source['error_class'] = type(exc).__name__
        source['sqlite_errorname'] = getattr(exc, 'sqlite_errorname', None)
        source['bounded_timeout_seconds'] = timeout_seconds
        source['failure_stage'] = stage
        source['failure_reason'] = ('CANONICAL_READ_TIME_BUDGET_EXCEEDED'
            if source['sqlite_errorname'] == 'SQLITE_INTERRUPT' and time.monotonic() >= deadline
            else 'CANONICAL_ROW_LIMIT_EXCEEDED' if isinstance(exc, ValueError) and str(exc) in ('ROW_LIMIT', 'NON_ECONOMIC_ROW_LIMIT')
            else 'CANONICAL_DATABASE_UNAVAILABLE' if stage == 'OPEN_READ_ONLY_DATABASE'
            else 'CANONICAL_QUERY_OR_PROJECTION_INVALID')
        source["reason"] = "CANONICAL_READ_FAILED_OR_BOUNDED_LIMIT"
        return [], source
    finally:
        ended = time.monotonic()
        source['read_elapsed_ms'] = round((ended-started)*1000, 3)
        source['stage_trace'] = [name for name, _ in stage_marks]
        source['stage_elapsed_ms'] = {
            stage_marks[i][0]: round((stage_marks[i+1][1]-stage_marks[i][1])*1000, 3)
            for i in range(len(stage_marks)-1)
        }
        if stage_marks:
            source['stage_elapsed_ms'][stage_marks[-1][0]] = round((ended-stage_marks[-1][1])*1000, 3)
        if conn is not None:
            conn.close()



def read_canonical(root, observed, *, row_limit=20000, timeout_seconds=15, attempts=2):
    """Seal-time canonical read with ONE bounded retry on the transient timeout class.

    R41 root cause: a single seal-time stall exceeded the 15s budget (transient,
    cause not fully attributable from retained evidence).  Retry ONLY when the
    failure class is the bounded-time interrupt; row-limit, unavailable-database
    and invalid-query classes are never retried.  Attempt history and per-stage
    elapsed times are recorded for future attribution.
    """
    history = []
    rows, source = [], {}
    for attempt in range(1, max(1, attempts)+1):
        rows, source = _read_canonical_once(root, observed, row_limit=row_limit,
                                            timeout_seconds=timeout_seconds)
        history.append({"attempt": attempt, "status": source.get("status"),
                        "failure_reason": source.get("failure_reason"),
                        "failure_stage": source.get("failure_stage"),
                        "read_elapsed_ms": source.get("read_elapsed_ms")})
        if source.get("status") == "READ":
            source["attempts"] = attempt
            source["attempt_history"] = history
            source["bounded_retry"] = ("NOT_NEEDED" if attempt == 1
                                       else "SINGLE_RETRY_ON_TIME_BUDGET_EXCEEDED")
            return rows, source
        if source.get("failure_reason") != "CANONICAL_READ_TIME_BUDGET_EXCEEDED":
            break
    source["attempts"] = len(history)
    source["attempt_history"] = history
    source["bounded_retry"] = ("EXHAUSTED" if source.get("failure_reason") == "CANONICAL_READ_TIME_BUDGET_EXCEEDED"
                               else "NOT_APPLICABLE")
    return rows, source


def project_events(rows):
    events, tasks, gaps = [], {}, []
    for row in rows:
        if row['ledger'] == 'tasks.jsonl' and row.get('task_id'):
            tasks[row['task_id']] = row
    for row in rows:
        if row['ledger'] != 'results.jsonl':
            continue
        task = tasks.get(row.get('task_id'), {})
        research = task.get('task_type') == 'freqtrade_min_backtest' and row.get('task_id') in DEVELOPMENT_TASKS
        if not research:
            continue
        kind, event_time = 'research_run', row.get('run_end')
        if row.get('engine_started') == 0 and row.get('economic_outcome') == 0:
            kind, event_time = 'engineering_failure', row.get('created_at')
        try:
            ended, received = stamp(event_time), stamp(row['timestamp'])
            if ended > received+timedelta(seconds=2):
                raise ValueError('RUN_END_AFTER_RECEIPT')
            if kind == 'research_run' and (not row.get('run_id') or row.get('attested') != 1):
                raise ValueError('UNBOUND_RUN')
        except (ValueError, TypeError, OverflowError, OSError):
            gaps.append({"task_id": row.get('task_id'), "reason": "UNKNOWN_RUN_END_OR_IDENTITY",
                         "commit_seq": row['commit_seq'], "received_at": row.get('timestamp'),
                         "committed_at": row['committed_at']})
            continue
        claim = row.get('result_claim_id') or task.get('claim_id')
        if not claim:
            gaps.append({"task_id": row.get('task_id'), "reason": "UNKNOWN_CLAIM_IDENTITY", "received_at": row.get('timestamp'),
                         "committed_at": row['committed_at']})
            continue
        key = {'task_id': row['task_id'], 'claim_id': claim,
               'run_id': row.get('run_id') or row.get('result_id'), 'kind': kind}
        if not key['run_id']:
            gaps.append({"task_id": row.get('task_id'), "reason": "UNKNOWN_RESULT_IDENTITY", "received_at": row.get('timestamp'),
                         "committed_at": row['committed_at']})
            continue
        event = {"event_id": digest(key), "identity": key, "kind": kind,
                 "event_time": iso(ended), "received_at": iso(received),
                 "committed_at": row['committed_at'], "commit_seq": row['commit_seq'],
                 "payload_sha256": row['payload_sha256'], "evidence_id": row.get('evidence_id'),
                 "scope": {"research_program": task.get('research_program_id') or UNKNOWN,
                           "worker": _get(row.get('runtime') or {}, 'worker_version', UNKNOWN),
                           "engine": row.get('runtime_version') or UNKNOWN},
                 "sample_period": row.get('sample_period') or UNKNOWN,
                 "economic_level": "DEVELOPMENT_ONLY" if row.get('cashflow_class') == 'development' else UNKNOWN,
                 "independent_acceptance": UNKNOWN,
                 "economic": {"status": row.get('cashflow_status') or UNKNOWN,
                              "cashflow_sha256": row.get('cashflow_sha256') or UNKNOWN,
                              "trades": row.get('cashflow_count'), "net_usdt": row.get('net'),
                              "stress_net_usdt": row.get('stress_net'), "funding_usdt": row.get('funding')},
                 "is_live_account_profit": False}
        if event['economic']['status'] != 'VALID':
            for name in ['trades', 'net_usdt', 'stress_net_usdt', 'funding_usdt']:
                event['economic'][name] = None
        events.append(event)
    active = []
    for task in tasks.values():
        kind = non_economic_kind(task)
        if kind and task.get('status') in {'completed', 'failed'}:
            try:
                ended = stamp(task.get('completed_at'))
                received = stamp(task.get('timestamp'))
                if ended > received+timedelta(seconds=2) or not task.get('result_id') or not task.get('claim_id'):
                    raise ValueError('UNBOUND_TERMINATION')
                identity = {k: task[k] for k in ('task_id', 'claim_id', 'result_id')}
                identity['kind'] = kind
                events.append({'event_id': digest(identity), 'identity': identity, 'kind': kind,
                    'status': task['status'], 'result_status': task.get('result_status') or UNKNOWN,
                    'event_time': iso(ended), 'received_at': iso(received),
                    'committed_at': task['committed_at'], 'commit_seq': task['commit_seq'],
                    'payload_sha256': task['payload_sha256'], 'economic': None,
                    'economic_level': 'NOT_ECONOMIC_EVIDENCE', 'independent_acceptance': UNKNOWN,
                    'is_live_account_profit': False})
            except (ValueError, TypeError):
                gaps.append({'task_id': task.get('task_id'), 'reason': 'UNBOUND_NON_ECONOMIC_TERMINATION',
                             'received_at': task.get('timestamp'), 'committed_at': task['committed_at']})
        if task.get('status') in ['pending', 'claimed', 'running']:
            status = task['status']
            receipt = {'pending': 'committed_at', 'claimed': 'claimed_at', 'running': 'running_at'}[status]
            active.append({"task_id": task['task_id'], "status": status,
                           "status_at": task.get(receipt) or UNKNOWN,
                           "target_node": task.get('target_node') or UNKNOWN,
                           "claim_id": task.get('claim_id'), "commit_seq": task['commit_seq']})
    result_tasks = {row.get('task_id') for row in rows if row['ledger'] == 'results.jsonl'}
    for task_id in CONTROL_ATTEMPT_TASKS:
        task = tasks.get(task_id)
        if not task or task_id in result_tasks or task.get('status') not in {'stale_claim', 'expired'}:
            continue
        claim = task.get('claim_id')
        occurred = task.get('timestamp') or task.get('stale_at') or task.get('claimed_at')
        try:
            occurred_at = stamp(occurred)
        except (ValueError, TypeError, OverflowError):
            gaps.append({'task_id': task_id, 'reason': 'UNKNOWN_CONTROL_ATTEMPT_TIME',
                         'received_at': task.get('committed_at'), 'committed_at': task['committed_at']})
            continue
        identity = {'task_id': task_id, 'claim_id': claim or UNKNOWN, 'kind': 'control_attempt_without_result'}
        events.append({
            'event_id': digest(identity), 'identity': identity, 'kind': 'control_attempt_without_result',
            'event_time': iso(occurred_at), 'received_at': task.get('timestamp') or task['committed_at'],
            'committed_at': task['committed_at'], 'commit_seq': task['commit_seq'],
            'payload_sha256': task['payload_sha256'],
            'classification': 'CONTROL_TRANSPORT_FAILURE_SUPPORTED',
            'execution_state': 'UNKNOWN', 'economic_outcome': False,
            'status': task.get('status'), 'result_status': task.get('result_status') or 'no_result_received',
            'engine_execution_proven': bool(task.get('engine_execution_proven')),
            'charged_attempts': task.get('charged_attempts'),
            'automatic_retry_authorized': bool(task.get('automatic_retry_authorized')),
            'closure_reason': task.get('closure_reason') or UNKNOWN,
            'scope': {'research_program': task.get('research_program_id') or UNKNOWN,
                      'worker': task.get('target_node') or UNKNOWN, 'engine': UNKNOWN},
            'sample_period': UNKNOWN, 'economic_level': 'NOT_ECONOMIC_EVIDENCE',
            'independent_acceptance': UNKNOWN, 'economic': None, 'is_live_account_profit': False,
        })
    return events, active, gaps


def _read_execution_separations_once(root, start, end, observed, *, timeout_seconds=45):
    """Read-only, additive: in-window terminal executions bucketed with explicit exclusion reasons.

    This never changes the declared-development counters (they keep their original definitions).
    It exists so the SAME report can separate project execution, development results, research
    runs, pending acceptance and the reason each item sits outside the headline counters.

    Read budget defaults to 45 s: a cold page cache scan of the commands/outbox tables
    (about 100 MB each as of 2026-09) was measured at roughly 15-17 s, which exceeded the
    previous 15 s budget at seal time (2026-09-18 06:00 BJ degradation).
    """
    path = root / "14_ledgers/v8_canonical_core.sqlite3"
    out = {"status": UNKNOWN, "source": str(path), "source_observed_at": iso(observed),
           "window": window_for(end), "buckets": {}, "items": [], "needs_acceptance_count": 0,
           "exclusion_reasons": {}, "additive": "headline counters keep their original definitions"}
    import re as _re
    if not path.exists():
        out["reason"] = "MISSING"; return out
    deadline = time.monotonic() + timeout_seconds
    t_start = time.monotonic()
    stages = {}
    conn = None
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        conn.set_progress_handler(lambda: int(time.monotonic() > deadline), 1000)
        conn.execute("BEGIN")
        rows = conn.execute("SELECT command_id, created_at, status FROM commands"
                            " WHERE command_type='task_result_acceptance' AND created_at>=? AND created_at<?"
                            " ORDER BY created_at", (iso(start), iso(end))).fetchall()
        stages['commands'] = round((time.monotonic() - t_start) * 1000, 3)
        tasks = {}
        for cid, created, status in rows:
            parts = str(cid).split(":")
            tid = ":".join(parts[2:-2]) if len(parts) >= 5 else str(cid)
            terminal = parts[-2] if len(parts) >= 5 else status
            entry = tasks.setdefault(tid, {"runs": 0, "terminal_status": terminal, "finished_at": created})
            entry["runs"] += 1
            entry["finished_at"] = created
        types = {}
        if tasks:
            t_outbox = time.monotonic()
            marks = ",".join("?" for _ in tasks)
            for tid, tt in conn.execute("SELECT json_extract(payload_json,'$.task_id'),"
                                        " json_extract(payload_json,'$.task_type') FROM outbox"
                                        " WHERE ledger_path LIKE '%tasks.jsonl' AND"
                                        " json_extract(payload_json,'$.task_id') IN (" + marks + ")", tuple(tasks)):
                if tid and tt:
                    types[tid] = tt
            stages['outbox'] = round((time.monotonic() - t_outbox) * 1000, 3)
        buckets, items = {}, []
        for tid, meta in sorted(tasks.items()):
            tt = types.get(tid) or UNKNOWN
            if tid in DEVELOPMENT_TASKS:
                bucket, reason = "development_declared", "in the declared development set - counted by the headline metrics"
            elif tt == "freqtrade_min_backtest":
                bucket, reason = ("development_undeclared",
                                  "development-shaped run outside the declared development set - NOT counted by the headline metrics")
            elif isinstance(tt, str) and tt.startswith("deepseek_harness"):
                bucket, reason = ("research_run_non_economic",
                                  "research-only execution - outside every economic counter by definition")
            elif isinstance(tt, str) and _re.search(r"canary|audit|doctor|smoke|lease|governance|continuity|data_|strategy", tt):
                bucket, reason = "operations", "operational or self-check execution - non-economic"
            else:
                bucket, reason = "other_unclassified", "task type not classified for economics - kept separate"
            buckets[bucket] = buckets.get(bucket, 0) + 1
            if bucket in {"development_undeclared", "research_run_non_economic"}:
                out["needs_acceptance_count"] += 1
            if len(items) < 24:
                items.append({"task_id": tid, "task_type": tt, "terminal_status": meta["terminal_status"],
                              "finished_at": meta["finished_at"], "bucket": bucket, "exclusion": reason})
        out.update(status="READ", buckets=buckets, items=items,
                   exclusion_reasons={b: items_reason for b, items_reason in {
                       "development_declared": "counted by economic_runs / engineering_failures",
                       "development_undeclared": "outside the declared development set (hardcoded binding) - separated here, never merged into the headline counters",
                       "research_run_non_economic": "research-only by task type - non-economic",
                       "operations": "operational/self-check - non-economic",
                       "other_unclassified": "unclassified task type - excluded pending classification"}.items()})
        out["note"] = ("buckets are in-window terminal task results from the canonical core; "
                       "counts here are NOT the economic counters")
    except Exception as exc:
        out["status"] = UNKNOWN
        if isinstance(exc, sqlite3.OperationalError) and "interrupt" in str(exc).lower():
            out["failure_reason"] = "SEPARATIONS_READ_TIME_BUDGET_EXCEEDED"
            out["reason"] = "SEPARATIONS_READ_TIME_BUDGET_EXCEEDED"
        else:
            out["reason"] = f"{type(exc).__name__}: {exc}"[:160]
    finally:
        if conn is not None:
            conn.close()
        out["read_elapsed_ms"] = round((time.monotonic() - t_start) * 1000, 3)
        out["stage_elapsed_ms"] = stages
    return out


def read_execution_separations(root, start, end, observed, *, timeout_seconds=45, attempts=2):
    """Seal-time execution-separation read with ONE bounded retry on the bounded-time interrupt class.

    R44 root context: seal-time cold-cache scans of the canonical core can exceed the read
    budget (measured ~15-17 s cold vs <1 s warm for the same in-window queries).  The main
    read (read_canonical) has carried this resilience since R42; this branch did not, and the
    2026-09-18 06:00 BJ seal degraded to UNKNOWN with a raw 'OperationalError: interrupted'.
    Retry ONLY the bounded-time interrupt class; missing-database and other classes are never
    retried.  Attempt history and per-stage timings are recorded for future attribution.
    """
    history = []
    out = {}
    for attempt in range(1, max(1, attempts) + 1):
        out = _read_execution_separations_once(root, start, end, observed,
                                               timeout_seconds=timeout_seconds)
        history.append({"attempt": attempt, "status": out.get("status"),
                        "failure_reason": out.get("failure_reason"),
                        "read_elapsed_ms": out.get("read_elapsed_ms")})
        if out.get("status") == "READ":
            out["attempts"] = attempt
            out["attempt_history"] = history
            out["bounded_retry"] = ("NOT_NEEDED" if attempt == 1
                                    else "SINGLE_RETRY_ON_TIME_BUDGET_EXCEEDED")
            return out
        if out.get("failure_reason") != "SEPARATIONS_READ_TIME_BUDGET_EXCEEDED":
            break
    out["attempts"] = len(history)
    out["attempt_history"] = history
    out["bounded_retry"] = ("EXHAUSTED" if out.get("failure_reason") == "SEPARATIONS_READ_TIME_BUDGET_EXCEEDED"
                            else "NOT_APPLICABLE")
    return out


def collect_snapshot(root, *, window_end, observed_at):
    """Shared report/handoff API; returns allowlisted JSON, never persists anything.

    SQLite rows are transaction-consistent. Auxiliary cached projections carry independent
    hashes and source timestamps and are ONLY current-state context, never closed-window totals.
    """
    root = Path(root).resolve()
    end, observed = stamp(window_end), stamp(observed_at)
    rid = report_id(end)
    if observed < end:
        raise ValueError('OBSERVATION_BEFORE_SEAL')
    rows, source = read_canonical(root, observed)
    events, active, gaps = project_events(rows)
    try:
        separations = read_execution_separations(root, end-timedelta(days=1), end, observed)
    except Exception as exc:
        separations = {"status": UNKNOWN, "reason": f"{type(exc).__name__}: {exc}"[:160]}
    all_event_gaps = list(gaps)
    historical_gap_count = sum(1 for g in gaps if g.get('received_at') and stamp(g['received_at']) < end-timedelta(days=1))
    gaps = [g for g in gaps if not g.get('received_at') or stamp(g['received_at']) >= end-timedelta(days=1)]
    if separations.get('status') != 'READ':
        gaps.append({"source": "separations", "reason": separations.get('reason', UNKNOWN)})
    research_gaps = list(gaps)
    current_root, root_source = _read_projection(root, '00_root_seed/current_root_package.json', observed)
    programs, program_source = _read_projection(root, '14_ledgers/research_program_state.json', observed)
    nodes, node_source = _read_projection(root, '14_ledgers/latest_node_state.json', observed)
    delivery_health, delivery_source = read_delivery_health(root, observed)
    workers = nodes.get('workers', nodes)
    worker_rows = []
    if isinstance(workers, dict):
        for name, node in workers.items():
            if isinstance(node, dict) and ('worker_version' in node or name == 'local-01'):
                worker_rows.append({"node": name, **{k: node.get(k, UNKNOWN) for k in
                    ['worker_version', 'timestamp', 'current_task', 'worker_generation']}})
    sources = {'canonical': source, 'root': root_source, 'programs': program_source, 'workers': node_source,
               'owner_delivery': delivery_source}
    for name, meta in sources.items():
        if meta['status'] not in ['READ', 'OK']:
            gaps.append({"source": name, "reason": meta.get('reason', UNKNOWN)})
    try:
        complete = source['status'] == 'READ' and stamp(source['first_commit_at']) <= end-timedelta(days=1)
    except (ValueError, KeyError):
        complete = False
    program_rows = programs.get('programs', [])
    if isinstance(program_rows, dict):
        program_rows = list(program_rows.values())
    result = {"schema_version": SCHEMA, "report_id": rid, "window": window_for(end),
              "source_observed_at": iso(observed), "source_identity": digest(sources),
              "source_watermarks": sources, "coverage_complete": complete and not research_gaps,
              "historical_gap_count": historical_gap_count,
              "coverage_scope": "DECLARED_DEVELOPMENT_AND_BOUND_DISCOVERY_READONLY_METADATA_PLUS_SEPARATED_IN_WINDOW_EXECUTIONS_OTHER_SCOPES_UNKNOWN",
              "coverage_scope_definition": ("complete only for the declared development set + bound discovery + read-only metadata + the additive execution separation block; "
                                           "it does NOT cover undeclared development-shaped runs, research-only runs, or any non-mission scope (explicitly UNKNOWN)"),
              "separations": separations,
              "identities": {"root": {"version": current_root.get('version', UNKNOWN),
                                       "source_sha256": root_source.get('sha256', UNKNOWN)},
                             "report_schema": SCHEMA,
                             "delivery": {"mission": "CODEX-QUANT-ROOT-ASCENT-20260909", "revision": "R3", "acceptance": UNKNOWN}},
              "events": events,
              "current_state": {"observed_at": iso(observed), "is_closed_window_total": False,
                                "active_tasks": active if source['status'] == 'READ' else None,
                                "workers": worker_rows,
                                "owner_delivery_failures": delivery_health,
                                "programs": [{k: p.get(k, UNKNOWN) for k in ['program_id', 'status', 'next_consumer']}
                                             for p in program_rows if isinstance(p, dict) and p.get('program_id') in {
                                                 'carry-cashflow-development-20260909-v7',
                                                 'carry-cashflow-development-20260909-v8',
                                                 'carry-cashflow-development-20260909-v9'}],
                                "programs_source_at": program_source.get('source_generated_at', UNKNOWN),
                                "next_consumer_execution": "UNKNOWN_NAME_IS_NOT_RECEIPT",
                                "next_plan_admission": UNKNOWN,
                                "unattended_cloud_publication": UNKNOWN},
              "gaps": gaps, "formal_acceptance": UNKNOWN, "account_trades": UNKNOWN,
              "owner_decision": UNKNOWN, "authority": "DERIVED_READ_ONLY_NOT_CONTROL_OR_ACCEPTANCE"}
    from reporting_dimensions import collect_auxiliary, lifecycle_records
    auxiliary, auxiliary_sources = collect_auxiliary(root, observed)
    result['operating_input'] = {'schema': 'operating_dimensions_input_v1',
        'lifecycle': lifecycle_records(rows), 'all_event_gaps': all_event_gaps,
        'auxiliary': auxiliary, 'sources': auxiliary_sources}
    result['source_watermarks'].update(auxiliary_sources)
    paired_events, paired_source = read_paired_receipts(root, observed)
    result['events'].extend(paired_events)
    result['operating_input']['paired_receipts'] = {'schema': 'paired_report_receipts_v1', 'source': paired_source}
    result['source_watermarks']['paired_receipts'] = paired_source
    result['source_identity'] = digest(result['source_watermarks'])
    return result
