"""Build a deterministic diagnostic request from an existing fine-screen terminal.

This module never claims a research job, writes a journal, runs a backtest, or
confers qualification. The caller must persist and schedule requests separately.
"""
import json
import math
import re
from contextlib import contextmanager
from pathlib import Path
from producer import freqai_research as F, freqai_historical_run as H

RESIDENT_MINIMUM_TRADES = 30


def _request_selection(root, request, minimum_trades):
    terminal, request_id = request['terminal_record_id'], request['request_id']
    if (type(minimum_trades) is not int or minimum_trades <= 0
            or any(type(pin) is not str or not re.fullmatch('[a-f0-9]{64}', pin)
                   for pin in (terminal, request_id))
            or type(request.get('trades')) is not int or request['trades'] < minimum_trades
            or request.get('fee_multiplier') != 2
            or request.get('economic_qualification') != 'NOT_GRANTED'):
        raise ValueError('fine_bridge_selection_identity')
    directory = Path(root).resolve() / 'freeze' / 'fine-analysis-requests'
    if directory.resolve() != directory:
        raise ValueError('fine_bridge_directory_boundary')
    policy = dict(schema='qf.fine-analysis-selection.v1', minimum_trades=minimum_trades,
                  fee_multiplier=2, economic_qualification='NOT_GRANTED')
    value = dict(schema='qf.fine-analysis-selection-binding.v1', request_id=request_id,
                 terminal_record_id=terminal, selection_policy=policy)
    return directory / f'{terminal}.{minimum_trades}.selection', value


def published_request(root, terminal, request_id):
    """Recover the finite request bound to a reconstructed analysis plan."""
    if type(terminal) is not str or not re.fullmatch('[0-9a-f]{64}', terminal):
        raise ValueError('fine_bridge_terminal_identity')
    directory = Path(root).resolve() / 'freeze' / 'fine-analysis-requests'
    if directory.resolve() != directory:
        raise ValueError('fine_bridge_directory_boundary')
    request = json.loads(_small_regular_file(directory / (terminal + '.json'), 50_000))
    if (type(request) is not dict or request.get('terminal_record_id') != terminal
            or request.get('request_id') != request_id
            or F.digest({k: v for k, v in request.items() if k != 'request_id'}) != request_id):
        raise ValueError('fine_bridge_request_identity')
    return request


def require_request_selection(root, request, *, minimum_trades):
    """Read the exact policy receipt for the unchanged scientific request."""
    path, value = _request_selection(root, request, minimum_trades)
    raw = F._core_supply(root).canonical(value) + b'\n'
    if _small_regular_file(path, 50_000) != raw:
        raise ValueError('fine_bridge_selection_changed')
    return F.digest(value)


def _checked_root(root):
    root=Path(root).resolve(strict=True)
    state=root/'state'
    if state.is_symlink() or not state.is_dir() or state.resolve(strict=True)!=state:
        raise ValueError('fine_bridge_scan_boundary')
    return root


@contextmanager
def _bridge_lock(path):
    """Use the existing flock namespace without following a lock-file link."""
    import fcntl
    import os
    import stat
    path=Path(path)
    fd=os.open(path,os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW|os.O_NONBLOCK,0o600)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or st.st_uid!=os.getuid():
            raise ValueError('fine_bridge_lock_boundary')
        fcntl.flock(fd,fcntl.LOCK_EX)
        current=os.stat(path,follow_symlinks=False)
        if (current.st_dev,current.st_ino)!=(st.st_dev,st.st_ino):
            raise ValueError('fine_bridge_lock_changed')
        yield
    finally:
        os.close(fd)


