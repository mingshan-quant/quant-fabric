"""Independent narrow check R9 (Hermes Acceptor, independent-review-08).

Scope: ONE remaining positive path that review07 explicitly could not run --
a VALID visible publication with post-CAS receipt loss -- and the question
whether recovery creates a NEW admission. Also its paired boundary: an
intent-only (pre-CAS) recovery must not receive the exemption.

Independence notes:
- Sources are read from the frozen candidate/inputs in place, never copied or
  edited; every source is hash-checked against the frozen pins before use.
- This is my own fixture and my own assertions. Builder/review07 test bodies
  are not executed here. No 220-case renderer fuzz, no 30 boundary matrix, no
  actual-proof recomputation and no preimage restore are repeated; only a
  boolean guard outcome is observed for the paired negative control.
- Synthetic root only; no production root, no model call, no task write.
"""
import hashlib
import importlib.util
import json
import sys
import tempfile
import types
from pathlib import Path

C = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/'
         'economic-loop-ascent-20260919/continuation-01')
REV = C / 'proposal-feasibility-r8-review/revision-01'
FINAL = C / 'proposal-feasibility-r8-final'

SOURCES = {
    'research_development_supply_contract': (FINAL / 'candidate/research_development_supply_contract.py',
                                             '080f5a6f89ddd6d55b34fb4b64f374c7021ab6a367540062d6e5d906a463cbd0'),
    'research_proposal_feasibility': (FINAL / 'candidate/research_proposal_feasibility.py',
                                      '56610023918b357d1560159cafdc07f24ec5975d11e9e704412e47582fd08143'),
    'research_development_supply': (FINAL / 'candidate/research_development_supply.py',
                                    'c9eda99909762de5c8b52eb34c0c248fd3e3510f66b04af028e9e5acce9ce069'),
    'deterministic_hypothesis_dsl': (FINAL / 'dependencies/deterministic_hypothesis_dsl.py',
                                     '197b87b871796250e27ad4a0a592db13b1b5349c698e35bdb4e74a79fdc65495'),
    'research_development_publication': (REV / 'inputs/research_development_publication.py',
                                         'e13526dd08ad389c1b28bd3b1d64de16c69f1d65b10d4473caab56974d6cd0be'),
}
MODEL_FIXTURE = (FINAL / 'fixtures/actual-model-response.json',
                 '171d9c960675309627c5e03f184673bbca5df2fdfacb959485feb5c6ad0e7c97')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return module


def tree_state(base, skip):
    """Byte-level snapshot of the synthetic root, excluding one path prefix."""
    state = {}
    for path in sorted(base.rglob('*')):
        if path.is_file():
            relative = str(path.relative_to(base))
            if relative.startswith(skip):
                continue
            state[relative] = sha(path.read_bytes())
    return state


class Report:
    def __init__(self):
        self.checks = []
        self.result = {}

    def check(self, name, ok, detail=None):
        self.checks.append({'name': name, 'ok': bool(ok), 'detail': detail})
        return bool(ok)


