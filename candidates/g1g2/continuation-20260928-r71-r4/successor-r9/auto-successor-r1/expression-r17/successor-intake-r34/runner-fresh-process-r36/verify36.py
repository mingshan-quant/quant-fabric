"""Generate local immutable run evidence. Never imports production helpers."""
import ast
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
EXTERNAL = HERE.parent / 'relay-continuation-r37'


def ref(path):
    return dict(path=str(path), sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def functions(path):
    return {node.name: ast.dump(node, include_attributes=False)
            for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.FunctionDef)}


def main():
    inputs = [HERE / name for name in ('research_settlement_runner_r36.py', 'test_runner36.py',
              'test_receiving36.py', 'test_protocol36.py', 'test_side_effect36.py', 'test_inline36.py', 'verify36.py',
              'research_settlement_runner_r1.readonly.py', 'research_settlement_relay.readonly.py',
              'choices_contract22.readonly.py', 'operating_entry16.readonly.py', 'operating_resource16.readonly.py')]
    inputs += [EXTERNAL / name for name in ('research_settlement_relay_r37.py', 'test_relay37.py')]
    inputs += [HERE.parent / name for name in ('prepare_native_intake34.py', 'installed_sources34.py',
                                               'qualification_adapter34.py')]
    inputs += [HERE.parent / name for name in ('bounded_receiver_resource34.py', 'test_bounded_resource34.py')]
    r4 = HERE.parents[4]
    inputs += [r4 / 'native-run/native_run.py',
               r4 / 'successor-r9/hub-versioned-source/snapshot/10_scripts/canonical_delivery_registry.py']
    before = [ref(path) for path in inputs]
    source = ast.parse((HERE / 'research_settlement_runner_r36.py').read_bytes())
    embedded = next(node.value.value for node in source.body
                    if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'R37_SHA256'
                                                            for t in node.targets))
    if embedded != ref(EXTERNAL / 'research_settlement_relay_r37.py')['sha256']:
        raise ValueError('R37_CHANGED_REVIEW_PIN_MUST_BE_SYNCHRONIZED')
    folder = HERE / ('verification36-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    folder.mkdir(mode=0o700)
    old = functions(HERE / 'research_settlement_runner_r1.readonly.py')
    new = functions(HERE / 'research_settlement_runner_r36.py')
    retained = ['native', 'recover_native', 'reserve_native', 'check_native_window',
                'repair_context', 'protected', 'preserve_partial', 'main']
    equal = {name: old[name] == new[name] for name in retained}
    suites = []
    for filename, count in (('test_runner36.py', 26), ('test_receiving36.py', 23),
                            ('test_protocol36.py', 67), ('test_side_effect36.py', 4), ('test_inline36.py', 30)):
        command = [sys.executable, '-B', str(HERE / filename)]
        with (folder / (filename + '.log')).open('xb') as log:
            result = subprocess.run(command, cwd=HERE, stdout=log, stderr=subprocess.STDOUT, timeout=90)
        suites.append(dict(command=command, expected_executions=count, exit_code=result.returncode,
                           log=ref(folder / (filename + '.log'))))
    after = [ref(path) for path in inputs]
    receipt = dict(schema='runner36_local_verification_v1', status='SYNTHETIC_NOT_LIVE_ACCEPTANCE',
                   inputs=before, inputs_unchanged=before == after, retained_ast_equal=equal,
                   relay_embedded_pin=embedded, suites=suites,
                   r36_original_tests=26, r36_added_transport_tests=23, r36_added_integration_tests=2,
                   upstream_r37_rerun_tests=65,
                   side_effect_binding_boundary_tests=4,
                   inline_transport_and_recovery_tests=30,
                   side_effect_recovery_scope='ACCEPTOR_ONLY_EXPLICIT_LITERAL_ARGV_V1_FRESH_PRELAUNCH_BASELINE',
                   historical_query_file_sdk1_recovery_supported=False,
                   production_actions_performed=False, model_calls=0, signatures_created=0,
                   live_registrations=0, sdk_exit1_registration_recovery_supported='CONDITIONAL_NOT_LIVE_VERIFIED')
    path = folder / 'verification.json'
    with path.open('x') as out:
        json.dump(receipt, out, ensure_ascii=False, sort_keys=True, indent=2)
        out.write('\n')
    print(json.dumps(dict(receipt=str(path), pass_=all(equal.values()) and before == after
                         and all(row['exit_code'] == 0 for row in suites)), ensure_ascii=False))
    return 0 if all(equal.values()) and before == after and all(row['exit_code'] == 0 for row in suites) else 1


if __name__ == '__main__':
    raise SystemExit(main())