def _verified_report(root, output, *, experiment_id, registration_id, running_id, recipe_key):
    from producer import node_runtime_v1 as Node
    evidence = output['evidence']
    stage = Path(evidence['artifact']['path']).parents[2]
    if stage != Path(root).resolve()/'records'/experiment_id/'native_history':
        raise ValueError('fine_bridge_stage_identity')
    binding = evidence['input_binding']
    if type(binding) is not dict or any(binding.get(k)!=v for k,v in
            {'experiment_id':experiment_id,'recipe_key':recipe_key}.items()):
        raise ValueError('fine_bridge_execution_identity')
    if output['coarse_replay'] != binding.get('coarse_replay'):
        raise ValueError('fine_bridge_coarse_binding')
    mode='HOST_ORIGINAL'
    if output.get('host_execution') is not None:
        if binding.get('registration_record_id')!=registration_id or binding.get('running_record_id')!=running_id:
            raise ValueError('fine_bridge_execution_identity')
        host_exit = json.loads(_small_regular_file(stage/'HOST_EXIT.json', 65_536))
        if (host_exit != output.get('host_execution')
                or Path(host_exit['request']['path']) != stage/'REQUEST.json'):
            raise ValueError('fine_bridge_host_exit_changed')
        original = json.loads(H.pinned_bytes(host_exit['request'], limit=65_536))
    else:
        if any(k in binding for k in ('registration_record_id','running_record_id','source_manifest_sha256')):
            raise ValueError('fine_bridge_direct_host_fields')
        if (stage/'HOST_EXIT.json').exists() or (stage/'HOST_EXIT.json').is_symlink():
            raise ValueError('fine_bridge_direct_host_receipt')
        original=json.loads(_small_regular_file(stage/'REQUEST.json',65_536))
        receipt=json.loads(_small_regular_file(stage/'main.execution.json',1_048_576))
        core=F._core_supply(root);run=output.get('runner')
        invocation=receipt.get('invocation')
        if (type(invocation) is not dict or set(invocation)!={'argv','python','input_binding'}
                or invocation['argv']!=original.get('argv') or invocation['input_binding']!=original.get('binding')
                or original.get('binding')!=binding or receipt.get('binding')!=core.digest(invocation)
                or receipt.get('status')!='EXITED' or receipt.get('result')!=run or type(run) is not dict
                or type(run.get('exit_code')) is not int or run['exit_code']!=0
                or run.get('timed_out') is not False or run.get('resource_stop') is not None):
            raise ValueError('fine_bridge_direct_execution_changed')
        for stream in ('stdout','stderr'):
            path=stage/('main.'+stream+'.txt')
            if run.get(stream+'_path')!=str(path):raise ValueError('fine_bridge_direct_log_changed')
            _small_regular_file(path,16_000_000,empty=True)
        mode='DIRECT_ORIGINAL'
    invocation = dict(argv=original['argv'], input_binding=original['binding'],
                      execution_config_sha256=evidence['execution_config_sha256'])
    if F._core_supply(root).digest(invocation) != evidence['invocation_binding']:
        raise ValueError('fine_bridge_invocation_changed')
    metrics, actual_evidence = Node.exact_backtest_metrics(output['runner']['artifacts'], invocation)
    if metrics != output['metrics'] or actual_evidence != evidence:
        raise ValueError('fine_bridge_report_changed')
    return mode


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
    if 'selection_scope' in coarse and coarse['selection_scope'] != 'DEVELOPMENT_FINE_ONLY':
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
    source_mode=_verified_report(root, output, experiment_id=experiment_id,
                     registration_id=record['origin']['record_id'],
                     running_id=result['correction_of'], recipe_key=terminal['result']['recipe_key'])
    body = dict(schema='qf.fine-analysis-request.v1', experiment_id=experiment_id,
                registration_record_id=record['origin']['record_id'],
                result_record_id=result['record_id'], terminal_record_id=terminal['record_id'],
                recipe_key=terminal['result']['recipe_key'], packet_sha256=coarse['packet_sha256'],
                archive_sha256=artifact['sha256'], report_sha256=output['evidence']['report_sha256'],
                report_member=output['evidence']['report_member'],
                invocation_binding=output['evidence']['invocation_binding'],
                execution_config_sha256=output['evidence']['execution_config_sha256'],
                strategy_sha256=output['evidence']['strategy_sha256'], timerange=output['evidence']['timerange'],
                fee_multiplier=2, historical_profit=profit, historical_drawdown=drawdown,
                trades=trades, lookahead='NOT_EXECUTED', recursive='NOT_EXECUTED',
                economic_qualification='NOT_GRANTED')
    if source_mode=='DIRECT_ORIGINAL':body['source_execution']='DIRECT_ORIGINAL'
    if 'selection_scope' in coarse: body['selection_scope']=coarse['selection_scope']
    return dict(request_id=F.digest(body), **body, selection_minimum_trades=minimum_trades, isolated_originals=isolated)


def persist_request(root, experiment_id, *, minimum_trades):
    """Revalidate and durably preserve one request for the original terminal."""
    import json
    import re
    root = _checked_root(root)
    freeze = root/'freeze'
    if freeze.resolve(strict=True) != freeze or not freeze.is_dir():
        raise ValueError('fine_bridge_directory_boundary')
    S = F._core_supply(root)
    with S.snapshot_writes(root), _bridge_lock(root/'state'/'.fine-analysis-requests.lock'):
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
        selection_path, selection = _request_selection(root, original, minimum_trades)
        raw = S.canonical(original)+b'\n'
        state = _persist_original(S, path, raw, 'fine_bridge_existing_request_changed')
        _persist_original(S, selection_path, S.canonical(selection)+b'\n', 'fine_bridge_selection_changed')
        return {'state': state, 'request_id': request_id, 'selection_sha256': F.digest(selection),
                'isolated_originals': request['isolated_originals']}


