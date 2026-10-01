"""Exact-preimage review proposals only; no source edits or deployment."""
import difflib
import hashlib
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PINS = dict(settlement_runner='8f9a714aec271df1d85066bd0e34fb2a70e3b2b017014c25248eb201db459192',
            settlement_relay='2012c7b0eacfd8aae34e2c3f07d35f1ec22708ed049afdacac52eb4965e5c52b')

RUNNER_HELPER = '''def committed_completion(root, directory, config):
    ref = config.get('committed_reconcile')
    if ref is None or not (directory / 'committed-reconciliation-request.json').exists():
        return None
    R.require(ref in config['pinned_inputs']
              and config['qualification_adapter'] in config['pinned_inputs'], 'reviewed_committed_reconcile')
    helper = module(root, ref, 'committed_signed_side_effect')
    adapter = module(root, config['qualification_adapter'], 'original_qualification_adapter')
    return helper.append(R, adapter, root, directory, config['qualification_adapter'])


'''

RELAY_HELPER = '''def committed_completion(root, directory, config):
    ref = config.get('committed_reconcile')
    if ref is None or not (directory / 'committed-reconciliation-request.json').exists():
        return None
    require(ref in config['pinned_inputs']
            and config['qualification_adapter'] in config['pinned_inputs'], 'reviewed_committed_reconcile')
    import sys
    import types
    def load(ref, name):
        value = types.ModuleType(name)
        value.__file__ = str(physical(root, ref['path']))
        exec(compile(checked(root, ref), value.__file__, 'exec'), value.__dict__)
        return value
    helper = load(ref, 'committed_signed_side_effect')
    adapter = load(config['qualification_adapter'], 'original_qualification_adapter')
    receipt = helper.append(sys.modules[__name__], adapter, root, directory, config['qualification_adapter'])
    return dict(status=receipt['status'], event_id=receipt['event_id'], launched=False,
                duplicate_suppressed=True, native_retry=False,
                native_status=receipt['native_status'], native_provenance_repaired=False,
                reconciliation_path=str(directory / 'committed-reconciliation.json'))


'''

def proposed(kind):
    assert kind in PINS
    original = (BASE / (kind + '.py')).read_bytes()
    assert hashlib.sha256(original).hexdigest() == PINS[kind], 'preimage_changed'
    source = original.decode()
    def replace(before, after):
        nonlocal source
        assert source.count(before) == 1, 'review_anchor_changed'
        source = source.replace(before, after)
    if kind == 'settlement_runner':
        replace('def main():\n', RUNNER_HELPER + 'def main():\n')
        replace("    with R.locked(directory / '.runner.lock'):\n", """    with R.locked(directory / '.runner.lock'):
        committed = committed_completion(root, directory, R.decode(R.raw(args.config)))
        if committed is not None:
            print(json.dumps(committed), flush=True)
            return
""")
    else:
        replace('def recover_wrapper(root, directory, runner):\n', RELAY_HELPER + 'def recover_wrapper(root, directory, runner):\n')
        replace('    """Resume custody/registration only; native launch intents prohibit paid replay."""\n', '''    """Resume custody/registration only; native launch intents prohibit paid replay."""
    committed = committed_completion(root, directory, decode(raw(directory / 'config.json')))
    if committed is not None:
        return committed
''')
        replace("    with locked(state / '.lock'):\n        unfinished =", """    with locked(state / '.lock'):
        # An explicit protected request appends a successor, never rewrites completion.
        pending = [p.parent for p in state.glob('*/committed-reconciliation-request.json')
                   if not (p.parent / 'committed-reconciliation.json').exists()]
        require(len(pending) <= 1, 'multiple_pending_committed_reconciliations')
        if pending:
            committed = committed_completion(root, pending[0], config)
            if committed is not None:
                return committed
        unfinished =""")
    compile(source, kind + '-review-proposal', 'exec')
    return original.decode(), source

def diff(kind):
    before, after = proposed(kind)
    target = '10_scripts/research_' + kind + '.py'
    return ''.join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                      fromfile='a/' + target, tofile='b/' + target))

if __name__ == '__main__':
    print(diff('settlement_runner'))
    print(diff('settlement_relay'))
