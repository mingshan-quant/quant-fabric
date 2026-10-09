"""Create-only mechanical dependency copies and original Worker callsite patch."""
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
B100 = HERE.parent
WORKER_SHA = '5ed8620fb937bdd8ff9118b96f6667b3c543d65006c0b6e14e701003f5a5ef8d'


def patched_worker(raw):
    assert hashlib.sha256(raw).hexdigest() == WORKER_SHA
    text = raw.decode('utf-8')
    old = '    def _run_structured_backtest(self, task_id, params, strategy_name=None, strategy_path=None, parameter_set=None):\n'
    new = old + '''        fixed_io = getattr(self, "_research_d_io", None)
        if fixed_io is not None and fixed_io.active:
            import qf_ft_fixed_carrier as fixed_carrier
            fixed_carrier.precheck(self, task_id)
'''
    assert text.count(old) == 1
    text = text.replace(old, new)
    old = '''                command = self._freqtrade_execution_command(
                    layout, deterministic_metadata, *command_arguments
                )
                backtest = self._run_process(
'''
    new = '''                if fixed_io is not None and fixed_io.active:
                    prepared_child = fixed_carrier.prepare(
                        self, task_id, layout, artifact_prepare, deterministic_metadata,
                        run_dir, strategy_path, config_path, command_arguments)
                    command = prepared_child["command"]
                    process_environment = prepared_child["environment"]
                else:
                    command = self._freqtrade_execution_command(
                        layout, deterministic_metadata, *command_arguments
                    )
                backtest = self._run_process(
'''
    assert text.count(old) == 1
    return text.replace(old, new).encode('utf-8')


def main():
    copies = {
        'qf_ft_fixed_export.py': (B100 / 'storage-ft-fixed-output-r1/candidate/fixed_export.py',
            '778b2b7302b76d53fdf12e8fd848ad51dd75c59fc61a0c8f8e75d24e71424759'),
        'qf_freqtrade_offline_metadata.py': (B100 / 'storage-ft-fixed-output-r1/sources/worker/qf_freqtrade_offline_metadata.py',
            'ff1e0e382af0d427c1e5e533edf853ce9d40bfecf46520291f664aeb2a08aff2'),
    }
    refs = []
    for name, (path, sha) in copies.items():
        raw = path.read_bytes()
        assert hashlib.sha256(raw).hexdigest() == sha
        with (HERE / 'runtime' / name).open('xb') as f:
            f.write(raw)
        refs.append({'source': str(path), 'target': 'runtime/' + name, 'sha256': sha})
    path = B100 / 'storage-managed-sampling-candidate/base/local_worker_client.py'
    raw = path.read_bytes()
    patched = patched_worker(raw)
    delta = ''.join(difflib.unified_diff(raw.decode().splitlines(True), patched.decode().splitlines(True),
        fromfile='a/local_worker_client.py', tofile='b/local_worker_client.py'))
    with (HERE / 'PARENT_CALLSITE.patch').open('x') as f:
        f.write(delta)
    refs.append({'source': str(path), 'sha256': WORKER_SHA,
                 'patched_in_memory_sha256': hashlib.sha256(patched).hexdigest()})
    with (HERE / 'BUILD_REFERENCES.json').open('x') as f:
        json.dump(refs, f, indent=2); f.write('\n')
    print('Created two unchanged dependencies and a bounded Worker callsite patch; no installation.')


if __name__ == '__main__':
    main()