def source_relation(root, experiment_id, packet_pin, receipt_pin, *, minimum_trades):
    """Bind another original to an already executed tape; grant no qualification."""
    import re
    root = Path(root).resolve(strict=True)
    for pin, filename in ((packet_pin, 'PACKET.json'), (receipt_pin, 'RECEIPT.json')):
        if (type(pin) is not dict or set(pin) != {'path','bytes','sha256'}
                or not re.fullmatch('[a-f0-9]{64}', str(pin.get('sha256')))
                or Path(pin.get('path','')) != root/'freeze/coarse-books'/packet_pin['sha256']/filename):
            raise ValueError('fine_relation_original_boundary')
        H.pinned(pin, limit=8_000_000 if filename == 'RECEIPT.json' else 500_000)
    request = request_for_terminal(root, experiment_id, minimum_trades=minimum_trades)
    records, _ = F._offline_records(root, [experiment_id], selection_only=False)
    record = records[experiment_id]
    spec = record['origin']['result']['spec']
    plan = json.loads(H.pinned_bytes(spec['inputs']['plan'], limit=500_000))
    original = H.coarse_panel_replay(plan)
    if (request['registration_record_id'] != record['origin']['record_id']
            or request['result_record_id'] != record['result']['record_id']
            or request['terminal_record_id'] != record['latest']['record_id']
            or request['packet_sha256'] != original['packet_sha256']
            or request['fee_multiplier'] != original['fee_multiplier']):
        raise ValueError('fine_relation_original_chain_changed')
    if packet_pin['sha256'] == original['packet_sha256']:
        raise ValueError('fine_relation_same_source')
    alternate = H.coarse_panel_inputs(dict(packet=packet_pin, receipt=receipt_pin,
                                            fee_multiplier=original['fee_multiplier']))
    if (alternate['recipe'] != original['recipe']
            or alternate['data_files'] != original['data_files']
            or alternate['settings']['pairs'] != original['settings']['pairs']
            or alternate['settings']['frozen_book']['points'] != original['settings']['frozen_book']['points']
            or alternate['recipe'].get('selection_scope') != 'DEVELOPMENT_FINE_ONLY'):
        raise ValueError('fine_relation_execution_mismatch')
    source = alternate['settings']['frozen_book']
    executed = original['settings']['frozen_book']
    if (source['question_id'], source['block_id']) == (executed['question_id'], executed['block_id']):
        raise ValueError('fine_relation_same_source')
    result_completed_at = record['result']['result'].get('completed_at')
    source_completed_at = alternate['original_completed_at']
    try:
        from datetime import datetime
        source_time = datetime.fromisoformat(source_completed_at.replace('Z', '+00:00'))
        result_time = datetime.fromisoformat(result_completed_at.replace('Z', '+00:00'))
        if source_time.utcoffset() is None or result_time.utcoffset() is None:
            raise ValueError('naive timestamp')
        claimed_order = 'SOURCE_NOT_LATER' if source_time <= result_time else 'SOURCE_LATER'
    except (AttributeError, TypeError, ValueError, OverflowError):
        claimed_order = 'UNKNOWN'
    body = dict(schema='qf.fine-source-relation.v1', experiment_id=experiment_id,
        original_request_id=request['request_id'], registration_record_id=record['origin']['record_id'],
        result_record_id=record['result']['record_id'], terminal_record_id=record['latest']['record_id'],
        executed_packet_sha256=original['packet_sha256'], source_packet_sha256=packet_pin['sha256'],
        source_receipt_sha256=receipt_pin['sha256'], source_question_id=source['question_id'],
        source_block_id=source['block_id'], fee_multiplier=original['fee_multiplier'],
        source_original_completed_at=source_completed_at,
        executed_original_completed_at=original['original_completed_at'],
        result_completed_at=result_completed_at, claimed_source_time_order=claimed_order,
        source_delivery='NOT_VERIFIED', original_request_persistence='NOT_VERIFIED',
        consumer_revalidation='REQUIRED',
        source_causality='UNKNOWN', source_statistical_qualification='UNKNOWN',
        lookahead='NOT_EXECUTED', recursive='NOT_EXECUTED', economic_qualification='NOT_GRANTED')
    return dict(relation_id=F.digest(body), **body)


def persist_source_relation(root, experiment_id, packet_pin, receipt_pin, *, minimum_trades):
    """Append a deterministic relation, or verify the existing immutable one."""
    root = _checked_root(root)
    freeze = root/'freeze'
    if freeze.resolve(strict=True) != freeze or not freeze.is_dir():
        raise ValueError('fine_relation_directory_boundary')
    S = F._core_supply(root)
    with S.snapshot_writes(root), _bridge_lock(root/'state'/'.fine-source-relations.lock'):
        relation = source_relation(root, experiment_id, packet_pin, receipt_pin, minimum_trades=minimum_trades)
        directory = freeze/'fine-source-relations'
        directory.mkdir(exist_ok=True)
        if directory.resolve(strict=True) != directory:
            raise ValueError('fine_relation_directory_boundary')
        path = directory/(relation['relation_id']+'.json')
        raw = S.canonical(relation)+b'\n'
        state = _persist_original(S, path, raw, 'fine_relation_existing_changed')
        return dict(state=state, **relation)


def _persist_original(core, path, raw, conflict):
    try:
        existing = _small_regular_file(path, 50_000, sync=True)
    except FileNotFoundError:
        core.exclusive(path, raw, single_link=True)
        return 'CREATED_OR_RECOVERED'
    except (OSError, ValueError) as error:
        raise ValueError(conflict) from error
    if existing != raw:
        raise ValueError(conflict)
    core.sync_directory(path.parent)
    return 'EXISTING'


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


