"""Economic qualification requires successful analyses of the frozen input.

L1 lightweight results may remain UNKNOWN. Zero process exit alone is not PASS:
lookahead CSV must contain the requested strategy and no bias; recursive output
must report no variance and no indicator lookahead, with no variance table.
TEST queue choices retain UNKNOWN conclusions without granting qualification.
"""
import csv
import math
import re
from copy import deepcopy
from pathlib import Path
import supply_core as S


class AnalysisEvidenceRequired(ValueError):
    """Preserve the unsigned result while scheduling other research.

    This wait is terminal only for the research plan, never evidence of PASS,
    delivery, or L4 qualification. A validated analysis helper must explicitly
    make the original job RESULT_READY again; this consumer never retries it.
    """


NATIVE_H9_PROFILE = 'R55_NATIVE_H9_ETH_TEST_V1'
CONFIGURED_TEST_PROFILE = 'R55_CONFIGURED_STUDY_TEST_V1'
CONFIGURED_ANALYSIS_POLICY = 'FT10_CONFIGURED_NO_AVAILABLE_CAPITAL_V1'
TEST_POOL_ORDER = 'DOUBLE_COST_POSITIVE_THEN_POSITIVE_FOLDS'
# Self-contained in the existing Mini source closure; receiver parity is tested.
CONFIGURED_AUTHORIZED_PAIRS = frozenset(symbol+'/USDT:USDT' for symbol in
    ('BTC','ETH','BNB','SOL','ZEC','XRP','HYPE','DOGE','1000PEPE','ENA','SUI','PUMP','XAU','XAG'))


def configured_pool_rank(original):
    if original.get('research_scope') == 'SINGLE_TARGET_CROSS_SECTION_SHADOW':
        return None
    rows = original['runs']
    if [r.get('tag') for r in rows] != ['main','cost2x','wf1','wf2','wf3','wf4','wf5']:
        raise ValueError('configured_pool_stages')
    if any(r['core_result'].get('exit_code') != 0 or r['core_result'].get('timed_out')
           or r['core_result'].get('resource_stop') for r in rows):
        return None
    profits = [r['metrics']['Absolute profit'] for r in rows]
    if any(type(x) not in (int,float) or not math.isfinite(x) for x in profits):
        raise ValueError('configured_pool_metrics')
    if type(rows[0]['metrics'].get('trades')) is not int or rows[0]['metrics']['trades'] <= 0:
        return None
    return (original.get('economic_candidate_criteria_passed') is True,
            profits[1] > 0, sum(x > 0 for x in profits[2:]), -int(original['item']))


def configured_package_selection(root, original):
    """A package decision is separate from the immutable research result."""
    path = Path(root)/'items'/original['item']/'configured_test_package_selection.json'
    if not path.exists():
        return None
    value = S.load(path)
    if (value.get('selection') != TEST_POOL_ORDER or value.get('state') != 'TEST_SELECTED'
            or value.get('result_sha256') != S.file_hash(path.with_name('result.json'))
            or any(value.get(k) != original.get(k) for k in ('item','attempt_id','candidate_hash'))
            or value.get('mode') != 'TEST' or value.get('live') is not False):
        raise ValueError('configured_package_selection_changed')
    return {'path':str(path.relative_to(root)), 'sha256':S.file_hash(path)}


