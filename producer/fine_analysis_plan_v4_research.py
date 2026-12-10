"""Build an isolated, versioned proposal without changing v3 reservations.

This plan is not registered and cannot be used by the existing worker until a
version-aware writer and loader verify its binding in the same attempt.
"""
import hashlib
import json
from pathlib import Path
from producer import fine_analysis_plan_v1 as Legacy, expression_preheat_research_v1 as Preheat


def prepare(root, experiment_id, input_version, *, runner, minimum_trades=1):
    root = Path(root).resolve()
    # Use the existing non-analysis loader in this process before running the
    # legacy plan or AST helpers. Its result is reconstructed, not supplied.
    from producer import runtime_context_v1 as R
    loaded = R.loaded_execution(root, runner, v4_research_preflight=True)
    required = ('producer/fine_analysis_plan_v4_research.py', 'producer/fine_analysis_plan_v1.py',
                'producer/fine_analysis_bridge.py', 'producer/freqai_research.py',
                'producer/expression_preheat_research_v1.py', 'producer/expression_startup_identity_research_v1.py',
                'producer/expression_closed_comparison_research_v1.py', 'tools/alpha_factory.py', 'tools/vec_panel_screen.py')
    files = loaded['loaded_files']
    if any(name not in files for name in required): raise ValueError('v4_loaded_closure_missing')
    helpers = {name:files[name]['sha256'] for name in required}
    manifest_sha256 = loaded['manifest_sha256']
    _check_activity_dependency(root, R.local_context(root, input_version))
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
    return {'plan_id':Legacy.Bridge.F.digest(new_identity), 'identity':new_identity,
        'legacy_identity':identity, 'strategy_source':legacy['strategy_source'],
        'state':'ISOLATED_UNREGISTERED', 'qualification':'NOT_GRANTED', 'writer':'NOT_CONNECTED'}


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
