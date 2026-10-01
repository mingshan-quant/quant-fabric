"""Governed failure-review disposition for development programs.

Closes the continuation-capability gap where a program whose pre-registered
evidence contract cannot be satisfied by an already-terminal execution has no
lawful termination exit and keeps unrelated successors blocked.

Consumable only when ALL of the following hold (checked against real rows):
- all program tasks are terminal; execution budget is fully used (no further
  execution is possible under the registered budget);
- every latest trial without a valid outcome is covered by the disposition;
- each covered trial's retained evidence exists, hash-matches, and its
  structured cashflow is NOT valid (i.e. truly unconsumable as registered);
- the disposition preserves all charges, the original contracts, the invalid
  evidence, the raw outcomes, and prohibits refund / re-run / contract change.

The disposition never alters evidence, charges or contracts; it only supplies
the review verdict consumed by program_runtime. Reviewer identity and basis are
recorded inside the artifact itself.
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
    return root / DISPOSITIONS / (str(program.get('program_id')) + '.json')


def disposition_summary(root, program):
    """Light gate for context construction: identity + verdict + boundaries only.

    Full row-level checks stay in reviewed_termination (used by program_runtime).
    """
    try:
        path = disposition_path(root, program)
        if not path.exists():
            return None
        value = json.loads(path.read_bytes())
        if value.get('schema_version') != SCHEMA:
            return None
        if value.get('program_id') != program.get('program_id'):
            return None
        if value.get('program_sha256') != _digest(program):
            return None
        if value.get('verdict') != VERDICT:
            return None
        boundaries = value.get('boundaries') or {}
        if boundaries.get('charges_unchanged') is not True or boundaries.get('no_refund') is not True:
            return None
        if boundaries.get('economic_rerun') is not False:
            return None
        reference = {'path': str(path.relative_to(root)),
                     'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        return value, reference
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None


def reviewed_termination(root, program, tasks, outcomes):
    """Return (disposition, reference) for a valid reviewed termination, else None."""
    try:
        path = disposition_path(root, program)
        if not path.exists():
            return None
        value = json.loads(path.read_bytes())
        if value.get('schema_version') != SCHEMA:
            return None
        if value.get('program_id') != program.get('program_id'):
            return None
        if value.get('program_sha256') != _digest(program):
            return None
        if value.get('verdict') != VERDICT:
            return None
        boundaries = value.get('boundaries') or {}
        if boundaries.get('charges_unchanged') is not True or boundaries.get('no_refund') is not True:
            return None
        if boundaries.get('economic_rerun') is not False or boundaries.get('contract_cap_unchanged') is not True \
                or boundaries.get('evidence_unmodified') is not True:
            return None
        covered = value.get('covered_trials')
        if not isinstance(covered, list) or not covered:
            return None
        program_rows = [t for t in tasks
                        if (t.get('params') or {}).get('research_program_id') == program['program_id']]
        latest_by_id = {}
        for t in program_rows:
            latest_by_id[t.get('task_id')] = t
        if not latest_by_id:
            return None
        if any(str(t.get('status', '')).lower() not in TERMINAL for t in latest_by_id.values()):
            return None
        if len(latest_by_id) < int(program['budget']['max_executions']):
            return None
        latest = {}
        for t in latest_by_id.values():
            latest[(t.get('params') or {}).get('research_program_trial_id')] = t
        uncovered = sorted(tid for tid in latest if tid not in outcomes)
        cov = {}
        for c in covered:
            tid = c.get('trial_id')
            if not isinstance(tid, str) or tid in cov:
                return None
            cov[tid] = c
        if sorted(cov) != uncovered:
            return None
        for tid, c in cov.items():
            t = latest[tid]
            if c.get('task_id') != t.get('task_id'):
                return None
            if not c.get('reason_code'):
                return None
            evidence = c.get('evidence') or {}
            ev_path = evidence.get('path')
            if not isinstance(ev_path, str) or not ev_path:
                return None
            e = root / ev_path
            if not e.exists() or hashlib.sha256(e.read_bytes()).hexdigest() != evidence.get('sha256'):
                return None
            payload = json.loads(e.read_bytes())
            body = payload.get('evidence', payload)
            structured = body.get('structured_backtest_result') or {}
            cash = structured.get('trade_cashflow_evidence') or {}
            if cash.get('valid') is True or cash.get('status') == 'VALID':
                return None
        reference = {'path': str(path.relative_to(root)),
                     'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
        return value, reference
    except (ValueError, TypeError, KeyError, json.JSONDecodeError):
        return None