def select_pending_configured_test(root):
    """Pick one unbundled current result, without rewriting trials or old ZIPs.

    Ranking is only a TEST queue order. Sample/analysis conclusions remain data;
    it grants no economic qualification and never renews an existing package.
    """
    from producer import runtime_context_v1 as R
    root = Path(root)
    if not R.native_mode():
        return
    # Reader-first rollout: disabling new choices preserves all new/old rows,
    # pending upload, feedback and L1. Never downgrade to an incompatible reader.
    if S.load(root/'freeze/result_delivery.json',{}).get('ranked_test_pool_enabled') is not True:
        return
    configuration = root/'config/node_research.json'
    if not configuration.is_file():
        return
    policy = R.native_policy(root)
    if 'configured_test' not in policy:
        return
    configured = configured_test_policy(policy['configured_test'])
    pool = configured.get('pairs')
    pairs = pool if pool is not None else [configured['pair']]
    state = S.state_locked(root)
    before = state.get('native_test',{}).get('configured_candidate')
    if before and before.get('state') not in ('PACKAGED','ANALYSIS_FAIL','ANALYSIS_UNKNOWN'):
        return
    if before and before.get('state') == 'PACKAGED':
        row = S.load(root/'outbox'/(before['package_id']+'.queued'),{})
        if row.get('status') not in ('VERIFIED','DRYRUN','LIVE','REJECTED'):
            return
    import continuing_plan as C
    # A reviewed queue schedules development comparisons only. Its trials
    # never replace the separately adopted configured TEST candidate pool.
    if C.research_queue(root) is not None:
        return
    current = C.node_research(root)
    windows = current['value'].get('training_intervals', [current['value']['training_interval']])
    # Every predeclared arm is eligible; unrelated historical configurations
    # remain outside this queue. Use the same normalization as the runner.
    current_configs = {C.node_research(root, interval=window)['sha256'] for window in windows}
    current_questions = None
    if current['value']['schema_version'] == 2:
        # Catalogue growth is not a new economic question. Reuse a committed
        # original when its frozen data, parameters AND evaluation still match.
        context = R.local_context(root,state['input_version_current'])
        if not C.matches_node_research(root,context['manifest']['identity']['research_configuration']):
            return
        current_questions = {}
        for member in C.research_catalogue(root,context)['identity']['members']:
            # The new panel method is a preregistered single-target shadow arm.
            # It has not been validated as the Hub's executing portfolio.
            if member.get('research_panel'):continue
            economic,evaluation = R._fresh_input(C.research_pair(context,member['pair']))
            question = S.digest(dict(economic,pair=member['pair'],
                mechanism_semantic_sha256=member['mechanism_semantic_sha256']))
            current_questions[question] = evaluation
    best = None
    for job in S.jobs(root):
        if (job.get('status') not in ('LOCAL_RESULT_READY','PACKAGED')
                or job.get('research_pair') not in pairs or job.get('research_panel')):
            continue
        if job.get('execution_pairs') and (pool is None or not set(job['execution_pairs']) <= set(pairs)):
            continue
        if current_questions is None:
            if job.get('research_config_sha256') not in current_configs:continue
        else:
            question = job.get('research_question_sha256')
            if question not in current_questions:continue
        package = policy['producer_id']+'-item'+job['item']+'-'+job['param_id']+'-r55cfgv1'
        if pool is not None and (root/'outbox'/(package+'.queued')).exists():
            continue  # An explicitly adopted pool advances without renewing old packages.
        path = root/'items'/job['item']/'result.json'
        held = path.with_name('native_package_hold.json')
        try:
            if current_questions is not None:
                plan = R.frozen_job_plan(root,state,job)
                if plan['identity']['rule'] != current_questions[question]:continue
            hold = S.load(held,{})
            if type(hold) is not dict:
                raise ValueError('configured_pool_hold_document')
            if hold.get('quarantined_result_sha256') == job.get('result_sha256'):
                continue
            original = S.load(path)
            if (type(original) is not dict or S.file_hash(path) != job['result_sha256']
                    or original.get('configured_test_profile') not in (
                        (None,CONFIGURED_TEST_PROFILE) if current_questions is not None
                        else (CONFIGURED_TEST_PROFILE,))
                    or original.get('research_status') != 'LOCAL_UNSIGNED_COMPLETE'
                    or original.get('research_config_sha256') != job['research_config_sha256']
                    or any(original.get(k) != job[k] for k in ('item','attempt_id','candidate_hash'))):
                raise ValueError('configured_pool_original_binding')
            rank = configured_pool_rank(original)
            if rank is None:
                continue
            if best is None or rank > best[0]:
                best = rank, job, original
        except (OSError,ValueError,KeyError,TypeError):
            continue  # A bad original cannot stop other legal research/results.
    if best is None:
        return
    rank, job, original = best
    package = policy['producer_id']+'-item'+job['item']+'-'+job['param_id']+'-r55cfgv1'
    if (root/'outbox'/(package+'.queued')).exists():
        return  # Preserve the legacy winner and never re-sign a racing publication.
    # Validate the winner's real logs/ZIPs/config before a decision or signature.
    # A broken original is isolated; another pool member can win next tick.
    try:
        import node_runtime_v1 as Node
        Node.validate_local_result(root,job)
    except (OSError,ValueError,KeyError,TypeError) as error:
        S.atomic(root/'items'/job['item']/'native_package_hold.json',{
            'state':'WAIT_CONFIGURED_ORIGINAL', 'item':job['item'],
            'quarantined_result_sha256':job['result_sha256'],
            'reason':type(error).__name__+':'+str(error)[:120], 'blocks_L1':False})
        return
    path = root/'items'/job['item']/'configured_test_package_selection.json'
    selected = S.load(path) if path.exists() else dict(
        **{k:job[k] for k in ('item','attempt_id','candidate_hash')},
        state='TEST_SELECTED', profile=CONFIGURED_TEST_PROFILE,
        family=frozen_job_family(root,R.frozen_job_plan(root,state,job)),
        pair=job['research_pair'], policy_sha256=S.digest(policy['configured_test']),
        declared_at=S.now(), selection=TEST_POOL_ORDER, mode='TEST', live=False,
        result_sha256=job['result_sha256'], rank=list(rank[:3]),
        economic_qualification='NOT_GRANTED')
    if not path.exists():
        S.exclusive(path,S.canonical(selected)+b'\n')
    configured_package_selection(root,original)
    with S.lock(root/'state/.core-write.lock'):
        state = S.state_locked(root)
        if state.get('native_test',{}).get('configured_candidate') != before:
            return  # Another committed decision wins; immutable decision retained.
        state['native_test']['configured_candidate'] = selected
        S.save_state(root,state)
    return selected


