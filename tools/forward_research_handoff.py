"""Read a completed TEST item and propose its distinct, unsigned forward request.

Run with the original research release and runner. This is an observation, not
a reservation. A future writer must recheck identity and deduplicate under its
own lock. Neither finite diagnostics nor this proposal grant qualification.
"""
import hashlib
import json
from pathlib import Path
import re

from producer import closed_jobs_v1, fine_analysis_bridge as bridge
from producer import fine_analysis_plan_v4_research as plans


def _need(condition, reason):
    if not condition:
        raise ValueError('forward_handoff_' + reason)


def _hash(raw):
    return hashlib.sha256(raw).hexdigest()


def _canonical_hash(value):
    return _hash(json.dumps(value, sort_keys=True, separators=(',', ':'), allow_nan=False).encode())


def _read(path, pin, maximum=6_000_000):
    _need(path.resolve() == path, 'path')
    raw = bridge._small_regular_file(path, maximum, empty=True)
    _need(_hash(raw) == pin, 'changed_original')
    return raw


def _jobs(root):
    path = root / 'state/continuation.json'
    _need(path.resolve() == path, 'ledger_path')
    return closed_jobs_v1.load(root, path.read_bytes())['supply']['jobs']


def _finite(jobs, item, result_sha256):
    rows = [job for job in jobs if job.get('item') == item]
    _need(len(rows) == 1, 'item')
    job = rows[0]
    _need(job.get('stage') == 'FINE_ANALYSIS'
          and job.get('analysis_plan_schema') == 'qf.fine-analysis-plan.v4-research'
          and job.get('status') == 'FINE_ANALYSIS_RESULT_READY'
          and job.get('result_sha256') == result_sha256
          and job.get('reason') == 'FINE_ANALYSIS_NOT_GRANTED'
          and job.get('analysis_selection_sha256'), 'finite_job')
    return job


def _originals(directory, job):
    raw = _read(directory / 'result.json', job['result_sha256'])
    result = json.loads(raw)
    _need(result['schema'] == 'qf.fine-analysis-result.v1'
          and result['diagnostic_scope'] == 'GENERIC_ADAPTED_FULL_POOL'
          and result['execution_status'] == 'COMPLETE' and result['qualification'] == 'NOT_GRANTED'
          and all(result[k] == job[k] for k in ('item', 'attempt_id', 'candidate_hash',
                                                 'analysis_plan_id', 'analysis_request_id')), 'result')
    coverage = result['decision_coverage']
    bounded = coverage['coverage']
    stages = coverage['stages']
    _need(bounded == result['bounded_recursive'] and bounded['status'] == 'PASS'
          and bounded['qualification'] == 'NOT_GRANTED'
          and bounded['scope'] == 'ORIGINAL_DECISIONS_FULL_POOL_DECLARED_AND_STRATEGY'
          and 0 < len(stages) == bounded['decision_count']
          and len({row['tag'] for row in stages}) == len(stages)
          and all(re.fullmatch(r'generic_recursive_[0-9]+', row['tag']) for row in stages), 'coverage')
    reports = result['reports']
    _need(set(reports) == {'lookahead', 'recursive'}
          and all(reports[tag]['tag'] == tag for tag in reports)
          and reports['lookahead']['analysis_status'] == 'PASS'
          and reports['recursive']['analysis_status'] in ('UNKNOWN', 'PASS'), 'reports')
    csv, = reports['lookahead']['analysis_artifacts']
    _read(directory / 'lookahead.csv', csv['sha256'], 50_000)
    for row in [*reports.values(), *stages]:
        tag = row['tag']
        receipt = json.loads(_read(directory / (tag + '.execution.json'), row['core_receipt_sha256']))
        core = receipt['result']
        binding = receipt['invocation']['input_binding']
        _need(receipt['status'] == 'EXITED' and core == row['core_result']
              and _canonical_hash(receipt['invocation']) == receipt['binding'] == core['invocation_binding']
              and type(core['exit_code']) is int and core['exit_code'] == 0
              and core['timed_out'] is False and core['resource_stop'] is None
              and binding['fine_analysis_execution'] is True
              and core['tag'] == tag == binding['stage_tag']
              and core['attempt_id'] == job['attempt_id'] == binding['attempt_id']
              and binding['candidate_hash'] == job['candidate_hash']
              and binding['input_version'] == job['analysis_input_version']
              and binding['strategy_sha256'] == job['strategy_sha256'], 'stage')
        for stream in ('stdout', 'stderr'):
            pin = core[stream + '_sha256']
            _need(pin == row[stream + '_sha256'], 'stream')
            _read(directory / (tag + '.' + stream + '.txt'), pin)
    return result