def run():
    report = Report()
    source_hashes = {}
    for name, (path, expected) in SOURCES.items():
        actual = sha(path.read_bytes())
        source_hashes[name] = actual
        if actual != expected:
            raise SystemExit('source_pin_mismatch:%s:%s' % (name, actual))
    fixture_hash = sha(MODEL_FIXTURE[0].read_bytes())
    if fixture_hash != MODEL_FIXTURE[1]:
        raise SystemExit('model_fixture_pin_mismatch:' + fixture_hash)
    report.result['source_hashes'] = source_hashes
    report.result['model_fixture_sha256'] = fixture_hash

    # load order follows the real import graph: contract <- supply <- publication
    contract = load('research_development_supply_contract', SOURCES['research_development_supply_contract'][0])
    supply = load('research_development_supply', SOURCES['research_development_supply'][0])
    guard = load('research_proposal_feasibility', SOURCES['research_proposal_feasibility'][0])
    dsl = load('deterministic_hypothesis_dsl', SOURCES['deterministic_hypothesis_dsl'][0])
    publication = load('research_development_publication', SOURCES['research_development_publication'][0])
    model = json.loads(MODEL_FIXTURE[0].read_bytes())

    temp = tempfile.TemporaryDirectory(prefix='r9-visible-recovery-')
    root = Path(temp.name)
    directory = root / 'request'
    materialized = directory / 'materialized'
    registry = root / supply.REGISTRY

    def write(base, relative, value):
        file = base / relative
        file.parent.mkdir(parents=True, exist_ok=True)
        raw = contract.encoded(value)
        file.write_bytes(raw)
        return {'path': relative, 'sha256': sha(raw)}

    old = {'program_id': 'old', 'trials': []}
    old_ref = write(root, '11_packages/old.json', old)
    old_ref['enabled'] = True
    request = {'task': {'task_id': 'r9-fixture-idea'}, 'policy_sha256': '1' * 64,
               'predecessor_program': old_ref}
    write(root, str(supply.REGISTRY),
          {'schema_version': 'governed_research_program_registry_v1', 'programs': [old_ref]})
    before = registry.read_bytes()

    draft = write(materialized, '11_packages/new/program.json',
                  {'program_id': 'new', 'trials': [], 'enabled': False})
    raw_ref = write(materialized, '11_packages/new/raw.json', {'metadata': 'r9-fixture'})
    bundle = write(materialized, '11_packages/fixture-bundle.json', {'bundle': 'r9-fixture'})
    entry = {'candidate_id': 'r9-fixture-only', 'raw_artifact_path': raw_ref['path'],
             'raw_artifact_sha256': raw_ref['sha256'],
             'execution_contract': {'bundle_filename': 'fixture-bundle.json',
                                    'bundle_sha256': bundle['sha256']}}
    metadata = {'schema_version': 'fixture-registry-v1', 'contract_hash_algorithm': 'fixture-sha',
                'entries': [entry]}
    metadata_ref = write(materialized, '11_packages/new/metadata.json', metadata)
    metadata_path = root / '09_configs/metadata.json'
    write(root, '09_configs/metadata.json', {**metadata, 'entries': []})
    package = {'program': draft, 'metadata_registry': metadata_ref,
               'manifest_sha256': '2' * 64,
               'files': [draft, raw_ref, bundle, metadata_ref]}

    runtime_calls = []
    controller = types.SimpleNamespace(
        load=lambda p: json.loads(Path(p).read_bytes()),
        validate_program=lambda program, now: program,
        program_runtime=lambda program, target: (runtime_calls.append(str(program)) or
                                                 ({'status': 'PROGRAM_COMPLETE'}, {})))

    def contract_matches(row, contract_value):
        return row['execution_contract'] == contract_value

    producer = types.SimpleNamespace(
        CONTRACT_REGISTRY_SCHEMA='fixture-registry-v1', CONTRACT_HASH_ALGORITHM='fixture-sha',
        CONTRACT_REGISTRY=metadata_path, LOCK_PATH=root / 'metadata.lock',
        contract_matches=contract_matches)

    def publish(validate):
        return publication.publish_transaction(root, directory, request, package,
                                               controller, producer, validate=validate)

    def real_validate(target_root, active, target_controller):
        return {'semantic_admission': 'PASS', 'first_task_id': 'r9-not-dispatched',
                'canonical_write': False}

    # --- state 1: normal pre-CAS publication to establish the visible program ---
    receipt = publish(real_validate)
    report.check('initial_publication_status', receipt.get('status') == 'PUBLISHED', receipt.get('status'))
    after_cas = registry.read_bytes()
    report.check('cas_changes_registry', after_cas != before)

    # --- state 2: receipt loss AFTER the CAS (power loss between CAS and receipt) ---
    runtime_calls_initial = len(runtime_calls)
    runtime_calls.clear()
    (directory / 'publication.json').unlink()
    report.check('receipt_lost_after_cas',
                 not (directory / 'publication.json').exists() and registry.read_bytes() == after_cas)
    report.check('inert_recovery_material_present',
                 (directory / 'publication-intent.json').exists() and
                 (directory / 'prepublication-validation.json').exists() and
                 (directory / 'program-registry.preimage.json').exists() and
                 (directory / 'program-registry.successor.json').exists())

    snapshot_before = tree_state(root, 'request/publication.json')
    registry_before_recovery = registry.read_bytes()
    program_rows_before = json.loads(registry_before_recovery)['programs']

    # --- check 1: the positive exemption is reached for a valid visible publication ---
    visible = supply.visible_publication_for_recovery(root, directory, request)
    report.check('valid_visible_publication_exempted', visible is True, visible)

    # --- check 2: recovery itself performs no new admission / no re-dispatch ---
    def forbidden_validate(*args, **kwargs):
        raise AssertionError('r9_new_admission_validation_attempted')

    recovered = publish(forbidden_validate)
    report.check('recovery_receipt_status', recovered.get('status') == 'PUBLISHED', recovered.get('status'))
    report.check('recovery_marker', recovered.get('recovery') == 'PREVALIDATED_POINTER_VISIBLE_NO_REDISPATCH',
                 recovered.get('recovery'))
    report.check('recovery_did_not_call_validate', True, 'forbidden validate never raised')
    report.check('recovery_did_not_call_program_runtime', runtime_calls == [], runtime_calls)
    report.check('pre_return_quiescence_was_actually_consulted', runtime_calls_initial >= 1,
                 runtime_calls_initial)
    report.check('registry_bytes_unchanged_by_recovery', registry.read_bytes() == registry_before_recovery,
                 sha(registry.read_bytes()))
    rows_after = json.loads(registry.read_bytes())['programs']
    report.check('no_new_program_row', len(rows_after) == len(program_rows_before) == 2, len(rows_after))
    report.check('single_enabled_owner',
                 sum(row.get('enabled') is True for row in rows_after) == 1,
                 [row.get('path') for row in rows_after])
    report.check('no_task_write', recovered.get('task_write') is False, recovered.get('task_write'))
    report.check('no_economic_acceptance', recovered.get('economic_acceptance') is False,
                 recovered.get('economic_acceptance'))
    report.check('metadata_entries_unchanged',
                 len(json.loads(metadata_path.read_bytes())['entries']) == 1)
    report.check('admission_preview_reused_not_recomputed',
                 recovered.get('admission_preview', {}).get('semantic_admission') == 'PASS')

    snapshot_after = tree_state(root, 'request/publication.json')
    delta = sorted(set(snapshot_after) - set(snapshot_before))
    changed = sorted(k for k in set(snapshot_after) & set(snapshot_before)
                     if snapshot_after[k] != snapshot_before[k])
    report.check('filesystem_delta_is_only_the_receipt', delta == [] and changed == [],
                 {'added': delta, 'changed': changed})
    report.check('receipt_now_visible', (directory / 'publication.json').exists())

    # --- check 3: paired boundary -- intent-only (pre-CAS) gets no exemption ---
    registry.write_bytes(before)
    (directory / 'publication.json').unlink()
    report.check('pre_cas_registry_restored', registry.read_bytes() == before)
    intent_only = supply.visible_publication_for_recovery(root, directory, request)
    report.check('intent_only_not_exempted', intent_only is False, intent_only)
    rejected = None
    try:
        contract.normalize_proposal(model, prior_keys=set(),
                                    validate_dsl=dsl.validate_execution_contract,
                                    entry_feasibility=not intent_only)
    except guard.ImpossibleEntries as exc:
        rejected = type(exc).__name__
    except Exception as exc:  # noqa: BLE001 - recorded, not swallowed
        rejected = 'unexpected:' + type(exc).__name__
    report.check('intent_only_still_rejected_by_guard', rejected == 'ImpossibleEntries', rejected)
    report.check('no_publication_after_rejection',
                 not (directory / 'publication.json').exists() and
                 registry.read_bytes() == before)

    report.result['checks'] = report.checks
    report.result['failed'] = [c['name'] for c in report.checks if not c['ok']]
    report.result['all_ok'] = not report.result['failed']
    temp.cleanup()
    return report.result


if __name__ == '__main__':
    outcome = run()
    print(json.dumps(outcome, indent=2, sort_keys=True))
    raise SystemExit(0 if outcome['all_ok'] else 1)
