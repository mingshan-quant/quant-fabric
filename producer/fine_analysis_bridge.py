"""Build a deterministic diagnostic request from an existing fine-screen terminal.

This module never claims a research job, writes a journal, runs a backtest, or
confers qualification. The caller must persist and schedule requests separately.
"""
import json
import math
from pathlib import Path
from producer import freqai_research as F, freqai_historical_run as H


def _verified_report(root, output, *, experiment_id, registration_id, running_id, recipe_key):
    from producer import node_runtime_v1 as Node
    evidence = output['evidence']
    stage = Path(evidence['artifact']['path']).parents[2]
    if stage != Path(root).resolve()/'records'/experiment_id/'native_history':
        raise ValueError('fine_bridge_stage_identity')
    binding = evidence['input_binding']
    expected = dict(experiment_id=experiment_id, registration_record_id=registration_id,
                    running_record_id=running_id, recipe_key=recipe_key)
    if any(binding.get(k) != v for k, v in expected.items()):
        raise ValueError('fine_bridge_execution_identity')
    if output['coarse_replay'] != binding.get('coarse_replay'):
        raise ValueError('fine_bridge_coarse_binding')
    host_exit = json.loads(H._regular(stage/'HOST_EXIT.json', 65_536))
    original = json.loads(H.pinned(host_exit['request'], limit=1_000_000).read_bytes())
    invocation = dict(argv=original['argv'], input_binding=original['binding'],
                      execution_config_sha256=evidence['execution_config_sha256'])
    if F._core_supply(root).digest(invocation) != evidence['invocation_binding']:
        raise ValueError('fine_bridge_invocation_changed')
    metrics, actual_evidence = Node.exact_backtest_metrics(output['runner']['artifacts'], invocation)
    if metrics != output['metrics'] or actual_evidence != evidence:
        raise ValueError('fine_bridge_report_changed')


def request_for_terminal(root, experiment_id, *, minimum_trades):
    """Revalidate the original chain, recipe and archive before requesting analysis."""
    if type(minimum_trades) is not int or minimum_trades <= 0:
        raise ValueError('fine_bridge_minimum_trades')
    records, isolated = F._offline_records(root, [experiment_id], selection_only=False)
    record = records[experiment_id]
    terminal, result = record['latest'], record['result']
    if terminal['result']['state'] != 'DECIDED' or result is None:
        raise ValueError('fine_bridge_not_decided')
    decision = terminal['result']['decision']
    if decision.get('action') != 'CONTINUE_NEXT_READY' or decision.get('economic_qualification') != 'NOT_GRANTED':
        raise ValueError('fine_bridge_decision_scope')
    output = result['result']['output']
    if output.get('scope') != 'NATIVE_RULE_COST_SCENARIO' or output.get('economic_qualification') != 'NOT_GRANTED':
        raise ValueError('fine_bridge_output_scope')
    coarse = output['coarse_replay']
    if coarse.get('selection_scope') != 'DEVELOPMENT_FINE_ONLY':
        raise ValueError('fine_bridge_selection_scope')
    if type(coarse.get('fee_multiplier')) is not int or coarse['fee_multiplier'] != 2:
        raise ValueError('fine_bridge_double_fee_required')
    metrics = output['metrics']
    trades = metrics['trades']
    profit, drawdown = metrics['Absolute profit'], metrics['Absolute drawdown']
    if type(trades) is not int or trades < minimum_trades:
        raise ValueError('fine_bridge_insufficient_trades')
    if not _positive_finite(profit) or not _nonnegative_finite(drawdown):
        raise ValueError('fine_bridge_metrics')
    artifact = output['evidence']['artifact']
    H.pinned(artifact, limit=16_000_000)
    _verified_report(root, output, experiment_id=experiment_id,
                     registration_id=record['origin']['record_id'],
                     running_id=result['correction_of'], recipe_key=terminal['result']['recipe_key'])
    body = dict(schema='qf.fine-analysis-request.v1', experiment_id=experiment_id,
                registration_record_id=record['origin']['record_id'],
                result_record_id=result['record_id'], terminal_record_id=terminal['record_id'],
                recipe_key=terminal['result']['recipe_key'], packet_sha256=coarse['packet_sha256'],
                archive_sha256=artifact['sha256'], report_sha256=output['evidence']['report_sha256'],
                report_member=output['evidence']['report_member'], selection_scope=coarse['selection_scope'],
                invocation_binding=output['evidence']['invocation_binding'],
                execution_config_sha256=output['evidence']['execution_config_sha256'],
                strategy_sha256=output['evidence']['strategy_sha256'], timerange=output['evidence']['timerange'],
                fee_multiplier=2, historical_profit=profit, historical_drawdown=drawdown,
                trades=trades, lookahead='NOT_EXECUTED', recursive='NOT_EXECUTED',
                economic_qualification='NOT_GRANTED')
    return dict(request_id=F.digest(body), **body, selection_minimum_trades=minimum_trades, isolated_originals=isolated)