def frozen_job_family(root,plan):
    import json
    import continuing_plan as C
    ref=plan['catalogue_ref'];path=C._safe(root,ref['path']);raw=path.read_bytes()
    if S.digest(raw)!=ref['sha256']:raise ValueError('research_family_catalogue_changed')
    catalogue=json.loads(raw);members=[m for m in catalogue['identity']['members']if m['member_id']==plan['member_id']]
    if len(members)!=1 or members[0]['family']not in('trend','breakout','mean_reversion'):
        raise ValueError('research_family_member')
    return members[0]['family']


def configured_test_policy(value):
    """Keep the legacy ETH lane; an explicit pool ranks unsigned single targets."""
    expected = {'profile':CONFIGURED_TEST_PROFILE, 'pair':'ETH/USDT:USDT',
        'selection':'FIRST_SAMPLE_SUFFICIENT_IN_FROZEN_ORDER',
        'minimum_comparable_rounds':30, 'mode':'TEST', 'live':False}
    if type(value) is dict and 'pairs' in value:
        pairs = value['pairs']
        if (type(pairs) is not list or not 1 <= len(pairs) <= len(CONFIGURED_AUTHORIZED_PAIRS)
                or any(type(pair) is not str for pair in pairs)
                or len(set(pairs)) != len(pairs) or not set(pairs) <= CONFIGURED_AUTHORIZED_PAIRS):
            raise ValueError('configured_TEST_policy')
        expected.pop('pair')
        expected.update(pairs=pairs,selection=TEST_POOL_ORDER)
    if (type(value) is not dict or set(value) != set(expected)
            or any(type(value.get(k)) is not type(v) or value[k] != v for k,v in expected.items())):
        raise ValueError('configured_TEST_policy')
    return value


def select_configured_test(root, job, family, policy):
    policy = configured_test_policy(policy)
    if 'pairs' in policy or 'execution_pairs' in job:
        return False  # Pool/joint selection consumes originals in the existing ranked step.
    if job.get('research_panel') or job.get('research_pair') != policy['pair']:
        return False
    with S.lock(Path(root)/'state/.core-write.lock'):
        state = S.state_locked(root)
        book = state['native_test']
        prior = book.get('configured_candidate')
        if prior and prior.get('selection') == TEST_POOL_ORDER:
            return False  # Packaging ranks committed originals; L1 stays unsigned.
        identity = {k:job[k] for k in ('item','attempt_id','candidate_hash')}
        if prior is not None:
            if type(prior) is not dict:
                raise ValueError('configured_TEST_selection_unknown')
            if all(prior.get(k) == v for k,v in identity.items()):
                return prior.get('state') == 'DECLARED'
            if prior.get('state') not in ('ANALYSIS_FAIL', 'ANALYSIS_UNKNOWN'):
                parent = job.get('parent_feedback')
                if parent is None or prior.get('state') != 'PACKAGED':
                    return False
                from consume_feedback import validate_native_parent
                validate_native_parent(root,parent,family,policy['pair'])
                feedback = S.load(Path(root)/'state/feedback_consumed.json')
                reception = feedback['receptions'][parent['feedback_key']]
                if reception['payload']['event']['package_sha256'] != prior.get('package_sha256'):
                    raise ValueError('configured_TEST_parent_package')
        selected = dict(identity, state='DECLARED', profile=CONFIGURED_TEST_PROFILE,
            family=family, pair=policy['pair'], policy_sha256=S.digest(policy),
            declared_at=S.now(), selection=policy['selection'])
        if 'parent_feedback' in job:
            selected['parent_feedback'] = job['parent_feedback']
        book['configured_candidate'] = selected
        S.save_state(root,state)
    return True


def finish_configured_test(root, job, record):
    """Commit the real analysis outcome after publication of its original."""
    statuses = [record[tag]['analysis_status'] for tag in ('lookahead','recursive')]
    status = ('ANALYSIS_PASS' if statuses == ['PASS','PASS'] else
              'ANALYSIS_FAIL' if 'FAIL' in statuses else 'ANALYSIS_UNKNOWN')
    with S.lock(Path(root)/'state/.core-write.lock'):
        state = S.state_locked(root)
        selected = state['native_test']['configured_candidate']
        if (selected.get('state') != 'DECLARED'
                or any(selected.get(k) != job[k] for k in ('item','attempt_id','candidate_hash'))):
            raise ValueError('configured_TEST_selection_changed')
        selected.update(state=status,
            result_sha256=S.file_hash(Path(root)/'items'/job['item']/'result.json'),
            analysis_status=dict(zip(('lookahead','recursive'),statuses)))
        S.save_state(root,state)
    return status
