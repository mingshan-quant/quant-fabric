"""Build an isolated, versioned proposal without changing v3 reservations.

This plan is not registered and cannot be used by the existing worker until a
version-aware writer and loader verify its binding in the same attempt.
"""
import hashlib
import json
from pathlib import Path
from producer import fine_analysis_plan_v1 as Legacy, expression_preheat_research_v1 as Preheat


def prepare(root, experiment_id, input_version, *, runner, minimum_trades=1):
    plan, _ = _prepare(root, experiment_id, input_version, runner=runner,
                       minimum_trades=minimum_trades, forward=False)
    return plan


def prepare_forward(root, experiment_id, input_version, *, runner, minimum_trades=1):
    """Rebuild the finite plan and propose an independently identified forward plan."""
    from producer.expression_renderer_research_v1 import render_forward_from_finite

    root = Path(root).resolve()
    finite, originals = _prepare(root, experiment_id, input_version, runner=runner,
                                  minimum_trades=minimum_trades, forward=True)
    original = finite['identity']
    source = finite['strategy_source'].encode('utf-8')
    rendered = render_forward_from_finite(source, original['strategy_sha256'])
    target = _forward_terminal_target(root, originals, source, original['strategy_sha256'])
    if rendered['finite_last_execution_ms'] != target['executable_open_ms']:
        raise ValueError('forward_packet_terminal_changed')
    evidence = {
        'finite_plan_id': finite['plan_id'],
        'finite_request_id': original['request_id'],
        'finite_source_sha256': rendered['finite_source_sha256'],
        'finite_last_execution_ms': rendered['finite_last_execution_ms'],
        'packet_sha256': original['packet_sha256'],
        'strategy_sha256': rendered['source_sha256'],
        'strategy_class': rendered['strategy_class'],
        'terminal_target_sha256': target['identity_sha256'],
    }
    request = {'schema': 'qf.fine-analysis-forward-request-research.v1', **evidence}
    identity = {
        **original, **evidence,
        'schema': 'qf.fine-analysis-plan.v5-forward-research',
        'request_id': Legacy.Bridge.F.digest(request),
        'forward_renderer_sha256': originals['renderer_sha256'],
        'forward_terminal_reader_sha256': originals['terminal_reader_sha256'],
        'fee_multiplier': finite['legacy_identity']['fee_multiplier'],
        'economic_timerange': finite['legacy_identity']['economic_timerange'],
    }
    return {
        'plan_id': Legacy.Bridge.F.digest(identity),
        'identity': identity,
        'request': request,
        'strategy_source': rendered['source'],
        'finite_strategy_source': finite['strategy_source'],
        'terminal_target': target,
        'state': 'ISOLATED_UNREGISTERED',
        'qualification': 'NOT_GRANTED',
        'writer': 'NOT_CONNECTED',
    }


