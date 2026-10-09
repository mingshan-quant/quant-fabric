"""Read-only fixed162 convergence gate, before any009 call intent exists."""
from datetime import datetime, timezone
import json
import types
import maintenance009_common as c

GATE_SHA = 'e1065fcd55e2e4f7d4498cbc775c0adeb145c6ba3fcb7cb6589db52287324a87'

class PoolWait(ValueError):
    def __init__(self, reason, observation):
        super().__init__(reason)
        self.observation = observation

def load_gate():
    path = c.ROOT/'10_scripts/worker_dispatch_gate.py'
    raw = c.pinned(path, GATE_SHA)
    module = types.ModuleType('fixed009_original_poolgate')
    module.__file__ = str(path)
    exec(compile(raw, str(path), 'exec'), module.__dict__)
    return module

def snapshot(expected_generation=None):
    observation = {'observed_utc': c.utc(), 'sources': {}, 'gate_source_sha256': GATE_SHA}
    try:
        gate = load_gate()
        paths = {'latest_node_state': c.ROOT/'14_ledgers/latest_node_state.json',
                 'durable': c.ROOT/'14_ledgers/durable_worker_autonomy_state.json',
                 'intervention': c.ROOT/'14_ledgers/worker_upgrade_intervention_state.json',
                 'manifest': c.ROOT/'11_packages/local-worker-client_windows_v1_manifest.json',
                 'topology': c.ROOT/'09_configs/quant_fabric_topology_v1.json'}
        snapshots = {}
        for key, path in paths.items():
            raw = c.read(path)
            value = json.loads(raw)
            snapshots[key] = value
            observation['sources'][key] = {'path': str(path), 'sha256': c.sha(raw), 'bytes': len(raw),
                'generated_at': value.get('generated_at'), 'updated_at': value.get('updated_at'),
                'timestamp': value.get('timestamp')}
        c.need(observation['sources']['manifest']['sha256'] == c.MANIFEST_SHA, 'pool_manifest_drift')
        node = snapshots['latest_node_state']['workers']['local-01']
        identity = c.fresh(node, expected_generation)
        observation['worker'] = identity
        durable = snapshots['durable']['workers']['local-01']
        for value in (node, durable):
            c.need(value.get('worker_version') == '1.1.23.162' and
                   value.get('package_hash') == c.PACKAGE_SHA and
                   value.get('runtime_source_hash') == c.SOURCE_SHA and
                   value.get('canonical_authoritative') is True, 'same_generation_pool_identity_required')
            c.need(value.get('runtime_instance_id') == identity['generation'] and
                   value.get('worker_generation', identity['generation']) == identity['generation'],
                   'pool_generation_not_converged')
            c.need(not value.get('current_task') and not value.get('current_claim_id'), 'pool_worker_busy')
        c.need(durable.get('blockers') == [], 'pool_durable_blockers')
        stamp = snapshots['durable'].get('generated_at')
        dt = datetime.fromisoformat(str(stamp).replace('Z', '+00:00'))
        c.need(dt.tzinfo is not None and 0 <= (datetime.now(timezone.utc)-dt).total_seconds() < 300,
               'pool_durable_not_fresh')
        decision = gate.evaluate_worker_dispatch('local-01', required_version='1.1.23.162',
            require_idle=True, root=c.ROOT, snapshots=snapshots,
            task_risk_class='OBSERVABILITY_READ_ONLY', task_type='worker_system_observability')
        observation['gate'] = decision
        c.need(decision.get('dispatch_eligible') is True and decision.get('blockers') == [], 'current_pool_gate_refuses')
        # No mixed-generation observation is carried into the one-shot call.
        for key, path in paths.items():
            c.need(c.sha(c.read(path)) == observation['sources'][key]['sha256'], 'pool_changed_during_sampling')
        return observation
    except (ValueError, KeyError, TypeError, OSError) as exc:
        raise PoolWait(str(exc), observation) from exc