# Fixed FT2026.10 schema default. Its CSV exporter writes only totals strictly
# greater than this value; the canonical command never lowers the default.
NATIVE_H9_MIN_LOOKAHEAD_SIGNALS = 10
NATIVE_H9_DIAGNOSTIC_POLICY = 'FT10_DIAGNOSTIC_NO_AVAILABLE_CAPITAL_V1'
NATIVE_H9_DIAGNOSTIC_SOURCE_PINS = {
    'freqtrade/optimize/analysis/lookahead_helpers.py':
        'aa1c45539c5077c5160ab9346014ea5bf6f1e7b0114a38571f326d293e2296ae',
    'freqtrade/wallets.py':
        '6a4809524fbb3ed44afba98ba8bdc7f4d8b79627c25210585ef86165ae263370'}



def native_h9_arm_fields(param):
    """The three fixed H9 arms; P1 keeps its original unmarked identity."""
    if param == 'P1':
        return {}
    arms = {
        'BO1': ('breakout_none', 'QFThinBO1'),
        'MR1': ('mean_reversion_none', 'QFThinMR1'),
    }
    if type(param) is not str or param not in arms:
        raise ValueError('native_h9_parameter_not_frozen')
    arm, strategy = arms[param]
    return {'native_h9_arm': arm, 'param_id': param, 'strategy_class': strategy,
            'analysis_config_policy': NATIVE_H9_DIAGNOSTIC_POLICY}


def _native_h9_analysis_scope(analysis_config_policy, strategy):
    if analysis_config_policy is None and strategy == 'QFThinP1':
        return 'config.json'
    if analysis_config_policy == NATIVE_H9_DIAGNOSTIC_POLICY and strategy in ('QFThinBO1', 'QFThinMR1'):
        return 'config_analysis.json'
    if (analysis_config_policy == CONFIGURED_ANALYSIS_POLICY
            and type(strategy) is str and re.fullmatch('(?:QFThinNR|QFForward)[0-9a-f]{16}', strategy)):
        return 'config_analysis.json'
    raise ValueError('native_h9_analysis_policy_or_strategy')


def configured_analysis_config(config, *, strategy):
    """Keep the research configuration intact; normalize only the FT diagnostic."""
    _native_h9_analysis_scope(CONFIGURED_ANALYSIS_POLICY, strategy)
    if type(config) is not dict or config.get('dry_run') is not True:
        raise ValueError('configured_analysis_TEST_configuration')
    derived = deepcopy(config)
    removed = {}
    if 'available_capital' in derived:
        value = derived.pop('available_capital')
        if type(value) not in (int, float) or not 0 < value < float('inf'):
            raise ValueError('configured_analysis_capital')
        removed['available_capital'] = value
    normalization = {
        'policy': CONFIGURED_ANALYSIS_POLICY, 'diagnostic_only': True,
        'base_execution_config_sha256': S.digest(S.canonical(config)+b'\n'),
        'analysis_config_sha256': S.digest(S.canonical(derived)+b'\n'),
        'removed_fields': removed, 'economic_backtest_config_changed': False,
        'source': 'OFFICIAL_FREQTRADE_2026.10_DIAGNOSTIC_OVERRIDES',
        'official_source_sha256': deepcopy(NATIVE_H9_DIAGNOSTIC_SOURCE_PINS)}
    return derived, normalization


def configured_analysis_argv(root, item, tag, config, timerange, *, strategy):
    """Use the completed study's frozen range, class and private stage paths."""
    from datetime import datetime
    _native_h9_analysis_scope(CONFIGURED_ANALYSIS_POLICY, strategy)
    if (tag not in ('lookahead', 'recursive') or type(item) is not str
            or not re.fullmatch('[1-9][0-9]{0,11}', item)
            or type(timerange) is not str or not re.fullmatch('[0-9]{8}-[0-9]{8}', timerange)):
        raise ValueError('configured_analysis_scope')
    start, end = (datetime.strptime(v, '%Y%m%d') for v in timerange.split('-'))
    if start >= end:
        raise ValueError('configured_analysis_interval')
    directory = Path(root)/'items'/item
    args = ['-m', 'freqtrade', tag+'-analysis',
        '--config', str(directory/'execution/config_analysis.json'),
        '--datadir', config['datadir'], '--data-format-ohlcv', 'json',
        '--userdir', str(directory/'stages'/tag/'user_data'),
        '--strategy-path', str(directory/'execution/strategies'), '--strategy', strategy,
        '--timeframe', '1h', '--timerange', timerange]
    if tag == 'lookahead':
        args += ['--lookahead-analysis-exportfilename', str(directory/'lookahead.csv')]
    return args


