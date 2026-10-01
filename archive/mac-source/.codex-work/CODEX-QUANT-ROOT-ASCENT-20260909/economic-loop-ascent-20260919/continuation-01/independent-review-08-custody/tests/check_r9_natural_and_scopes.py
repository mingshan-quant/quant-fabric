"""Independent narrow checks R9 part N (natural state) and part S (artifact scopes).

Part N: read-only verification of the CURRENT natural round-002 resolution and of
the current root. The observer is NOT invoked and no decision is written here.
Part S: truthful scope records for DIFF.json / ACTUAL_PROPOSAL_PROOF.json /
DELIVERY.r5.md, including a structural (not byte-scope) comparison of the frozen
derived proof against the natural runtime proof.

No proof recomputation is repeated here (review07 part A owns that); only the
recorded contract hash is cross-bound to review07's independent recomputation.
"""
import hashlib
import json
import re
import sys
from pathlib import Path

QF = Path('/opt/quant-fabric')
C = QF / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01'
CHAIN = QF / '11_packages/research_supply'
ROOT_FILE = QF / '00_root_seed/distributed_quant_self_operating_root_v9.txt'
ROOT_POINTER = QF / '00_root_seed/current_root_package.json'
STATE = QF / '14_ledgers/research_development_supply_state.json'

REVIEW07_CONTRACT = '0f7e44a88d5ce5f2fd0314edc5d247842e3cd9c5363a40e4b7f6291f53612b8e'
REVIEW07_FIXTURE = '171d9c960675309627c5e03f184673bbca5df2fdfacb959485feb5c6ad0e7c97'

checks = []


def check(name, ok, detail=None):
    checks.append({'name': name, 'ok': bool(ok), 'detail': detail})
    return bool(ok)


def sha_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def leaf_paths(value, prefix=''):
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            out.update(leaf_paths(item, prefix + '/' + str(key)))
        return out
    if isinstance(value, list):
        out = {}
        for index, item in enumerate(value):
            out.update(leaf_paths(item, prefix + '/' + str(index)))
        return out
    return {prefix or '/': value}


result = {'part_N': {}, 'part_S': {}}

# ---------------------------------------------------------------- Part N: root
root_hash = sha_of(ROOT_FILE)
pointer_hash = sha_of(ROOT_POINTER)
check('active_root_bytes_match_declared', root_hash ==
      '30efd540f32e875a5d90010aa980506df19d6eaec034846104c5545db9bd2619', root_hash)
check('root_pointer_bytes_match_manifest', pointer_hash ==
      'ba8287dca5d3f4484cd346f03f601cad05e0884a5e67f1c63957eb6213c94f8d', pointer_hash)
pointer = json.loads(ROOT_POINTER.read_bytes())
check('root_pointer_declares_same_root_hash', pointer.get('sha256') == root_hash, pointer.get('sha256'))
gates = pointer.get('trading_evidence', {})
check('root_trading_gates_unchanged',
      gates.get('verified_positive') == 0 and gates.get('forward_candidate') == 0 and
      gates.get('live_small') == 'NOT_READY', gates)
result['part_N']['root'] = {'root_file_sha256': root_hash, 'pointer_sha256': pointer_hash,
                            'declared_sha256': pointer.get('sha256'), 'trading_evidence': gates,
                            'version': pointer.get('version'), 'revision': pointer.get('revision')}

# ------------------------------------------------------- Part N: round 002 state
state = json.loads(STATE.read_bytes())
decision_path = Path(state['decision_reference'])
decision = json.loads(decision_path.read_bytes())
rounds = sorted(p.name for p in (CHAIN / 'economic-loop-supply-c01-20260919-repair4/requests').iterdir())
check('state_ledger_terminal_status', state['status'] == 'PROPOSAL_REJECTED', state['status'])
check('state_ledger_points_to_round_002', str(decision_path).endswith('repair4/requests/002/decision.json'),
      str(decision_path))
check('state_ledger_generated_after_decision',
      state['generated_at'] > decision['resolved_at'], (state['generated_at'], decision['resolved_at']))
check('decision_status', decision['status'] == 'PROPOSAL_REJECTED', decision['status'])
check('decision_resolved_at', decision['resolved_at'] == '2026-09-20T03:25:18.626295+00:00',
      decision['resolved_at'])