def _proposal(job, result, plan):
    identity, request, target = plan['identity'], plan['request'], plan['terminal_target']
    decision = {k: v for k, v in target.items() if k != 'identity_sha256'}
    pin = _canonical_hash(decision)
    _need(plan['state'] == 'ISOLATED_UNREGISTERED' and plan['writer'] == 'NOT_CONNECTED'
          and plan['qualification'] == 'NOT_GRANTED'
          and identity['schema'] == 'qf.fine-analysis-plan.v5-forward-research'
          and identity['source_manifest_sha256'] == result['source_code']['manifest_sha256']
          and identity['input_version'] == job['analysis_input_version']
          and identity['fee_multiplier'] == 2
          and bridge.F.digest(identity) == plan['plan_id'], 'plan')
    _need(request['schema'] == 'qf.fine-analysis-forward-request-research.v1'
          and all(identity[k] == v for k, v in request.items() if k != 'schema')
          and request['finite_plan_id'] == job['analysis_plan_id']
          and request['finite_request_id'] == job['analysis_request_id']
          and request['finite_source_sha256'] == job['strategy_sha256']
          == _hash(plan['finite_strategy_source'].encode())
          and request['strategy_sha256'] == _hash(plan['strategy_source'].encode()) != job['strategy_sha256']
          and request['terminal_target_sha256'] == pin == target['identity_sha256']
          and request['finite_last_execution_ms'] == target['executable_open_ms']
          and request['packet_sha256'] == target['packet_sha256']
          and bridge.F.digest(request) == identity['request_id']
          and identity['request_id'] not in (job['analysis_selection_sha256'], job['analysis_request_id']),
          'forward_identity')
    return dict(schema='qf.forward-research-handoff.v1', item=job['item'],
                finite_attempt_id=job['attempt_id'], finite_result_sha256=job['result_sha256'],
                finite_selection_sha256=job['analysis_selection_sha256'], input_version=identity['input_version'],
                request=request, request_id=identity['request_id'], plan_id=plan['plan_id'],
                state=plan['state'], writer=plan['writer'], qualification=plan['qualification'])


def preview(root, item, *, result_sha256, runner):
    """Rebuild from the committed job. No caller-provided plan, selection or verdict."""
    import loop

    root = Path(root).resolve()
    _need(type(item) is str and re.fullmatch('[0-9]+', item), 'item')
    _need(type(result_sha256) is str and re.fullmatch('[0-9a-f]{64}', result_sha256), 'result_pin')
    job = _finite(_jobs(root), item, result_sha256)
    loop._local_job_binding(root, job)
    directory = root / 'items' / item
    result = _originals(directory, job)
    plan = plans.prepare_forward(root, job['analysis_experiment_id'], job['analysis_input_version'],
                                 runner=runner, minimum_trades=bridge.RESIDENT_MINIMUM_TRADES)
    proposal = _proposal(job, result, plan)
    _need(_originals(directory, job) == result, 'changed')
    original = bridge.published_request(root, job['analysis_terminal_id'], job['analysis_request_id'])
    _need(bridge.require_request_selection(root, original, minimum_trades=bridge.RESIDENT_MINIMUM_TRADES)
          == job['analysis_selection_sha256'], 'selection')
    jobs = _jobs(root)
    _need(_finite(jobs, item, result_sha256) == job, 'changed')
    _need(not any(row.get('analysis_request_id') == proposal['request_id'] for row in jobs), 'already_seen')
    return proposal