def configured_original(root, supplied):
    """Read a current-source study by its immutable job and original receipts."""
    import json
    import node_runtime_v1 as Node
    from producer import runtime_context_v1 as R
    root = Path(root)
    item = supplied.get('item')
    if (type(item) is not str or not re.fullmatch('[1-9][0-9]{0,11}',item)
            or supplied.get('configured_test_profile') not in (None,CONFIGURED_TEST_PROFILE)):
        raise ValueError('configured_TEST_original_identity')
    path = R.C._safe(root,'items/'+item+'/result.json')
    if not path.is_file() or not 0 < path.stat().st_size <= S.MAX_STATE:
        raise ValueError('configured_TEST_original_bound')
    raw = path.read_bytes(); original = json.loads(raw)
    jobs = [j for j in S.jobs(root) if j.get('item') == item]
    if (original.get('research_scope') == 'SINGLE_TARGET_CROSS_SECTION_SHADOW'
            or any(j.get('research_panel') for j in jobs)):
        raise ValueError('configured_TEST_shadow_not_deployable')
    if (len(jobs) != 1 or jobs[0].get('status') not in ('LOCAL_RESULT_READY','PACKAGED')
            or jobs[0].get('research_pair') is None or jobs[0].get('result_sha256') != S.digest(raw)
            or original.get('configured_test_selected') is not True
               and configured_package_selection(root,original) is None
            or original.get('research_status') != 'LOCAL_UNSIGNED_COMPLETE'):
        raise ValueError('configured_TEST_original_job')
    verified = Node.validate_local_result(root,jobs[0])
    if S.canonical(verified) != S.canonical(original):
        raise ValueError('configured_TEST_original_changed')
    plan = R.frozen_job_plan(root,S.state_locked(root),jobs[0])
    context = R.C.research_pair(R.local_context(root,plan['binding']['input_version']),jobs[0]['research_pair'])
    if (original.get('configured_test_profile') != CONFIGURED_TEST_PROFILE
            and (context['research_configuration']['schema_version'] != 2
                 or configured_package_selection(root,original) is None)):
        raise ValueError('configured_TEST_original_profile')
    context = dict(context,native_configured_plan=plan,family=frozen_job_family(root,plan),
                   pair=jobs[0]['research_pair'])
    return original,raw,jobs[0],context


def configured_packaging_view(root, supplied):
    """Project the existing Core package fields; preserve every research byte."""
    original,raw,job,context = configured_original(root,supplied)
    runs = original['runs']
    if [r.get('tag') for r in runs] != ['main','cost2x','wf1','wf2','wf3','wf4','wf5']:
        raise ValueError('configured_TEST_seven_original_stages')
    def stage(row):
        value = deepcopy(row['core_result'])
        value.update(metrics=deepcopy(row['metrics']),timerange=row['interval'])
        return value
    directory = Path(root)/'items'/job['item']/'execution'
    cfg = S.load(directory/'config.json'); doubled = S.load(directory/'config_cost2x.json')
    view = deepcopy(original)
    if original.get('configured_test_profile') is None:
        # Metadata belongs to this new package view, not to the immutable trial.
        from producer import runtime_context_v1 as R
        policy = configured_test_policy(R.native_policy(root)['configured_test'])
        view.update(configured_test_profile=CONFIGURED_TEST_PROFILE,
            configured_test_policy_sha256=S.digest(policy),configured_test_selected=False,
            strategy_class='QFThin'+job['param_id'],family=context['family'])
    view.update(research_status='COMPLETE',configured_result_sha256=S.digest(raw),
        main=stage(runs[0]),cost2x=stage(runs[1]),walk_forward=[stage(r) for r in runs[2:]],
        fees={'declared':cfg['fee'],'doubled':doubled['fee']},generated_at_utc=original['generated_at'])
    selection = configured_package_selection(root,original)
    if selection is not None:
        view['configured_package_selection_ref'] = selection
    if S.canonical(supplied) not in (S.canonical(original),S.canonical(view)):
        raise ValueError('configured_TEST_package_view_changed')
    return view,context


def _require_configured(root, supplied):
    view,_ = configured_packaging_view(root,supplied)
    if view.get('configured_package_selection_ref'):
        return {tag:view[tag].get('analysis_status','UNKNOWN') for tag in ('lookahead','recursive')} | {
            'input_binding':view['input_binding'], 'sidecar_sha256':None,
            'configured_result_sha256':view['configured_result_sha256'],
            'qualification':'TEST_ONLY_NOT_GRANTED'}
    if any(view[tag].get('analysis_status') != 'PASS' for tag in ('lookahead','recursive')):
        raise ValueError('configured_TEST_analysis_not_passed')
    return {'lookahead':'PASS','recursive':'PASS','input_binding':view['input_binding'],
        'sidecar_sha256':None,'configured_result_sha256':view['configured_result_sha256']}