def _unfinished_attempts(root):
    """Find started attempts lacking either a finish or a durable retry link."""
    import re
    directory=Path(root).resolve()/'records'/'fine-analysis-attempts'
    if directory.is_symlink():
        raise ValueError('fine_bridge_scan_boundary')
    if not directory.exists():
        return {}
    pending={}
    for path in directory.glob('*.started.json'):
        attempt_id=path.name.removesuffix('.started.json')
        if not re.fullmatch('[a-f0-9]{32}',attempt_id):
            raise ValueError('fine_bridge_attempt_identity')
        started=json.loads(_small_regular_file(path,50_000))
        if (type(started) is not dict or started.get('event_id')!=attempt_id
                or started.get('phase')!='STARTED'
                or not re.fullmatch('[a-f0-9]{64}',str(started.get('experiment_key')))):
            raise ValueError('fine_bridge_attempt_changed')
        closed=False
        for phase in ('finished','recovered'):
            target=directory/(attempt_id+'.'+phase+'.json')
            if target.is_symlink():raise ValueError('fine_bridge_attempt_changed')
            if target.exists():
                record=json.loads(_small_regular_file(target,50_000))
                if (type(record) is not dict or record.get('event_id')!=attempt_id
                        or record.get('phase')!=('FINISHED' if phase=='finished' else 'FOLLOWED_BY_RETRY')):
                    raise ValueError('fine_bridge_attempt_changed')
                if phase=='finished' and record.get('experiment_key')!=started['experiment_key']:
                    raise ValueError('fine_bridge_attempt_changed')
                if phase=='recovered':
                    retry_id=record.get('retry_event_id')
                    if not re.fullmatch('[a-f0-9]{32}',str(retry_id)):
                        raise ValueError('fine_bridge_attempt_changed')
                    retry=json.loads(_small_regular_file(directory/(retry_id+'.finished.json'),50_000))
                    if (retry.get('event_id')!=retry_id or retry.get('phase')!='FINISHED'
                            or retry.get('experiment_key')!=started['experiment_key']):
                        raise ValueError('fine_bridge_attempt_changed')
                closed=True
        if not closed:
            pending.setdefault(started['experiment_key'],[]).append(attempt_id)
    return pending


def _already_prepared(root, name, terminal, result, *, minimum_trades):
    """Recognize an intact prior request; the eventual consumer must revalidate."""
    import re
    terminal_id = terminal.get('record_id')
    if not re.fullmatch('[a-f0-9]{64}', str(terminal_id)):
        return False
    path=Path(root).resolve()/'freeze'/'fine-analysis-requests'/(terminal_id+'.json')
    try:
        raw=_small_regular_file(path, 50_000)
        request=json.loads(raw)
        S=F._core_supply(root)
        if type(request) is not dict or S.canonical(request)+b'\n' != raw:
            return False
        request_id=request.get('request_id');body={k:v for k,v in request.items() if k!='request_id'}
        out=result['result']['output'];evidence=out['evidence'];coarse=out['coarse_replay'];metrics=out['metrics']
        expected=dict(schema='qf.fine-analysis-request.v1',experiment_id=name,terminal_record_id=terminal_id,
            result_record_id=result['record_id'],registration_record_id=terminal['result']['registration_record_id'],
            recipe_key=terminal['result']['recipe_key'],packet_sha256=coarse['packet_sha256'],
            archive_sha256=evidence['artifact']['sha256'],report_sha256=evidence['report_sha256'],
            report_member=evidence['report_member'],
            invocation_binding=evidence['invocation_binding'],execution_config_sha256=evidence['execution_config_sha256'],
            strategy_sha256=evidence['strategy_sha256'],timerange=evidence['timerange'],fee_multiplier=2,
            historical_profit=metrics['Absolute profit'],historical_drawdown=metrics['Absolute drawdown'],
            trades=metrics['trades'],lookahead='NOT_EXECUTED',recursive='NOT_EXECUTED',economic_qualification='NOT_GRANTED')
        source_binding=evidence.get('input_binding')
        if (out.get('host_execution') is None and type(source_binding) is dict
                and 'registration_record_id' not in source_binding):
            expected['source_execution']='DIRECT_ORIGINAL'
        if 'selection_scope' in coarse:
            if coarse['selection_scope']!='DEVELOPMENT_FINE_ONLY':return False
            expected['selection_scope']=coarse['selection_scope']
        if (request_id!=F.digest(body) or body!=expected
                or terminal_id!=F.digest({k:v for k,v in terminal.items() if k!='record_id'})
                or result['record_id']!=F.digest({k:v for k,v in result.items() if k!='record_id'})):
            return False
        require_request_selection(root, request, minimum_trades=minimum_trades)
        return True
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
        return False


class _CandidateList(list):
    """Eligible candidates plus the stable journal order before filtering."""
    def __init__(self):
        super().__init__()
        self.full_order = []
        self.terminal_ids = {}


