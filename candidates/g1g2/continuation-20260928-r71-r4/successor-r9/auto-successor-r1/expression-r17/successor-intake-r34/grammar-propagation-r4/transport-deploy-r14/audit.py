"""Read-only R14 blocker evidence. This is NOT a qualified deployer."""
import ast
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
import types

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
R4 = HERE.parent
R12 = R4 / 'transport-initial-r12'
HUB = Path('/opt/quant-fabric')
PINS = {
    'transport-initial-r12/assemble_transport_candidate.py':
        'f6b65e562b88363fc67dea24f8d3cc6345cd068fa5bbd3a7328ad1e5a623ecd0',
    'transport-initial-r12/review-v2/assembly-plan.json':
        '7c8a086e229db74f711cab08723d5be57c66c7b71acb6169c5c863216a3ee99b',
    'transport-initial-r12/review-v2/qualification-manifest.candidate.json':
        'c117d086097dcb9feead288b14bdd1e54c02b82f15fa9eccfd13d11c5f292b3e',
    'closure-r12/source60-manifest.actual.json':
        'a084a69e8c06bfe3c919e1d424c8b9b76a64e064cfc6254c1ced1665f076e5f6',
    'closure-r12/preconditions.actual.json':
        '8d4ba68e5d778ed261e1dd73b0df47dd3aa800ae4fb2ba2bd14dee03a47ba96e',
    'deployment/deploy.py':
        '00f05b65fb58a7bedf9b08a882b060c369c9a49ccec3fa35f58385a24bad012e',
    'deployment/contracts.py':
        '17f2a3bcc65dc9fc0252c7165d85ebd9ddff3ef0c498e01b65483c6a1df16a02',
    'pending-consumer-r8/deployment/common.py':
        '0877d9977c39d49300d6a92ad1ac344ba22aa7a8be71a8205a194435a69663a3',
}
R18_PIN = '259ee3bc6f15e1c0fb99c84ea851cf31fff6375c799e3b534541ff6fc27bac73'


def require(ok, reason):
    if not ok:
        raise ValueError('transport_r14:' + reason)


def sha(body):
    return hashlib.sha256(body).hexdigest()


def read(path, pin=None):
    require(path.is_absolute() and path.resolve() == path and path.is_file(), 'physical_file')
    with path.open('rb') as stream:
        body = stream.read(2097153)
    require(len(body) <= 2097152, 'bounded_file')
    require(pin is None or sha(body) == pin, 'hash:' + str(path))
    return body


def module(path, pin):
    body = read(path, pin)
    value = types.ModuleType('_r14_readonly_' + path.stem)
    value.__file__ = str(path)
    exec(compile(body, str(path), 'exec', dont_inherit=True), value.__dict__)
    return value


def original_common():
    path = R4 / 'pending-consumer-r8/deployment/common.py'
    return module(path, PINS[str(path.relative_to(R4))])


def retained():
    # This only loads the original helpers. Tests replace OS service callbacks.
    utility = module(R4.parent.parent / 'rollout-r18/deploy_accepted.py', R18_PIN)
    return utility.retained_helpers()


def original_guarded_recovery():
    path = R4 / 'deployment/deploy.py'
    tree = ast.parse(read(path, PINS['deployment/deploy.py']))
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                 and n.name == 'guarded_recovery']
    require(len(functions) == 1, 'original_guard_shape')
    fragment = ast.Module(body=functions, type_ignores=[])
    namespace = {'require': require}
    exec(compile(fragment, str(path), 'exec', dont_inherit=True), namespace)
    return namespace['guarded_recovery']


def window(value, now):
    """Necessary-only time predicate. Passing it grants no resource authority."""
    require(type(value) is dict, 'resource_missing')
    created = datetime.fromisoformat(value['created_at'].replace('Z', '+00:00'))
    expires = datetime.fromisoformat(value['expires_at'].replace('Z', '+00:00'))
    require(created.tzinfo is not None and expires.tzinfo is not None
            and created <= now < expires, 'resource_window')


def actor_projection(event):
    """Reject a foreign actor before verification; never establishes acceptance."""
    require(type(event) is dict and event.get('reviewed_by') == 'cloud-hub-01 / Hermes',
            'wrong_actor')
    require(event.get('canonical_decision') in ('ACCEPTED', 'ACCEPTED_WITH_NOTES'),
            'actor_decision')


def codepoint(path, symbol):
    tree = ast.parse(read(path))
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == symbol]
    require(len(nodes) == 1, 'codepoint:' + symbol)
    node = nodes[0]
    return {'path': str(path), 'symbol': symbol, 'line': node.lineno,
            'end_line': node.end_lineno, 'sha256': sha(read(path))}