def _prepare(root, experiment_id, input_version, *, runner, minimum_trades, forward):
    root = Path(root).resolve()
    # Use the existing non-analysis loader in this process before running the
    # legacy plan or AST helpers. Its result is reconstructed, not supplied.
    from producer import runtime_context_v1 as R
    preflight = {'forward_research_preflight': True} if forward else {'v4_research_preflight': True}
    loaded = R.loaded_execution(root, runner, **preflight)
    required = ('producer/fine_analysis_plan_v4_research.py', 'producer/fine_analysis_plan_v1.py',
                'producer/fine_analysis_bridge.py', 'producer/freqai_research.py',
                'producer/expression_preheat_research_v1.py', 'producer/expression_startup_identity_research_v1.py',
                'producer/expression_closed_comparison_research_v1.py', 'tools/alpha_factory.py', 'tools/vec_panel_screen.py')
    files = loaded['loaded_files']
    if any(name not in files for name in required): raise ValueError('v4_loaded_closure_missing')
    renderer_path = 'producer/expression_renderer_research_v1.py'
    terminal_path = 'producer/expression_dynamic_research_v1.py'
    if forward and (renderer_path not in files or terminal_path not in files):
        raise ValueError('forward_loaded_sources_missing')
    helpers = {name:files[name]['sha256'] for name in required}
    manifest_sha256 = loaded['manifest_sha256']
    context = R.local_context(root, input_version)
    _check_activity_dependency(root, context)
    legacy = Legacy.prepare(root, experiment_id, input_version, minimum_trades=minimum_trades)
    identity = legacy['identity']
    if identity.get('schema') != 'qf.fine-analysis-plan.v3':
        raise ValueError('v4_generic_legacy_required')
    packet_hash = identity['packet_sha256']
    packet_path = root/'freeze'/'coarse-books'/packet_hash/'PACKET.json'
    if packet_path.is_symlink() or not packet_path.is_file(): raise ValueError('v4_packet_missing')
    raw = packet_path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != packet_hash: raise ValueError('v4_packet_changed')
    packet = json.loads(raw)
    source = legacy['strategy_source'].encode()
    if hashlib.sha256(source).hexdigest() != identity['strategy_sha256']:
        raise ValueError('v4_strategy_changed')
    proof = Preheat.required({'expression': packet['expression']})
    expected_startup = max(24, proof['lookback_hours'])
    startup = Preheat.recursive_startups_research({'expression': packet['expression']}, strategy_startup=expected_startup)
    new_identity = {'schema':'qf.fine-analysis-plan.v4-research', 'legacy_plan_id':legacy['plan_id'],
        'request_id':identity['request_id'], 'terminal_record_id':identity['terminal_record_id'],
        'packet_sha256':packet_hash, 'strategy_sha256':identity['strategy_sha256'],
        'input_version':input_version, 'profile':identity['profile'], 'timerange':identity['timerange'],
        'source_manifest_sha256':manifest_sha256, 'helpers':helpers, 'startup_proposal':startup,
        'actual_loaded_startup':'REQUIRED_AT_RUNTIME'}
    plan = {'plan_id':Legacy.Bridge.F.digest(new_identity), 'identity':new_identity,
        'legacy_identity':identity, 'strategy_source':legacy['strategy_source'],
        'state':'ISOLATED_UNREGISTERED', 'qualification':'NOT_GRANTED', 'writer':'NOT_CONNECTED'}
    originals = None
    if forward:
        originals = {'context': context, 'packet_path': packet_path, 'packet_bytes': raw, 'packet': packet,
                     'renderer_sha256': files[renderer_path]['sha256'],
                     'terminal_reader_sha256': files[terminal_path]['sha256']}
    return plan, originals


def _forward_terminal_target(root, originals, source, source_sha256):
    from producer import expression_dynamic_research_v1 as Dynamic, runtime_context_v1 as R

    context, packet = originals['context'], originals['packet']
    descriptor = context['research_configuration']['research_expression_generic']
    if descriptor.get('schema') != 'qf.expression-research-source.v3':
        raise ValueError('forward_terminal_activity_required')
    funding = None
    if 'funding_rate_last' in packet['expression']:
        from producer import research_funding_clock as Funding

        pairs = list(context['research_configuration']['pairs'])
        binding = Funding.make_binding(context['config']['datadir'], context['manifest'], pairs)
        if any(entry.get('time_resolution_contract') != 'EXACT_MS_V1' for entry in binding['pairs'].values()):
            raise ValueError('forward_terminal_funding_required')
        funding = Funding.load_events(binding)
    packet_dir = originals['packet_path'].parent.relative_to(root)
    futures = {
        name: R.C._safe(root, str(packet_dir / 'futures' / name)).read_bytes()
        for name in packet['path_members'] if name.endswith('-1h-futures.json')
    }
    return Dynamic.archived_terminal_target(
        packet_bytes=originals['packet_bytes'],
        receipt_bytes=R.C._safe(root, str(packet_dir / 'RECEIPT.json')).read_bytes(),
        futures_bytes=futures,
        pit_gzip=R.C._safe(root, descriptor['activity_path']).read_bytes(),
        finite_source_bytes=source, packet_sha256=descriptor['packet_sha256'],
        pit_sha256=descriptor['activity_sha256'], finite_source_sha256=source_sha256,
        funding_events=funding)


def _check_activity_dependency(root, context):
    """Verify the external v3 activity file before an analysis reservation."""
    from producer import runtime_context_v1 as R
    descriptor = context.get('research_configuration', {}).get('research_expression_generic')
    if not isinstance(descriptor, dict) or descriptor.get('schema') != 'qf.expression-research-source.v3':
        return
    try:
        relative, expected = descriptor['activity_path'], descriptor['activity_sha256']
        if type(relative) is not str or type(expected) is not str or len(expected) != 64:
            raise ValueError('v4_activity_input_changed')
        path = R.C._safe(root, relative)
        if not path.is_file() or path.is_symlink() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError('v4_activity_input_changed')
    except (KeyError, OSError, TypeError, ValueError) as exc:
        raise ValueError('v4_activity_input_changed') from exc
