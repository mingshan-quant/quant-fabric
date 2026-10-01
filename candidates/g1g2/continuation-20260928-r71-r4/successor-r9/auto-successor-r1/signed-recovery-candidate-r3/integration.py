"""Generate a review diff only. Never edit/import the deployed runner."""
import difflib
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
RUNNER_SHA = '6265922e0a330e04c1641d9a47dd61368a531436a41c45dfbcbea68286e34d6f'
ADAPTER_SHA = 'b6056a78d4fa1e6cae636c2c822988c844e657fd4302ac3947c39192caa16c3b'
LIVE_RUNNER_SHA = '8f9a714aec271df1d85066bd0e34fb2a70e3b2b017014c25248eb201db459192'


def candidate_source(baseline='repair'):
    assert baseline in {'repair', 'live'}, 'unknown_baseline'
    path = BASE / ('NEW/repair-r1/settlement_runner.py' if baseline == 'repair' else 'settlement_runner.py')
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == (RUNNER_SHA if baseline == 'repair' else LIVE_RUNNER_SHA), 'frozen_runner_changed'
    assert hashlib.sha256((BASE / 'qualification_adapter.py').read_bytes()).hexdigest() == ADAPTER_SHA
    original = raw.decode()
    source = original

    def replace(before, after):
        nonlocal source
        assert source.count(before) == 1, 'integration_anchor_changed'
        source = source.replace(before, after)

    replace('def finish_registration(root, report, config, event, directory):\n', '''def finish_registration(root, report, config, event, directory, *, signed_recovery=False):
    adapter = module(root, config['qualification_adapter'], 'event_qualification_adapter')

    def recovery_proof():
        ref = config['signed_recovery']
        R.require(ref in config['pinned_inputs'], 'reviewed_signed_recovery_required')
        helper = module(root, ref, 'signed_side_effect_custody')
        witness_ref = config['trusted_capture']
        R.require(witness_ref in config['pinned_inputs'], 'reviewed_trusted_capture_required')
        verifier = module(root, witness_ref, 'trusted_native_pipe_witness')
        return helper.discover(R, adapter, root, report / 'qualification/manifest.json',
                               report / 'acceptor', directory / 'native-attempts/acceptor',
                               witness_verifier=verifier)

    if signed_recovery:
        proof = recovery_proof()
        # This is a custody descriptor, never an independent final disposition.
        R.freeze(directory / 'signed-recovery.json', proof)
        R.freeze(directory / 'registration-intent.json', {
            'event_id': event['event_id'], 'adapter': config['qualification_adapter'],
            'manifest': proof['manifest'], 'signature': proof['signature'],
            'registry_event_id': proof['registry_event_id'],
            'signed_recovery': reference(root, directory / 'signed-recovery.json')})
''')
    replace("        for key in ('manifest', 'signature', 'independent_final'):\n            R.checked(root, inputs[key])\n", """        for key in ('manifest', 'signature'):
            R.checked(root, inputs[key])
        if 'signed_recovery' not in inputs:
            R.checked(root, inputs['independent_final'])
""")
    replace("    adapter = module(root, config['qualification_adapter'], 'event_qualification_adapter')\n    try:\n        result = adapter.register", """    def check_recovery():
        if 'signed_recovery' in inputs:
            R.require('independent_final' not in inputs
                      and inputs['signed_recovery']['path'] == str((directory / 'signed-recovery.json').relative_to(root)),
                      'separate_recovery_custody')
            proof = R.decode(R.checked(root, inputs['signed_recovery']))
            R.require(proof == recovery_proof()
                      and all(inputs[key] == proof[key] for key in ('manifest', 'signature', 'registry_event_id')),
                      'recovery_custody_changed')
    try:
        check_recovery()
        result = adapter.register""")
    replace("        R.require(result.get('status') == 'REGISTERED_READ_BACK_NOT_ACCEPTANCE', 'registration_not_read_back')\n", """        check_recovery()
        R.require(result.get('status') == 'REGISTERED_READ_BACK_NOT_ACCEPTANCE', 'registration_not_read_back')
""")
    replace("    return {'status': 'REGISTERED_AWAITING_ORIGINAL_OBSERVER', 'event_id': event['event_id'],\n", """    return {'status': 'REGISTERED_AWAITING_ORIGINAL_OBSERVER', 'event_id': event['event_id'],
            **({'native_status': 'FAILURE_PRESERVED_NO_MODEL_RETRY',
                'signed_recovery': inputs['signed_recovery'], 'autonomous_recovery_proven': False}
               if 'signed_recovery' in inputs else {}),
""")
    recover_call = "recover_native(root, report, config, event, directory, 'acceptor'" + (', run_prefix)' if baseline == 'repair' else ')')
    replace('        _, final = ' + recover_call + '\n', '        try:\n            _, final = ' + recover_call + '\n' + """
        except RecoveryPending as exc:
            if ('signed_recovery' not in config
                    or exc.status != 'EXISTING_NATIVE_CUSTODY_PENDING'
                    or str(exc) != 'ValueError:settlement_receiver:native_failure_preserved'):
                raise
            return finish_registration(root, report, config, event, directory, signed_recovery=True)
""")
    before = """    review_receipt, review_final = native(root, report / 'acceptor', config['acceptor_invocation'],
        request_path.read_text(), 'manifest-sha256:' + R.sha(R.raw(manifest_path)),
        RUN_PREFIX + '-qual', control_dir=directory)
"""
    before = before.replace('RUN_PREFIX', 'run_prefix' if baseline == 'repair' else "event['event_id'][:20]")
    replace(before, "    try:\n" + ''.join('    ' + line + '\n' for line in before.splitlines()) + """    except ValueError as exc:
        if 'signed_recovery' not in config or str(exc) != 'settlement_receiver:native_failure_preserved':
            raise
        return finish_registration(root, report, config, event, directory, signed_recovery=True)
""")
    return original, source


def diff(baseline='repair'):
    original, candidate = candidate_source(baseline)
    target = 'NEW/repair-r1/settlement_runner.py' if baseline == 'repair' else '10_scripts/research_settlement_runner.py'
    return ''.join(difflib.unified_diff(original.splitlines(True), candidate.splitlines(True),
        fromfile='a/' + target, tofile='b/' + target))


if __name__ == '__main__':
    print(diff(), end='')