def native_h9_diagnostic_config(config, *, analysis_config_policy, strategy):
    """Only the declared BO1/MR1 diagnostics remove the conflicting capital cap.

    The economic config and its stake/fee/window are never modified. Official
    FT10 lookahead still applies its own 10k stake/1e9 wallet overrides.
    """
    if (_native_h9_analysis_scope(analysis_config_policy, strategy) != 'config_analysis.json'
            or type(config) is not dict or 'available_capital' not in config
            or type(config['available_capital']) not in (int, float)
            or not 0 < config['available_capital'] < float('inf')
            or config.get('dry_run') is not True):
        raise ValueError('native_h9_diagnostic_config_basis')
    derived = deepcopy(config)
    removed = derived.pop('available_capital')
    normalization = {
        'policy': NATIVE_H9_DIAGNOSTIC_POLICY, 'diagnostic_only': True,
        'base_execution_config_sha256': S.digest(S.canonical(config)+b'\n'),
        'analysis_config_sha256': S.digest(S.canonical(derived)+b'\n'),
        'removed_fields': {'available_capital': removed},
        'economic_backtest_config_changed': False,
        'source': 'OFFICIAL_FREQTRADE_2026.10_DIAGNOSTIC_OVERRIDES',
        'official_source_sha256': deepcopy(NATIVE_H9_DIAGNOSTIC_SOURCE_PINS),
        'expected_official_lookahead_overrides': {
            'stake_amount': 10000, 'minimum_dry_run_wallet': 1000000000,
            'max_open_trades': -1}}
    return derived, normalization


def native_h9_argv(root, item, tag, config, timerange, *, analysis_config_policy=None,
                   strategy='QFThinP1'):
    """The explicit FT10 H9 profile, never an override of the legacy template."""
    if (tag not in ('lookahead', 'recursive') or timerange != '20250601-20260228'
            or type(item) is not str or not re.fullmatch(r'[1-9][0-9]{0,11}', item)):
        raise ValueError('native_h9_analysis_scope')
    filename = _native_h9_analysis_scope(analysis_config_policy, strategy)
    directory = Path(root)/'items'/item
    args = ['-m', 'freqtrade', tag+'-analysis', '--config', str(directory/'execution'/filename),
        '--datadir', config['datadir'], '--data-format-ohlcv', 'json',
        '--userdir', str(directory/'stages'/tag/'user_data'),
        '--strategy-path', str(directory/'execution/strategies'), '--strategy', strategy,
        '--timeframe', '1h', '--timerange', timerange]
    if tag == 'lookahead':
        args += ['--lookahead-analysis-exportfilename', str(directory/'lookahead.csv')]
    return args


def native_h9_analysis_conclusion(root, item, tag, row, *, analysis_config_policy=None,
                                  strategy='QFThinP1'):
    """Only classify observed output. Receipt/input authority is checked later."""
    try:
        _native_h9_analysis_scope(analysis_config_policy, strategy)
        if tag not in ('lookahead', 'recursive') or type(row) is not dict:
            return 'UNKNOWN'
        core = row['core_result']
        if core.get('exit_code') != 0 or core.get('timed_out') or core.get('resource_stop'):
            return 'UNKNOWN'
        directory = Path(root)/'items'/item
        output = []
        for stream in ('stdout', 'stderr'):
            path = directory/(tag+'.'+stream+'.txt')
            if (path.is_symlink() or not path.is_file() or path.stat().st_size > 16000000
                    or core.get(stream+'_path') != str(path)
                    or S.file_hash(path) != row.get(stream+'_sha256')):
                return 'UNKNOWN'
            output.append(path.read_text(encoding='utf-8', errors='strict'))
        if tag == 'lookahead':
            path = directory/'lookahead.csv'
            refs = row.get('analysis_artifacts')
            if (type(refs) is not list or len(refs) != 1 or path.is_symlink()
                    or not path.is_file() or not 0 < path.stat().st_size <= 50000
                    or refs != [{'path':str(path),'bytes':path.stat().st_size,'sha256':S.file_hash(path)}]):
                return 'UNKNOWN'
            if refs[0] not in core.get('artifacts',[]):
                return 'UNKNOWN'
            with path.open(newline='', encoding='utf-8') as handle:
                reader = csv.DictReader(handle)
                rows = list(reader)
                columns = reader.fieldnames
            minimum = 20 if strategy.startswith('QFForward') else NATIVE_H9_MIN_LOOKAHEAD_SIGNALS + 1
            if (not columns or len(set(columns)) != len(columns) or len(rows) != 1 or None in rows[0]
                    or rows[0].get('strategy') != strategy
                    or rows[0].get('has_bias') != 'False'
                    or int(rows[0].get('total_signals', '0')) < minimum
                    or rows[0].get('biased_entry_signals') != '0'
                    or rows[0].get('biased_exit_signals') != '0'
                    or rows[0].get('biased_indicators') not in ('', None)):
                return 'UNKNOWN'
        else:
            text = '\n'.join(output)
            if (row.get('analysis_artifacts') != []
                    or 'No variance on indicator(s) found due to recursive formula.' not in text
                    or 'No lookahead bias on indicators found.' not in text
                    or 'Recursive Analysis' in text or '=> found lookahead in indicator' in text):
                return 'UNKNOWN'
        return 'PASS'
    except (ValueError, TypeError, KeyError, OSError, UnicodeError, csv.Error):
        return 'UNKNOWN'


