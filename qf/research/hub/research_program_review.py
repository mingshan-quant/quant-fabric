"""Operational failure settlement, not economic acceptance or a budget refund.

A disposition cannot choose its own failure source. Raw diagnostic amounts are
retained assertions, never consumed economic totals or eligibility evidence.
"""
import hashlib
import json
from pathlib import Path

DISPOSITIONS = Path('14_ledgers/research_program_review_dispositions')
SCHEMA = 'research_program_review_disposition_v1'
VERDICT = 'SETTLE_EVIDENCE_CONTRACT_UNSATISFIABLE'
TERMINAL = {'success', 'completed', 'partial', 'failed', 'rejected', 'cancelled',
            'expired', 'superseded', 'archived'}


def _digest(value):
    from research_program_controller import digest
    return digest(value)


def disposition_path(root, program):
    name = str(program.get('program_id'))
    if Path(name).name != name or name in {'.', '..'}:
        raise ValueError('review_program_path')
    return root / DISPOSITIONS / (name + '.json')


def reference_bytes(root, ref):
    if not isinstance(ref, dict) or set(ref) != {'path', 'sha256'}:
        raise ValueError('review_reference')
    rel = Path(ref['path']); path = root / rel
    if rel.is_absolute() or '..' in rel.parts or path.resolve() != path:
        raise ValueError('review_reference_scope')
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != ref['sha256']:
        raise ValueError('review_reference_hash')
    return raw


def disposition_summary(root, program):
    """Parse retained metadata; this is not the full eligibility gate."""
    try:
        root = Path(root).resolve(); path = disposition_path(root, program)
        raw = path.read_bytes()
        ref = {'path': str(path.relative_to(root)), 'sha256': hashlib.sha256(raw).hexdigest()}
        value = json.loads(reference_bytes(root, ref))
        if not isinstance(value, dict):
            return None
        if (value.get('schema_version') != SCHEMA or value.get('program_id') != program['program_id']
                or value.get('program_sha256') != _digest(program) or value.get('verdict') != VERDICT):
            return None
        if not all(isinstance(value.get(k), str) and value[k].strip() for k in ('reviewer', 'review_role')):
            return None
        if not value['review_role'].startswith('OPERATIONAL_GOVERNANCE_NOT_ACCEPTOR'):
            return None
        basis = value.get('basis')
        if not isinstance(basis, list) or not basis or not all(isinstance(x, str) and x.strip() for x in basis):
            return None
        if json.loads(reference_bytes(root, value['program_ref'])) != program:
            return None
        b = value.get('boundaries')
        if not isinstance(b, dict) or b.get('economic_rerun') is not False:
            return None
        if any(b.get(k) is not True for k in ('charges_unchanged', 'no_refund', 'contract_cap_unchanged', 'evidence_unmodified')):
            return None
        covered = value.get('covered_trials')
        if not isinstance(covered, list) or not covered:
            return None
        ids = set()
        for c in covered:
            if not isinstance(c, dict) or not isinstance(c.get('trial_id'), str) or c['trial_id'] in ids:
                return None
            ids.add(c['trial_id'])
            if (c.get('consumed') is not False or c.get('raw_separate_from_formal') is not True
                    or c.get('classification') != 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS'
                    or not isinstance(c.get('raw_outcome'), dict) or not c['raw_outcome']):
                return None
            ev = json.loads(reference_bytes(root, c['evidence']))
            if not isinstance(ev, dict) or not isinstance(ev.get('evidence', ev), dict):
                return None
        return value, ref
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None


def reviewed_context(root, program, selection):
    """Bind context to the exact full-runtime decision and its coverage."""
    reviewed = disposition_summary(root, program)
    if reviewed is None or selection.get('status') != 'BUDGET_COMPLETE':
        return None
    value, ref = reviewed
    if (selection.get('review_disposition') != ref or
            selection.get('review_settled_trials') != sorted(c['trial_id'] for c in value['covered_trials'])):
        return None
    return reviewed