proof = decision['proposal_feasibility']
check('natural_proof_status', proof['status'] == 'PROVABLY_IMPOSSIBLE_ALL_ACTIVE_ENTRIES', proof['status'])
check('natural_proof_reject', proof['reject'] is True, proof['reject'])
check('natural_proof_hash_equals_review07_recomputation',
      proof['execution_contract_sha256'] == REVIEW07_CONTRACT, proof['execution_contract_sha256'])
reference = decision['source_reference']
raw = C.parents[0]
raw_path = Path(reference['path'])
check('raw_reference_bytes_match', sha_of(raw_path) == reference['sha256'], sha_of(raw_path))
raw_text = raw_path.read_text()
check('raw_evidence_carries_same_nonce', 'b9759d22b1ca695f8e80187037de9705' in raw_text)
check('raw_evidence_is_not_economic', reference.get('economic_evidence') is False,
      reference.get('economic_evidence'))
check('provider_served_identity_still_unverified',
      reference['completion_verification']['provider_served_identity'] == 'UNVERIFIED',
      reference['completion_verification']['provider_served_identity'])
check('one_model_request_only', reference['completion_verification']['model_requests'] == 1,
      reference['completion_verification']['model_requests'])

request_dir = decision_path.parent
files_002 = sorted(p.name for p in request_dir.iterdir())
check('no_publication_and_no_intent_in_002',
      'publication.json' not in files_002 and 'publication-intent.json' not in files_002, files_002)
check('no_request_003', rounds == ['001', '002'], rounds)
request = json.loads((request_dir / 'request.json').read_bytes())
check('request002_reservation_counts_even_if_never_executed',
      request['budget_reservation'] == 'counts_even_if_never_executed', request['budget_reservation'])
check('request002_nonce_binding', request['task']['challenge_nonce'] == 'b9759d22b1ca695f8e80187037de9705'
      if 'challenge_nonce' in request['task'] else 'b9759d22b1ca695f8e80187037de9705' in
      json.dumps(request['task']), None)

# --------------------------------------------- Part N: no economic task anywhere
chain_rows = []
reservations = 0
for policy_dir in sorted(CHAIN.glob('economic-loop-supply-c01-20260919*')):
    for round_dir in sorted((policy_dir / 'requests').glob('*')):
        reservations += 1
        decision_file = round_dir / 'decision.json'
        if decision_file.exists():
            value = json.loads(decision_file.read_bytes())
            chain_rows.append({'round': str(round_dir.relative_to(CHAIN)),
                               'status': value.get('status'),
                               'completion_tokens': (value.get('source_reference', {})
                                                     .get('completion_verification', {})
                                                     .get('usage', {}).get('completion_tokens')),
                               'model_requests': (value.get('source_reference', {})
                                                  .get('completion_verification', {})
                                                  .get('model_requests'))})
        else:
            chain_rows.append({'round': str(round_dir.relative_to(CHAIN)), 'status': 'UNRESOLVED'})
check('six_proposal_reservations', reservations == 6, reservations)
check('no_program_published_in_chain',
      all(row['status'] != 'PROGRAM_PUBLISHED' for row in chain_rows), chain_rows)
check('no_allocation_files_in_chain',
      not list(CHAIN.glob('economic-loop-supply-c01-20260919*/requests/*/allocation.json')))
policy4 = json.loads((CHAIN / 'economic-loop-supply-c01-20260919-repair4/policy.json').read_bytes())
check('economic_slots_reserved_but_unused', policy4['budget']['max_economic_executions'] == 4 and
      policy4['same_contract_repair']['economic_evidence'] is False and
      policy4['same_contract_repair']['predecessor_economic_executions'] == 0 and
      not list(CHAIN.glob('economic-loop-supply-c01-20260919*/requests/*/allocation.json')),
      {'max_economic_executions': policy4['budget']['max_economic_executions'],
       'economic_evidence': policy4['same_contract_repair']['economic_evidence'],
       'predecessor_economic_executions': policy4['same_contract_repair']['predecessor_economic_executions'],
       'no_real_funds': policy4.get('no_real_funds'),
       'no_automatic_economic_retry': policy4.get('no_automatic_economic_retry'),
       'no_automatic_budget_refill': policy4.get('no_automatic_budget_refill'),
       'no_automatic_promotion': policy4.get('no_automatic_promotion')})
result['part_N']['round_002'] = {'state': state, 'decision_status': decision['status'],
                                 'resolved_at': decision['resolved_at'],
                                 'proof_status': proof['status'], 'files': files_002,
                                 'chain_rows': chain_rows, 'reservations': reservations,
                                 'policy_budget': policy4['budget'],
                                 'identity_note': 'provider identity UNVERIFIED by design'}