def _require_native_h9(root, supplied):
    import json
    import research_item as Core
    import node_runtime_v1 as Node
    from producer import runtime_context_v1 as R
    item = supplied.get('item')
    if (type(item) is not str or not re.fullmatch(r'[1-9][0-9]{0,11}', item)
            or supplied.get('native_h9_profile') != NATIVE_H9_PROFILE):
        raise ValueError('native_h9_analysis_identity')
    path = Path(root)/'items'/item/'result.json'
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= S.MAX_STATE:
        raise ValueError('native_h9_immutable_result_required')
    raw = path.read_bytes()
    original = json.loads(raw)
    if type(original) is not dict:
        raise ValueError('native_h9_immutable_result_required')
    # A packaging view may add deterministic Core fields; all Native originals
    # remain identical. The immutable result never contains its own SHA.
    if S.canonical(supplied) != S.canonical(original):
        bound_fields = {k:v for k,v in original.items() if k != 'research_status'}
        if (supplied.get('native_h9_result_sha256') != S.digest(raw)
                or not set(bound_fields) <= set(supplied)
                or S.canonical({k:supplied[k] for k in bound_fields}) != S.canonical(bound_fields)
                or supplied.get('research_status') != 'COMPLETE'):
            raise ValueError('native_h9_package_view_original_changed')
    if (original.get('native_h9_profile') != NATIVE_H9_PROFILE
            or original.get('research_status') != 'LOCAL_UNSIGNED_COMPLETE'
            or type(original.get('native_h9_version')) is not str
            or not re.fullmatch('[0-9a-f]{64}', original['native_h9_version'])):
        raise ValueError('native_h9_completed_original_required')
    jobs = [j for j in S.jobs(root) if j.get('item') == item]
    if (len(jobs) != 1 or jobs[0].get('native_h9_version') != original['native_h9_version']
            or jobs[0].get('status') not in ('LOCAL_RESULT_READY', 'PACKAGED')
            or jobs[0].get('result_sha256') != S.digest(raw)):
        raise ValueError('native_h9_original_job_result_binding')
    context = R.native_h9_context(root, original['native_h9_version'])
    Node.validate_native_h9_result(root, jobs[0], original, context, Core)
    if any(original[tag].get('analysis_status') != 'PASS' for tag in ('lookahead', 'recursive')):
        raise ValueError('native_h9_analysis_not_passed')
    return {'lookahead':'PASS','recursive':'PASS','input_binding':original['input_binding'],
            'sidecar_sha256':None,'native_h9_result_sha256':S.digest(raw)}


def _canonical_argv(root, item, tag, config_path, config, strategy, timerange):
    """Exact FT2026.9 run_analyses template, with no parser aliases/overrides."""
    common = ["--config", str(config_path), "--datadir", config["datadir"],
              "--userdir", str(Path(root)/"items"/item/"user_data"),
              "--strategy-path", str(Path(root)/"strategies"), "--strategy", strategy,
              "--timeframe", "1h", "--timerange", timerange]
    args = ["-m", "freqtrade", tag + "-analysis"] + common
    if tag == "lookahead":
        args += ["--lookahead-analysis-exportfilename", str(Path(root)/"items"/item/"lookahead.csv")]
    return args


def _original(root, item, tag, run, frozen, attempt):
    directory = Path(root) / "items" / item
    receipt = S.load(directory / (tag + ".execution.json"), {})
    if type(receipt) is not dict:
        raise ValueError("analysis_execution_evidence_required:" + tag)
    invocation = receipt.get("invocation", {})
    if type(invocation) is not dict:
        raise ValueError("analysis_execution_evidence_required:" + tag)
    argv = invocation.get("argv", [])
    if (type(run) is not dict or type(invocation) is not dict or type(argv) is not list
            or receipt.get("status") != "EXITED" or receipt.get("result") != run
            or S.digest(invocation) != receipt.get("binding")
            or run.get("invocation_binding") != receipt.get("binding")
            or invocation.get("input_binding") != frozen
            or invocation.get("attempt_id") != attempt or run.get("attempt_id") != attempt
            or argv[:3] != ["-m", "freqtrade", tag + "-analysis"]
            or run.get("exit_code") != 0 or run.get("timed_out") or run.get("resource_stop")):
        raise ValueError("analysis_execution_evidence_required:" + tag)
    logs = []
    for stream in ("stdout", "stderr"):
        path = directory / (tag + "." + stream + ".txt")
        if (path.is_symlink() or not path.is_file() or path.stat().st_size > 8 * 1024**2
                or str(path) != run.get(stream + "_path")
                or S.file_hash(path) != run.get(stream + "_sha256")):
            raise ValueError("analysis_log_original_required:" + tag)
        logs.append(path.read_text(encoding="utf-8", errors="strict"))
    return argv, "\n".join(logs)