def discover_candidates(root, *, minimum_trades, exclude_prepared=False):
    """Find possible terminal IDs; request_for_terminal remains the authority.

    This read-only prefilter does not validate a chain or claim an experiment.
    A later caller must revalidate each name against the original journal.
    """
    if type(minimum_trades) is not int or minimum_trades <= 0:
        raise ValueError('fine_bridge_minimum_trades')
    S = F._core_supply(root)
    results, candidates, seen = {}, _CandidateList(), set()
    unfinished = _unfinished_attempts(root) if exclude_prepared else {}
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
                      and ('selection_scope' not in coarse or coarse['selection_scope']=='DEVELOPMENT_FINE_ONLY')
                      and type(coarse.get('fee_multiplier')) is int and coarse['fee_multiplier']==2
                      and type(trades) is int and trades>=minimum_trades
                      and _positive_finite(net))
            results[name]=row if eligible else None
        elif body.get('state') == 'DECIDED':
            decision=body.get('decision');decision=decision if type(decision) is dict else {}
            if (results.get(name) is not None and body.get('result_record_id')==results[name].get('record_id')
                    and decision.get('action')=='CONTINUE_NEXT_READY'
                    and decision.get('economic_qualification')=='NOT_GRANTED' and name not in seen):
                candidates.full_order.append(name)
                candidates.terminal_ids[name] = row.get('record_id')
                if (not exclude_prepared or F.digest(name) in unfinished
                        or not _already_prepared(root,name,row,results[name],minimum_trades=minimum_trades)):
                    candidates.append(name)
                seen.add(name)
    return candidates


def _failure_signature(root, name, terminal_id, minimum_trades=RESIDENT_MINIMUM_TRADES):
    """Watch only original candidate files; completed attempt records are excluded."""
    import os
    import re
    if not re.fullmatch('[A-Za-z0-9_-]{1,160}', name):
        return F.digest(dict(name=name.encode('utf-8','backslashreplace').decode('utf-8'),
                             terminal_id=terminal_id, invalid_name=True))
    root=Path(root)
    stage=root/'records'/name/'native_history'
    watch=[stage]
    if isinstance(terminal_id,str) and re.fullmatch('[a-f0-9]{64}',terminal_id):
        directory=root/'freeze/fine-analysis-requests'
        watch.extend((directory/(terminal_id+'.json'),directory/f'{terminal_id}.{minimum_trades}.selection'))
    try:
        request=json.loads(_small_regular_file(stage/'REQUEST.json',1_000_000))
        plan=Path(request['plan']['path'])
        parent=plan.parent
        if (parent.parent==root/'freeze/coarse-books'
                and re.fullmatch('[a-f0-9]{64}',parent.name)):
            watch.append(parent)
    except FileNotFoundError:
        pass
    rows=[]
    for origin in watch:
        if origin.resolve(strict=False)!=origin:
            raise ValueError('fine_bridge_watch_boundary')
        paths=[origin]
        if origin.is_dir() and not origin.is_symlink():
            for item in origin.rglob('*'):
                paths.append(item)
                if len(paths)>4096:raise ValueError('fine_bridge_watch_overflow')
        for item in sorted(paths):
            try:
                st=os.lstat(item)
                rows.append([str(item.relative_to(root)),st.st_mode,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns])
            except FileNotFoundError:
                rows.append([str(item.relative_to(root)),'MISSING'])
    code=[]
    for module_path in (globals().get('__file__'),getattr(F,'__file__',None),getattr(H,'__file__',None)):
        if module_path:
            st=os.stat(module_path)
            code.append([str(module_path),st.st_size,st.st_mtime_ns,st.st_ctime_ns])
    return F.digest(dict(terminal_id=terminal_id,files=rows,code=code))


def _safe_failure_signature(root, name, terminal_id, minimum_trades):
    try:
        return _failure_signature(root, name, terminal_id, minimum_trades), None
    except Exception as error:
        safe_name=name.encode('utf-8','backslashreplace').decode('utf-8')
        return F.digest(dict(watch='UNKNOWN',name=safe_name,terminal_id=terminal_id)), error


def _small_regular_file(path, maximum, *, sync=False, empty=False):
    """Read one regular, single-link file without waiting on a FIFO."""
    import os
    import stat
    path=Path(path)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or not (0 if empty else 1)<=st.st_size<=maximum:
            raise ValueError('fine_bridge_state_boundary')
        with os.fdopen(fd,'rb',closefd=False) as stream:
            raw=stream.read(maximum+1)
        try:
            after=os.stat(path,follow_symlinks=False)
        except FileNotFoundError as error:
            raise ValueError('fine_bridge_state_changed') from error
        current=os.fstat(fd)
        def identity(value):
            return (value.st_dev,value.st_ino,value.st_size,value.st_mtime_ns,value.st_ctime_ns)
        if len(raw)!=st.st_size or identity(st)!=identity(current) or identity(current)!=identity(after):
            raise ValueError('fine_bridge_state_changed')
        if sync:
            os.fsync(fd)
        return raw
    finally:
        os.close(fd)


def _small_state_json(path, default, maximum):
    try:
        return json.loads(_small_regular_file(path,maximum))
    except FileNotFoundError:
        return default