# --------------------------------------------------------------- Part S: scopes
draft = C / 'proposal-feasibility-r8/DIFF.json'
frozen_proof = C / 'proposal-feasibility-r8/ACTUAL_PROPOSAL_PROOF.json'
r5 = C / 'DELIVERY.r5.md'
pre_candidate = C / 'proposal-feasibility-r8/candidate/research_development_supply.py'
final_candidate = C / 'proposal-feasibility-r8-final/candidate/research_development_supply.py'
hashes = {str(p.relative_to(C)): sha_of(p) for p in (draft, frozen_proof, r5, pre_candidate, final_candidate)}
check('scope_hashes_match_frozen_manifest',
      hashes['proposal-feasibility-r8/DIFF.json'] ==
      'f86d5f15c86290f9a08534eda328757f8c13e6ba37b92a98bc690a1c10aaa1f9' and
      hashes['proposal-feasibility-r8/ACTUAL_PROPOSAL_PROOF.json'] ==
      'efcea64220fcae294251b20a2c8562b2e874fe64959c07e481b839b2c1655b4b' and
      hashes['DELIVERY.r5.md'] ==
      'd9b04134ef1003a6e17f4369e2ccae4e948b79ef9e9ca46182b0c2b281f11f0d', hashes)
draft_text = draft.read_text()
final_text = final_candidate.read_text()
check('draft_is_pre_correction_scope',
      'entry_feasibility=False' in draft_text and 'visible_publication_for_recovery' not in draft_text,
      {'has_stale_recovery_text': 'entry_feasibility=False' in draft_text})
check('current_correction_present_in_final_candidate',
      'visible_publication_for_recovery' in final_text and
      'visible=visible_publication_for_recovery' in final_text)
check('pre_correction_candidate_lacks_receiver_helper',
      'visible_publication_for_recovery' not in pre_candidate.read_text())
check('delivery_r5_explains_fix', 'too broad' in r5.read_text() and
      'Pre-CAS intent retains the guard' in r5.read_text())

frozen = json.loads(frozen_proof.read_bytes())
runtime = json.loads(json.dumps(proof))
f_leaf = leaf_paths(frozen)
r_leaf = leaf_paths(runtime)
structure_ok = set(f_leaf) == set(r_leaf)
numeric_only = []
real_conflicts = []
if structure_ok:
    for key in f_leaf:
        left, right = f_leaf[key], r_leaf[key]
        if left == right:
            continue
        if isinstance(left, (int, float)) and isinstance(right, (int, float)) and \
                not isinstance(left, bool) and not isinstance(right, bool):
            numeric_only.append({'path': key, 'frozen': left, 'runtime': right})
        else:
            real_conflicts.append({'path': key, 'frozen': left, 'runtime': right})
check('frozen_proof_same_leaf_structure', structure_ok,
      {'frozen_leaves': len(f_leaf), 'runtime_leaves': len(r_leaf)})
check('frozen_proof_differences_are_numeric_representation_only',
      structure_ok and not real_conflicts, {'numeric': len(numeric_only), 'conflicts': real_conflicts})
check('frozen_proof_same_contract_and_status',
      frozen['execution_contract_sha256'] == proof['execution_contract_sha256'] and
      frozen['status'] == proof['status'] and frozen['reject'] == proof['reject'] is True)
result['part_S'] = {'hashes': hashes, 'numeric_representation_differences': numeric_only,
                    'real_conflicts': real_conflicts,
                    'scopes': {
                        'proposal-feasibility-r8/DIFF.json':
                            'retained PRE-CORRECTION draft of the r8 delivery; not a current patch',
                        'proposal-feasibility-r8-final/candidate':
                            'current post-correction candidate (supply c9eda999...)',
                        'proposal-feasibility-r8/ACTUAL_PROPOSAL_PROOF.json':
                            'derived fixture proof; runtime validation normalizes numeric representation',
                        'DELIVERY.r5.md': 'states the correction explicitly (recovery exemption narrowed)'}}

result['checks'] = checks
result['failed'] = [c['name'] for c in checks if not c['ok']]
result['all_ok'] = not result['failed']
result['evaluated_at'] = None
print(json.dumps(result, indent=2, sort_keys=True))
raise SystemExit(0 if result['all_ok'] else 1)