def require_pass(root, result):
    try:
        return _require_pass(root, result)
    except AnalysisEvidenceRequired:
        raise
    except (ValueError, KeyError, TypeError, OSError, csv.Error, UnicodeError) as exc:
        raise AnalysisEvidenceRequired(str(exc)[:160] or type(exc).__name__) from exc


def _require_pass(root, result):
    if type(result) is not dict:
        raise AnalysisEvidenceRequired("analysis_result_identity_required")
    if any(k in result for k in ('configured_test_profile','configured_result_sha256')):
        return _require_configured(root,result)
    if any(k in result for k in ('native_h9_profile', 'native_h9_version', 'native_h9_result_sha256')):
        return _require_native_h9(root, result)
    result = deepcopy(result)
    item = result.get("item")
    if type(item) is not str or not re.fullmatch(r"[1-9][0-9]{0,11}", item):
        raise ValueError("analysis_item_identity_required")
    attempt = result.get("attempt_id")
    if type(attempt) is not str or not re.fullmatch(r"(?:[0-9a-f]{32}|[0-9a-f]{64})", attempt):
        raise ValueError("analysis_attempt_identity_required")
    frozen = result.get("input_binding")
    sidecar_path = Path(root)/"items"/item/"strategy_analysis.json"
    if sidecar_path.exists():
        sidecar = S.load(sidecar_path)
        if (sidecar_path.is_symlink() or type(sidecar) is not dict
                or sidecar.get("schema_version") != 1
                or sidecar.get("research_result_sha256") != S.file_hash(Path(root)/"items"/item/"result.json")
                or sidecar.get("input_binding") != frozen
                or sidecar.get("candidate_hash") != result.get("candidate_hash")
                or sidecar.get("attempt_id") != result.get("attempt_id")):
            raise ValueError("strategy_analysis_original_binding")
        for tag in ("lookahead", "recursive"):
            result[tag] = sidecar.get(tag, {})
    strategy, timerange = result["strategy_class"], result["timerange"]
    if type(frozen) is not dict:
        raise ValueError("analysis_frozen_input_required")
    for tag in ("lookahead", "recursive"):
        argv, output = _original(root, item, tag, result.get(tag, {}), frozen, result.get("attempt_id"))
        # Only the fixed constructor's positional config token is inspected;
        # the entire argv must then equal its canonical output. Extra config,
        # strategy/data aliases, equals forms and parser abbreviations all fail.
        try:
            config_path = Path(argv[4])
            config = S.load(config_path)
        except (IndexError, TypeError, OSError):
            raise ValueError("analysis_config_data_required:" + tag) from None
        if (not config_path.is_absolute() or config_path.is_symlink()
                or S.file_hash(config_path) != frozen.get("config_sha256")
                or type(config) is not dict or type(config.get("datadir")) is not str
                or config.get("timeframe", "1h") != "1h"):
            raise ValueError("analysis_config_data_binding:" + tag)
        if argv != _canonical_argv(root, item, tag, config_path, config, strategy, timerange):
            raise ValueError("analysis_canonical_argv_required:" + tag)
        if tag == "lookahead":
            path = Path(root)/"items"/item/"lookahead.csv"
            if path.is_symlink() or not path.is_file() or path.stat().st_size > 50000:
                raise ValueError("lookahead_csv_required")
            if argv.count("--lookahead-analysis-exportfilename") != 1 or argv[argv.index("--lookahead-analysis-exportfilename") + 1] != str(path):
                raise ValueError("lookahead_csv_binding")
            # CSV is an artifact of this exact stage, not a cached adjacent file.
            expected = next((r for r in result[tag].get("artifacts", []) if r["path"] == str(path)), None)
            if not expected or S.file_hash(path) != expected["sha256"]:
                raise ValueError("lookahead_csv_original_required")
            with path.open(newline="", encoding="utf-8") as handle:
                rows = list(csv.DictReader(handle))
            if (len(rows) != 1 or rows[0].get("strategy") != strategy
                    or rows[0].get("has_bias") != "False"
                    or int(rows[0].get("total_signals", "0")) <= 0
                    or rows[0].get("biased_entry_signals") != "0"
                    or rows[0].get("biased_exit_signals") != "0"
                    or rows[0].get("biased_indicators") not in ("", None)):
                raise ValueError("lookahead_not_passed")
        elif ("No variance on indicator(s) found due to recursive formula." not in output
                or "No lookahead bias on indicators found." not in output
                or "Recursive Analysis" in output or "=> found lookahead in indicator" in output):
            raise ValueError("recursive_not_passed_or_unknown")
    return {"lookahead": "PASS", "recursive": "PASS", "input_binding": frozen,
            "sidecar_sha256": S.file_hash(sidecar_path) if sidecar_path.exists() else None}