def advance_one(root, *, minimum_trades):
    """Prepare at most one request; retain each attempt as a separate original."""
    import re
    import time
    import uuid
    if type(minimum_trades) is not int or not 0 < minimum_trades <= 2_147_483_647:
        raise ValueError('fine_bridge_minimum_trades')
    root = _checked_root(root)
    S = F._core_supply(root)
    state = root/'state'/('fine-analysis-cursor-'+str(minimum_trades)+'.json')
    holds_path = root/'state'/('fine-analysis-holds-'+str(minimum_trades)+'.json')
    holds_dir = root/'state'/('fine-analysis-candidate-holds-'+str(minimum_trades))
    limits_path = root/'state'/('fine-analysis-limits-'+str(minimum_trades)+'.json')
    limits_dir = root/'state'/('fine-analysis-rolling-limits-'+str(minimum_trades))
    events = root/'records'/'fine-analysis-attempts'
    with S.snapshot_writes(root), _bridge_lock(root/'state'/'.fine-analysis-scan.lock'):
        if (state.is_symlink() or holds_path.is_symlink() or holds_dir.is_symlink() or limits_path.is_symlink()
                or limits_dir.is_symlink() or events.is_symlink()):
            raise ValueError('fine_bridge_scan_boundary')
        cursor = _small_state_json(state, {'schema':'qf.fine-analysis-cursor.v2','last_key':None,'sequence':0},S.MAX_STATE)
        if (type(cursor) is not dict or set(cursor) != {'schema','last_key','sequence'}
                or cursor['schema'] != 'qf.fine-analysis-cursor.v2'
                or type(cursor['sequence']) is not int or cursor['sequence'] < 0
                or not (cursor['last_key'] is None or re.fullmatch('[a-f0-9]{64}',str(cursor['last_key'])))):
            raise ValueError('fine_bridge_cursor_changed')
        candidates = discover_candidates(root, minimum_trades=minimum_trades, exclude_prepared=True)
        if not candidates:
            return {'state':'NO_CANDIDATES','candidates':0}
        holds=_small_state_json(holds_path,{'schema':'qf.fine-analysis-holds.v1','entries':{}},S.MAX_STATE)
        if (type(holds) is not dict or set(holds)!={'schema','entries'}
                or holds['schema']!='qf.fine-analysis-holds.v1' or type(holds['entries']) is not dict):
            raise ValueError('fine_bridge_holds_changed')
        for key,value in holds['entries'].items():
            if (not re.fullmatch('[a-f0-9]{64}',str(key)) or type(value) is not dict
                    or set(value)!={'signature','attempts','retry_after'}
                    or not re.fullmatch('[a-f0-9]{64}',str(value['signature']))
                    or type(value['attempts']) is not int or not 1<=value['attempts']<=3
                    or not (value['retry_after'] is None or type(value['retry_after']) in (int,float)
                            and math.isfinite(value['retry_after']))):
                raise ValueError('fine_bridge_holds_changed')
        limits=_small_state_json(limits_path,{'schema':'qf.fine-analysis-limits.v1','entries':{}},S.MAX_STATE)
        if (type(limits) is not dict or set(limits)!={'schema','entries'}
                or limits['schema']!='qf.fine-analysis-limits.v1' or type(limits['entries']) is not dict):
            raise ValueError('fine_bridge_limits_changed')
        for key,value in limits['entries'].items():
            if (not re.fullmatch('[a-f0-9]{64}',str(key)) or type(value) is not dict
                    or set(value)!={'start','attempts'} or type(value['start']) not in (int,float)
                    or not math.isfinite(value['start']) or type(value['attempts']) is not int
                    or not 1<=value['attempts']<=6):
                raise ValueError('fine_bridge_limits_changed')
        keys=[F.digest(x) for x in candidates]
        eligible=dict(zip(keys,candidates))
        ordered=[F.digest(x) for x in getattr(candidates,'full_order',candidates)]
        previous=cursor['last_key']
        start=(ordered.index(previous)+1)%len(ordered) if previous in ordered else 0
        pending=_unfinished_attempts(root)
        terminals=getattr(candidates,'terminal_ids',{})
        now=time.time()
        limits_dir.mkdir(exist_ok=True)
        if limits_dir.resolve(strict=True)!=limits_dir:
            raise ValueError('fine_bridge_limits_boundary')
        holds_dir.mkdir(exist_ok=True)
        if holds_dir.resolve(strict=True)!=holds_dir:
            raise ValueError('fine_bridge_holds_boundary')
        def save_hold(key,value):
            path=holds_dir/(key+'.json')
            if path.is_symlink():
                raise ValueError('fine_bridge_holds_boundary')
            S.atomic(path,{'schema':'qf.fine-analysis-candidate-hold.v1','hold':value})
        def candidate_hold(key):
            path=holds_dir/(key+'.json')
            if path.is_symlink():
                raise ValueError('fine_bridge_holds_boundary')
            migrate=False
            missing=object()
            record=_small_state_json(path,missing,S.MAX_STATE)
            if record is not missing:
                if (type(record) is not dict or set(record)!={'schema','hold'}
                        or record['schema']!='qf.fine-analysis-candidate-hold.v1'):
                    raise ValueError('fine_bridge_holds_changed')
                value=record['hold']
            else:
                value=holds['entries'].get(key)
                if value is not None:
                    migrate=True
            if value is not None and (type(value) is not dict
                    or set(value)!={'signature','attempts','retry_after'}
                    or not re.fullmatch('[a-f0-9]{64}',str(value['signature']))
                    or type(value['attempts']) is not int or not 1<=value['attempts']<=3
                    or not (value['retry_after'] is None or type(value['retry_after']) in (int,float)
                            and math.isfinite(value['retry_after']))):
                raise ValueError('fine_bridge_holds_changed')
            return value,migrate
        def rolling_limit(key):
            path=limits_dir/(key+'.json')
            if path.is_symlink():
                raise ValueError('fine_bridge_limits_boundary')
            migrate=False
            missing=object()
            record=_small_state_json(path,missing,S.MAX_STATE)
            if record is not missing:
                if (type(record) is not dict or set(record)!={'schema','times'}
                        or record['schema']!='qf.fine-analysis-rolling-limit.v1'
                        or type(record['times']) is not list or len(record['times'])>6
                        or any(type(t) not in (int,float) or not math.isfinite(t) for t in record['times'])):
                    raise ValueError('fine_bridge_limits_changed')
                times=record['times']
            elif key in limits['entries']:
                # Legacy fixed-window state has no per-attempt timestamps.
                # Carry every count forward for a full window conservatively.
                times=[now]*limits['entries'][key]['attempts']
                migrate=True
            else:
                times=[]
            # Rebase future entries after a clock rollback; never grant extra
            # attempts merely because the wall clock moved backwards.
            normalized=[min(t,now) for t in times if t>now-86400]
            if normalized!=times:
                migrate=True
            return path,normalized,migrate
        name_key=name=signature=watch_error=None
        selected_limit_path=selected_times=selected_hold=None
        for key in ordered[start:]+ordered[:start]:
            if key not in eligible:continue
            candidate=eligible[key]
            try:
                limit_path,times,limit_migrate=rolling_limit(key)
            except Exception as error:
                import sys
                print('fine_analysis_limit_error:',key,type(error).__name__,str(error)[:128],file=sys.stderr,flush=True)
                continue
            if limit_migrate:
                S.atomic(limit_path,{'schema':'qf.fine-analysis-rolling-limit.v1','times':times})
            if len(times)>=6:
                continue
            try:
                hold,hold_migrate=candidate_hold(key)
            except Exception as error:
                import sys
                print('fine_analysis_hold_error:',key,type(error).__name__,str(error)[:128],file=sys.stderr,flush=True)
                continue
            if hold_migrate:
                save_hold(key,hold)
            sig,error=_safe_failure_signature(root,candidate,terminals.get(candidate),minimum_trades)
            if len(pending.get(key,[]))>=3:
                if not hold or hold['attempts']<3:
                    prior_signatures=[]
                    for prior_id in pending[key]:
                        prior=json.loads(_small_regular_file(events/(prior_id+'.started.json'),50_000))
                        if re.fullmatch('[a-f0-9]{64}',str(prior.get('watch_signature'))):
                            prior_signatures.append(prior['watch_signature'])
                    hold=dict(signature=sig,attempts=3,retry_after=now+86400)
                    save_hold(key,hold)
                    if not prior_signatures or all(previous==sig for previous in prior_signatures):
                        continue
                else:
                    if (hold['signature']==sig and hold['retry_after'] is not None
                            and now<hold['retry_after']):
                        continue
                    # Persist the retry boundary before recovery, so another
                    # abrupt process loss cannot erase the backoff.
                    hold=dict(signature=sig,attempts=3,retry_after=now+86400)
                    save_hold(key,hold)
            if (hold and hold['signature']==sig and key not in pending
                    and hold['retry_after'] is not None and now<hold['retry_after']):
                continue
            name_key,name,signature,watch_error=key,candidate,sig,error
            selected_limit_path,selected_times,selected_hold=limit_path,times,hold
            break
        if name is None:
            return {'state':'WAIT_FINE_RETRY','candidates':len(candidates)}
        safe_name=name.encode('utf-8','backslashreplace').decode('utf-8')
        sequence=cursor['sequence']+1
        started_at=S.now()
        if (root/'records').resolve(strict=True) != root/'records':
            raise ValueError('fine_bridge_scan_boundary')
        events.mkdir(exist_ok=True)
        if events.resolve(strict=True) != events:
            raise ValueError('fine_bridge_scan_boundary')
        prior_unfinished = _unfinished_attempts(root).get(name_key, [])
        event_id=uuid.uuid4().hex
        S.atomic(selected_limit_path,{'schema':'qf.fine-analysis-rolling-limit.v1',
                                      'times':selected_times+[now]})
        started=dict(schema='qf.fine-analysis-attempt.v1',event_id=event_id,
                     phase='STARTED',experiment_id=safe_name,experiment_key=name_key,
                     sequence=sequence,started_at=started_at,minimum_trades=minimum_trades,
                     watch_signature=signature)
        S.exclusive(events/(event_id+'.started.json'), S.canonical(started)+b'\n', single_link=True)
        try:
            if watch_error is not None:
                raise watch_error
            if not re.fullmatch('[A-Za-z0-9_-]{1,160}', name):
                raise ValueError('fine_bridge_experiment_name')
            result=persist_request(root, name, minimum_trades=minimum_trades)
            attempt={'experiment_id':safe_name,'experiment_key':name_key,'minimum_trades':minimum_trades,'state':result['state'],
                     'request_id':result['request_id'],'isolated_originals':result['isolated_originals']}
        except Exception as error:
            attempt={'experiment_id':safe_name,'experiment_key':name_key,'minimum_trades':minimum_trades,'state':'INSPECT',
                     'error':(type(error).__name__+': '+str(error)[:256]).encode('utf-8','backslashreplace').decode('utf-8')}
        event=dict(schema='qf.fine-analysis-attempt.v1',event_id=event_id,phase='FINISHED',sequence=sequence,started_at=started_at,finished_at=S.now(),**attempt)
        S.exclusive(events/(event_id+'.finished.json'), S.canonical(event)+b'\n', single_link=True)
        old=selected_hold
        if attempt['state']=='INSPECT':
            current=signature if watch_error is not None else _safe_failure_signature(root,name,terminals.get(name),minimum_trades)[0]
            count=min(3,old['attempts']+1) if old and old['signature']==current else 1
            save_hold(name_key,dict(signature=current,attempts=count,
                retry_after=time.time()+(86400 if count==3 else 30*(2**(count-1)))))
        elif old:
            save_hold(name_key,None)
        for prior_id in prior_unfinished:
            recovered=dict(schema='qf.fine-analysis-retry.v1',event_id=prior_id,
                           phase='FOLLOWED_BY_RETRY',retry_event_id=event_id,
                           retry_state=attempt['state'],recorded_at=S.now())
            S.exclusive(events/(prior_id+'.recovered.json'), S.canonical(recovered)+b'\n', single_link=True)
        S.atomic(state,{'schema':'qf.fine-analysis-cursor.v2','last_key':name_key,'sequence':sequence})
        return dict(attempt, candidates=len(candidates), event_id=event_id)