def inspect():
    for name, pin in PINS.items():
        read(R4 / name, pin)
    assembler = module(R12 / 'assemble_transport_candidate.py',
                       PINS['transport-initial-r12/assemble_transport_candidate.py'])
    built = assembler.build()  # Pure reconstruction from retained actual captures.
    plan = json.loads(read(R12 / 'review-v2/assembly-plan.json'))
    candidate = json.loads(read(R12 / 'review-v2/qualification-manifest.candidate.json'))
    require(built['scope'] == candidate['consumer_migration_scope']
            == json.loads(read(R12 / 'review-v2/consumer_migration_scope.json')), 'scope_exact')
    require(built['owner'] == candidate['consumer_owner_scope']
            == json.loads(read(R12 / 'review-v2/consumer_owner_scope.json')), 'owner_exact')
    require(built['adapter'] == read(R12 / 'candidate/pending_decision_adapter.py'), 'adapter_exact')
    require(candidate['launcher_plan'] == plan and built['replacement']
            == plan['replacement_source_pins'], 'plan_exact')
    prefix = str(assembler.REL) + '/'
    for row in candidate['files']:
        require(row['path'].startswith(prefix), 'R12_file_namespace')
        body = read(R12 / row['path'][len(prefix):], row['sha256'])
        require(len(body) == row['bytes'], 'file_bytes')
    for row, rebuilt in zip(plan['launchers'], built['launchers']):
        require(row == {k: rebuilt[k] for k in row}, 'launcher_metadata')
        require(read(R12 / 'launchers-v2' / rebuilt['name']) == rebuilt['after']
                and read(R12 / 'preimage/launchers-v2' / rebuilt['name']) == rebuilt['before'],
                'launcher_bytes')
    require(len(plan['launchers']) == 4 and len(plan['original_source_pins']) == 24
            and set(plan['changed_sources']) == set(assembler.CHANGED), 'bounded_delta')
    require(candidate['registry_role'] == 'CANDIDATE_NOT_SUBMITTABLE'
            and candidate['scoped_review_resource'] ==
                'MISSING_REQUIRES_SEPARATE_TRANSPORT_DELEGATION', 'candidate_not_qualification')
    contracts = module(R4 / 'deployment/contracts.py', PINS['deployment/contracts.py'])
    require(contracts.FLOOR == 4294967296, 'original_4GiB_floor')
    r18 = retained()
    require(r18.SERVICES == ('quant-fabric-self-operating-daemon.service',
                            'cloud-hub-api.service', 'cloud-hub-api-tls.service'), 'same_owners')
    points = [
        (R4 / 'pending-consumer-r8/deployment/common.py', 'acceptance'),
        (R4.parent / 'installed_sources34.py', 'installed'),
        (R4 / 'deployment/deploy.py', 'guarded_recovery'),
        (R4 / 'deployment/contracts.py', 'held_registry'),
        (R12 / 'candidate/research_supply_migration.py', 'resolve'),
        (R12 / 'candidate/research_supply_migration.py', 'initial_transport_marker'),
        (R12 / 'candidate/research_development_supply.py', 'observer_candidate'),
        (R4 / 'closure-r12/preimage/10_scripts/research_development_material_reopen.py',
         'initial_material'),
        (R4 / 'closure-r12/preimage/10_scripts/research_development_material_reopen.py',
         'admission_authority'),
        (R4 / 'closure-r12/preimage/10_scripts/research_consumer_bootstrap.py', 'install'),
        (R4.parent / 'bounded_receiver_resource34_r2.py', 'quiet'),
        (R4.parent.parent / 'rollout-r18/retained/deploy_accepted.py', 'stop_owners'),
        (R4.parent.parent / 'rollout-r18/retained/deploy_accepted.py', 'recover_after_failure'),
    ]
    return {
        'status': 'BLOCKED_NO_QUALIFIED_DEPLOYER',
        'checked_at': datetime.now(timezone.utc).isoformat(),
        'offline_V2_reconstruction': 'PASS_NOT_AUTHORITY',
        'candidate_manifest_sha256': sha(read(R12 / 'review-v2/qualification-manifest.candidate.json')),
        'source_count': 24, 'changed_sources': list(assembler.CHANGED),
        'launcher_count': 4, 'four_lock_contract_retained': True, 'original_floor_bytes': contracts.FLOOR,
        'blockers': [
            'NO_TRANSPORT_QUALIFICATION_RESOURCE_OR_CURRENT_SIGNED_MANIFEST_IN_RETAINED_INPUTS',
            'HELD_REOPEN_FLAG_DOES_NOT_GATE_INITIAL_REUSE_OR_NATURAL002',
            'DISABLING_SUPPLY_BLOCKS_V4_RESOLVER_AND_IS_NOT_IN_SIGNED_V2_ASSEMBLY_PLAN',
            'V4_MARKER_CONSUMES_MIGRATION_ACCEPTANCE_NOT_SEPARATE_RUNTIME_ACCEPTANCE',
        ],
        'codepoints': [codepoint(path, symbol) for path, symbol in points],
        'qualified_drycheck': 'NOT_RUN_NO_ACTUAL_RESOURCE_CURRENT_SIGNATURE',
        'CAS_transition': 'NOT_IMPLEMENTED_SAFETY_GATE_UNRESOLVED',
        'original_HMAC_Root_Registry_acceptance': 'NOT_RUN_LOCAL_CAPTURE_IS_NOT_AUTHORITY',
        'database_copied': False, 'database_restored': False, 'deployed': False,
        'signed': False, 'paid_calls': 0, 'enqueue': False, 'production_writes': False,
        'runtime_resources_selected': False, 'R13_authorizes_transport_runtime': False,
    }


if __name__ == '__main__':
    try:
        print(json.dumps(inspect(), sort_keys=True, indent=2))
    except Exception as error:
        print(json.dumps({'status': 'AUDIT_FAILED_CLOSED', 'error': str(error),
                          'deployed': False, 'production_writes': False}))
    raise SystemExit(2)