def persist_request(root, experiment_id, *, minimum_trades):
    """Revalidate and durably preserve one request for the original terminal."""
    import json
    import re
    root = Path(root).resolve(strict=True)
    freeze = root/'freeze'
    if freeze.resolve(strict=True) != freeze or not freeze.is_dir():
        raise ValueError('fine_bridge_directory_boundary')
    S = F._core_supply(root)
    with S.snapshot_writes(root), S.lock(root/'state'/'.fine-analysis-requests.lock'):
        request = request_for_terminal(root, experiment_id, minimum_trades=minimum_trades)
        body = {k: v for k, v in request.items() if k not in ('request_id', 'isolated_originals', 'selection_minimum_trades')}
        terminal, request_id = body['terminal_record_id'], request['request_id']
        if not re.fullmatch('[a-f0-9]{64}', str(terminal)) or F.digest(body) != request_id:
            raise ValueError('fine_bridge_request_identity')
        directory = freeze/'fine-analysis-requests'
        directory.mkdir(exist_ok=True)
        if directory.resolve(strict=True) != directory:
            raise ValueError('fine_bridge_directory_boundary')
        path = directory/(terminal + '.json')
        original = dict(request_id=request_id, **body)
        if path.is_symlink():
            raise ValueError('fine_bridge_request_boundary')
        if path.exists():
            if not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > 50000:
                raise ValueError('fine_bridge_request_boundary')
            if json.loads(path.read_bytes()) != original:
                raise ValueError('fine_bridge_existing_request_changed')
            S.sync_file(path, S.canonical(original)+b'\n')
            return {'state': 'EXISTING', 'request_id': request_id, 'isolated_originals': request['isolated_originals']}
        S.exclusive(path, S.canonical(original)+b'\n', single_link=True)
        return {'state': 'CREATED_OR_RECOVERED', 'request_id': request_id, 'isolated_originals': request['isolated_originals']}


def _nonnegative_finite(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value) and value >= 0
    except OverflowError:
        return False


def _positive_finite(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value) and value > 0
    except OverflowError:
        return False


def discover_candidates(root, *, minimum_trades):
    """Find possible terminal IDs; request_for_terminal remains the authority.

    This read-only prefilter does not validate a chain or claim an experiment.
    A later caller must revalidate each name against the original journal.
    """
    if type(minimum_trades) is not int or minimum_trades <= 0:
        raise ValueError('fine_bridge_minimum_trades')
    S = F._core_supply(root)
    results, candidates, seen = {}, [], set()
    for row in S.journal_rows(Path(root)/'records/qfthin_research.jsonl'):
        if type(row) is not dict or type(row.get('result')) is not dict:
            continue
        body = row['result']; name = row.get('experiment_id')
        if body.get('kind') != F.OFFLINE_BATCH_KIND or type(name) is not str:
            continue
        if body.get('state') == 'RESULT':
            output=body.get('output');output=output if type(output) is dict else {}
            coarse=output.get('coarse_replay');coarse=coarse if type(coarse) is dict else {}
            metrics=output.get('metrics');metrics=metrics if type(metrics) is dict else {}
            net,trades=metrics.get('Absolute profit'),metrics.get('trades')
            eligible=(output.get('scope')=='NATIVE_RULE_COST_SCENARIO'
                      and coarse.get('selection_scope')=='DEVELOPMENT_FINE_ONLY'
                      and type(coarse.get('fee_multiplier')) is int and coarse['fee_multiplier']==2
                      and type(trades) is int and trades>=minimum_trades
                      and _positive_finite(net))
            results[name]=row.get('record_id') if eligible else None
        elif body.get('state') == 'DECIDED':
            decision=body.get('decision');decision=decision if type(decision) is dict else {}
            if (results.get(name) is not None and body.get('result_record_id')==results[name]
                    and decision.get('action')=='CONTINUE_NEXT_READY'
                    and decision.get('economic_qualification')=='NOT_GRANTED' and name not in seen):
                candidates.append(name);seen.add(name)
    return candidates


def advance_one(root, *, minimum_trades):
    """Prepare at most one request; retain each attempt as a separate original."""
    import uuid
    if type(minimum_trades) is not int or not 0 < minimum_trades <= 2_147_483_647:
        raise ValueError('fine_bridge_minimum_trades')
    root = Path(root).resolve(strict=True)
    S = F._core_supply(root)
    state = root/'state'/('fine-analysis-cursor-'+str(minimum_trades)+'.json')
    events = root/'records'/'fine-analysis-attempts'
    with S.snapshot_writes(root), S.lock(root/'state'/'.fine-analysis-scan.lock'):
        if state.is_symlink() or events.is_symlink():
            raise ValueError('fine_bridge_scan_boundary')
        cursor = S.load(state, {'schema':'qf.fine-analysis-cursor.v1','last':None})
        if (type(cursor) is not dict or set(cursor) != {'schema','last'}
                or cursor['schema'] != 'qf.fine-analysis-cursor.v1'
                or not (cursor['last'] is None or type(cursor['last']) is str)):
            raise ValueError('fine_bridge_cursor_changed')
        candidates = discover_candidates(root, minimum_trades=minimum_trades)
        if not candidates:
            return {'state':'NO_CANDIDATES','candidates':0}
        previous=cursor['last']
        index=(candidates.index(previous)+1)%len(candidates) if previous in candidates else 0
        name=candidates[index]
        try:
            result=persist_request(root, name, minimum_trades=minimum_trades)
            attempt={'experiment_id':name,'minimum_trades':minimum_trades,'state':result['state'],
                     'request_id':result['request_id'],'isolated_originals':result['isolated_originals']}
        except Exception as error:
            attempt={'experiment_id':name,'minimum_trades':minimum_trades,'state':'INSPECT',
                     'error':type(error).__name__+': '+str(error)[:256]}
        if (root/'records').resolve(strict=True) != root/'records':
            raise ValueError('fine_bridge_scan_boundary')
        events.mkdir(exist_ok=True)
        if events.resolve(strict=True) != events:
            raise ValueError('fine_bridge_scan_boundary')
        event_id=uuid.uuid4().hex
        event=dict(schema='qf.fine-analysis-attempt.v1',event_id=event_id,**attempt)
        S.exclusive(events/(event_id+'.json'), S.canonical(event)+b'\n', single_link=True)
        S.atomic(state,{'schema':'qf.fine-analysis-cursor.v1','last':name})
        return dict(attempt, candidates=len(candidates), event_id=event_id)