def persist_isolated_analysis_original(root, experiment_id, *, minimum_trades,
                                       expected_request_id, variant_source, pit_manifest,
                                       expected_variant_sha256, expected_pit_sha256,
                                       analysis_kind, invocation_sha256, output_bytes):
    """Retain isolated diagnostic bytes' identity; never register a job or qualify it.

    The source request is revalidated through the existing original terminal path.
    PIT semantics, variant lineage and actual execution remain explicitly unverified.
    The bytes of diagnostics are not persisted here; caller preserves those originals.
    """
    import hashlib
    import re
    def sha(raw):
        return hashlib.sha256(raw).hexdigest()
    def hexdigest(value):
        return type(value) is str and re.fullmatch(r'[0-9a-f]{64}',value) is not None
    if (analysis_kind not in ('lookahead','recursive')
            or not all(hexdigest(x) for x in (expected_request_id,expected_variant_sha256,
                                                expected_pit_sha256,invocation_sha256))
            or type(variant_source) is not bytes or not variant_source
            or type(pit_manifest) is not bytes or not 0<len(pit_manifest)<=8000000
            or type(output_bytes) is not bytes or not 0<len(output_bytes)<=8000000):
        raise ValueError('isolated_analysis_input_invalid')
    if sha(variant_source)!=expected_variant_sha256 or sha(pit_manifest)!=expected_pit_sha256:
        raise ValueError('isolated_analysis_input_changed')
    root=_checked_root(root)
    S=F._core_supply(root)
    with S.snapshot_writes(root), _bridge_lock(root/'state'/'.fine-analysis-requests.lock'):
        request=request_for_terminal(root,experiment_id,minimum_trades=minimum_trades)
        body={k:v for k,v in request.items() if k not in ('request_id','isolated_originals','selection_minimum_trades')}
        if (request.get('request_id')!=expected_request_id or F.digest(body)!=expected_request_id
                or request.get('economic_qualification')!='NOT_GRANTED'
                or any(not hexdigest(request.get(k)) for k in ('registration_record_id','result_record_id',
                                                                 'terminal_record_id','packet_sha256','strategy_sha256'))):
            raise ValueError('isolated_analysis_request_changed')
        identity=dict(schema='qf.isolated-analysis-original.v1',request_id=expected_request_id,
                      registration_record_id=request['registration_record_id'],result_record_id=request['result_record_id'],
                      terminal_record_id=request['terminal_record_id'],packet_sha256=request['packet_sha256'],
                      original_strategy_sha256=request['strategy_sha256'],variant_strategy_sha256=expected_variant_sha256,
                      pit_manifest_sha256=expected_pit_sha256,analysis_kind=analysis_kind,
                      invocation_sha256=invocation_sha256)
        record=dict(**identity,output_sha256=sha(output_bytes),pit_provenance='UNVERIFIED',
                    variant_lineage='UNVERIFIED',execution_receipt='UNVERIFIED',
                    consumer='NOT_CONNECTED',economic_qualification='NOT_GRANTED')
        directory=root/'freeze'/'isolated-analysis-originals'
        directory.mkdir(exist_ok=True)
        if directory.resolve(strict=True)!=directory:raise ValueError('isolated_analysis_directory_boundary')
        path=directory/(F.digest(identity)+'.json')
        state=_persist_original(S,path,S.canonical(record)+b'\n','isolated_analysis_original_changed')
        return dict(state=state,record=record)