def reviewed_termination(root, program, tasks, outcomes, *, received_evidence=None):
    """Only exact authenticated failure facts permit settlement."""
    try:
        root = Path(root).resolve(); reviewed = disposition_summary(root, program)
        if reviewed is None:
            return None
        value, ref = reviewed
        if received_evidence is None:
            from research_program_controller import canonical_program_rows
            canonical_tasks, received_evidence = canonical_program_rows(program, root)
            if canonical_tasks != tasks:
                return None
        registered = {t['trial_id'] for t in program['trials']}
        program_rows = [t for t in tasks if (t.get('params') or {}).get('research_program_id') == program['program_id']]
        latest_by_id, latest = {}, {}
        # Canonical event order, not first insertion order of task IDs.
        for t in program_rows:
            p = t.get('params') or {}
            if p.get('research_program_sha256') != _digest(program) or p.get('research_program_trial_id') not in registered:
                return None
            latest_by_id[t['task_id']] = t
            latest[p['research_program_trial_id']] = t
        if (not latest_by_id or any(str(t.get('status', '')).lower() not in TERMINAL for t in latest_by_id.values())
                or len(latest_by_id) < int(program['budget']['max_executions'])):
            return None
        cov = {c['trial_id']: c for c in value['covered_trials']}
        if sorted(cov) != sorted(t for t in latest if t not in outcomes):
            return None
        for tid, c in cov.items():
            t = latest[tid]; p = t['params']
            history = [x for x in program_rows if x['task_id'] == t['task_id']]
            claims = [x for x in history if x.get('claim_id')]
            if not claims or c.get('task_id') != t['task_id'] or c.get('task_status') != t['status']:
                return None
            claim = claims[-1]; seqs = [int(x['_v8_commit_seq']) for x in history]
            if c.get('claim_id') != claim['claim_id'] or c.get('task_commit_seq_range') != [min(seqs), max(seqs)]:
                return None
            evref = c['evidence']; expected = '03_evidence/inbox/' + Path(evref['path']).name
            if evref['path'] != expected:
                return None
            rows = [r for r in received_evidence if r.get('task_id') == t['task_id']
                    and r.get('evidence_type') == 'freqtrade_min_backtest'
                    and r.get('stored_as') == Path(evref['path']).name
                    and r.get('content_sha256') == evref['sha256']]
            if len(rows) != 1:
                return None
            row = rows[0]; a = row.get('producer_attestation') or {}; lineage = a.get('lineage') or {}
            runtime = a.get('runtime_identity') or {}; er = p['require_cashflow_worker_identity']
            claim_start = min(int(x['_v8_commit_seq']) for x in claims if x['claim_id'] == claim['claim_id'])
            if (a.get('attestation_status') != 'VERIFIED' or a.get('runtime_identity_match') is not True
                    or a.get('authenticated_scope') != 'node_bound' or a.get('conflicts')
                    or lineage.get('task_id') != t['task_id'] or lineage.get('claim_id') != claim['claim_id']
                    or int(row['kernel_commit_seq']) <= claim_start
                    or runtime.get('worker_version', '').lstrip('Vv') != er['version']
                    or any(runtime.get(k) != er[k] for k in ('package_hash', 'source_hash', 'manifest_identity_hash'))):
                return None
            payload = json.loads(reference_bytes(root, evref)); ev = payload.get('evidence', payload)
            if ev.get('task_id') != t['task_id'] or ev.get('node_id') != 'local-01':
                return None
            cash = (ev.get('structured_backtest_result') or {}).get('trade_cashflow_evidence') or {}
            contract = p['cashflow_evidence_contract']; observed = (cash.get('count') or {}).get('observed'); cap = contract['max_trades']
            # Other failure families retain custody/repair WAIT until a verifier exists.
            if (c.get('reason_code') != 'trade_limit_exceeded'
                    or cash.get('status') != 'INVALID' or cash.get('valid') is not False
                    or cash.get('contract_sha256') != _digest(contract) or cash.get('contract') != contract
                    or cash.get('errors') != [{'code': 'trade_limit_exceeded', 'field': 'trades'}]
                    or type(observed) is not int or type(cap) is not int or observed <= cap
                    or c.get('contract') != {'max_trades': cap, 'observed_trades': observed}
                    or c['raw_outcome'].get('trades') != observed):
                return None
        return value, ref
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return None
