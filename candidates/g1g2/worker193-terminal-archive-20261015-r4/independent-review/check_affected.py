"""R4-only review: exact bytes, real local outbox fixtures, explicit native model."""
import sys
sys.dont_write_bytecode = True
import ast
import base64
from contextlib import contextmanager, redirect_stdout, redirect_stderr
import ctypes
import gzip
import hashlib
import importlib.util
import io
import json
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent
INPUT = ROOT / 'input'
R3 = Path("/Users/dengmingshan/Documents/阿里云分布式量化项目组/.codex-work/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r10-r2-business-continuation-20261010/continuation-20261015/mandate-1qsr-actual-continuation-r1/worker193-byte-bound-analysis-r1/recovery-native-executor-r3/recover_original_terminal_state.py")
MANIFEST_SHA = '33402ca1a6bbe70988b31ce41339b2613dae96925786597afa9148ce21b667a9'


def audit(event, args):
    if event in {'socket.connect', 'socket.bind', 'socket.getaddrinfo', 'subprocess.Popen', 'os.system', 'ctypes.dlopen'}:
        raise AssertionError('forbidden native/network boundary: ' + event)
    if event == 'open':
        path, mode, flags = args
        if isinstance(path, (str, bytes)) and (any(c in (mode or '') for c in 'wax+') or flags & 3):
            assert Path(path).resolve().is_relative_to(ROOT), 'write outside independent scope'


sys.addaudithook(audit)
sha = lambda raw: hashlib.sha256(raw).hexdigest()
manifest_bytes = (INPUT / 'DELIVERY_MANIFEST.json').read_bytes()
assert sha(manifest_bytes) == MANIFEST_SHA
manifest = json.loads(manifest_bytes)
for row in manifest['files']:
    raw = (INPUT / row['path']).read_bytes()
    assert len(raw) == row['bytes'] and sha(raw) == row['sha256']
old = R3.read_bytes()
new = (INPUT / 'recover_original_terminal_state.py').read_bytes()
delta_raw = (INPUT / 'R3_TO_R4_DELTA.json').read_bytes()
with gzip.GzipFile(fileobj=io.BytesIO((INPUT / 'R3_TO_R4_DELTA.json.gz').read_bytes())) as z:
    assert z.read(len(delta_raw) + 1) == delta_raw
delta = json.loads(delta_raw)
assert len(old) == delta['base_B'] and sha(old) == delta['base_sha256']
assert 0 <= delta['prefix_B'] <= len(old) and 0 < delta['suffix_B'] <= len(old) - delta['prefix_B']
rebuilt = old[:delta['prefix_B']] + base64.b64decode(delta['replacement_base64'], validate=True) + old[-delta['suffix_B']:]
assert rebuilt == new and len(new) == delta['target_B'] == 22485
assert sha(new) == delta['target_sha256'] == '7a0a92893587a567d78d1e7f123dc5d1a0b9e21710a8aec0618f2c0501f6d05f'
trees = [ast.parse(x) for x in (old, new)]
def unchanged(tree):
    return [ast.dump(n, include_attributes=False) for n in tree.body
            if not isinstance(n, ast.FunctionDef) or n.name not in {'execute', 'main', 'terminal_archive_outbox_scope'}]
assert unchanged(trees[0]) == unchanged(trees[1])
assert (INPUT / 'test_recovery_executor.py').read_bytes() == (R3.parent / 'test_recovery_executor.py').read_bytes()

spec = importlib.util.spec_from_file_location('isolated_r4', INPUT / 'recover_original_terminal_state.py')
E = importlib.util.module_from_spec(spec)
spec.loader.exec_module(E)
proof = (INPUT / E.CANONICAL_NAME).read_bytes()
release = (INPUT / E.RELEASE_NAME).read_bytes()
E.qualify_canonical(proof)
E.qualify_release(release)
rows = []


def record(name, **facts):
    rows.append(dict(case=name, outcome='EXPECTED', **facts))


def hold(call, code):
    try:
        call()
    except E.Hold as error:
        assert code in str(error), str(error)
        return str(error)
    raise AssertionError('expected refusal: ' + code)


def setup(name):
    root = ROOT / 'owned-fixtures' / name
    root.mkdir(parents=True)
    base = root / 'node'
    work = base / 'work'
    work.mkdir(parents=True)
    return root, base, work


def map_paths(base, work, denied=None):
    mapping = {E.WORK: work, E.STATE: work / 'active_task_state.json', E.ARCHIVE: work / 'archive.json'}
    candidates = [str(Path(str(base / 'outbox')) / leaf) for leaf in ('results', 'evidence')]
    candidates += [str(work / 'outbox' / leaf) for leaf in ('results', 'evidence')]
    win = [str(E.ntpath.dirname(E.WORK) + '\\outbox\\' + leaf) for leaf in ('results', 'evidence')]
    win += [E.WORK + '\\outbox\\' + leaf for leaf in ('results', 'evidence')]
    mapping.update(zip(win, map(Path, candidates)))
    def path(value):
        text = str(value)
        if denied is not None and text == win[denied]:
            raise PermissionError('owned lstat refusal model')
        return mapping.get(text, Path(value))
    return path, [Path(x) for x in candidates]


for name in ('absent', 'empty', 'unrelated_UNKNOWN', 'top_identity', 'nested_identity', 'partial_original',
             'same_task_filename', 'denied_lstat', 'alias', 'bounded_scan'):
    root, base, work = setup(name)
    path, leaves = map_paths(base, work, denied=0 if name == 'denied_lstat' else None)
    if name not in {'absent', 'denied_lstat'}:
        for leaf in leaves:
            leaf.mkdir(parents=True)
    if name == 'unrelated_UNKNOWN':
        slot = leaves[0] / 'result_conflicts/old7953'
        slot.mkdir(parents=True)
        (slot / 'original.json').write_bytes(E.encode({'payload': {'task_id': 'old7953', 'status': 'UNKNOWN'}}))
    elif name == 'top_identity':
        (leaves[0] / 'meta.json').write_bytes(E.encode({'task_id': E.TASK, 'payload': {}}))
    elif name == 'nested_identity':
        (leaves[2] / 'meta.json').write_bytes(E.encode({'payload': {'task_id': 'other'}, 'identity': {'task_id': E.TASK}}))
    elif name == 'partial_original':
        slot = leaves[3] / 'result_conflicts/partial'
        slot.mkdir(parents=True)
        (slot / 'original.json').write_bytes(E.encode({'payload': {'task_id': E.TASK}}))
    elif name == 'same_task_filename':
        (leaves[1] / (E.TASK + '.binary')).write_bytes(b'owned fixture')
    elif name == 'alias':
        leaves[0].rmdir()
        leaves[0].symlink_to(leaves[1], target_is_directory=True)
    elif name == 'bounded_scan':
        (leaves[0] / 'meta.json').write_bytes(E.encode({'task_id': 'other'}))
    before = {str(p): sha(p.read_bytes()) for p in root.rglob('*') if p.is_file()}
    with patch.object(E, 'Path', path):
        if name in {'absent', 'empty', 'unrelated_UNKNOWN'}:
            result = E.terminal_archive_outbox_scope({})
            assert result['original_outbox_roots'] == [] and result['outbox_status'] == 'UNLOCATED_UNSETTLED_PRESERVED'
            assert len(result['observed_candidate_roots_checked']) == (0 if name == 'absent' else 4)
            assert all(result[k] is False for k in ('ordinary_release_completed', 'outbox_settlement_authorized', 'runtime_admission_authorized', 'restart_authorized', 'claim_authorized', 'send_authorized'))
        elif name == 'denied_lstat':
            try:
                E.terminal_archive_outbox_scope({})
                raise AssertionError('PermissionError treated absent')
            except PermissionError:
                pass
        elif name == 'bounded_scan':
            with patch.object(E, 'OUTBOX_MAX_BYTES', 1):
                hold(lambda: E.terminal_archive_outbox_scope({}), 'PROOF_SIZE_TYPE')
        else:
            predicate = {'top_identity': 'ORIGINAL_TASK_OUTBOX_STILL_PENDING', 'nested_identity': 'ORIGINAL_TASK_OUTBOX_STILL_PENDING',
                         'partial_original': 'SAME_TASK_PARTIAL_OR_CONFLICT_ORIGINAL_RETAINED', 'same_task_filename': 'SAME_TASK_OUTBOX_FILENAME_RETAINED',
                         'alias': 'REPARSE_PATH'}[name]
            hold(lambda: E.terminal_archive_outbox_scope({}), predicate)
    assert before == {str(p): sha(p.read_bytes()) for p in root.rglob('*') if p.is_file()}
    record('real_directory_' + name, original_files_unchanged=True)

for value in (None, '', './outbox', r'C:\explicit-outbox'):
    hold(lambda: E.terminal_archive_outbox_scope({'outbox_dir': value}), 'TERMINAL_ARCHIVE_SCOPE_REQUIRES_MISSING')
record('present_invalid_or_valid_key_not_missing', values_checked=4)


def integration(name, apply=False, terminal=True, failure=None):
    root, base, work = setup(name)
    path, leaves = map_paths(base, work)
    state = dict(schema_version='worker_active_task_state_v1', node_id='local-01', runtime_instance_id=E.GEN,
                 task={'task_id': E.TASK, 'claim_id': E.CLAIM, 'worker_generation': E.GEN}, task_id=E.TASK,
                 task_type='asset', phase='COMMITTING', updated_at='fixture', result_status='success',
                 result_record={'status': 'success', 'summary': 'OWNED_SYNTHETIC_ONLY', 'details': {}})
    raw = E.encode(state)
    path(E.STATE).write_bytes(raw)
    events = []
    config = E.encode({'node_id': 'local-01', 'work_dir': E.WORK})
    pointer = E.encode({'release_dir': r'C:\quant-fabric\releases\V1.1.23.193', 'source_hash': E.WORKER_SHA})
    real_read = E.pinned_read
    reads = {}
    def read(filename, maximum, expected=None):
        text = str(filename)
        reads[text] = reads.get(text, 0) + 1
        if text == E.CONFIG:
            data = config if failure != 'config_drift' or reads[text] == 1 else b'changed config fixture'
        elif text.endswith('active_worker_release.json'):
            data = pointer if failure != 'pointer_drift' or reads[text] == 1 else b'changed pointer fixture'
        elif text == E.PRESERVED:
            data = b'changed preserved fixture' if failure == 'preserved' else raw
        elif text.endswith('local_worker_client.py'):
            assert expected == E.WORKER_SHA
            return b'synthetic original source; unchanged details gate modeled separately'
        else:
            return real_read(filename, maximum, expected)
        if expected is not None:
            E.need(E.sha(data) == expected, 'PROOF_HASH_MISMATCH')
        return data
    @contextmanager
    def lock():
        events.append('locked')
        E.need(failure != 'lock', 'ORIGINAL_WORKER_INSTANCE_LOCK_BUSY')
        yield
        events.append('unlocked')
    class Model:
        renamed = False
        source_reads = 0
        @contextmanager
        def handle(self, value, **kw):
            yield value
        def facts(self, handle, directory=False):
            return dict(volume=1, file_id='owned-fixture-id', size=len(raw), created=1, written=1, changed=1)
        def final_path(self, handle):
            return E.ARCHIVE if handle == E.STATE and self.renamed else handle
        def bytes(self, handle, size):
            self.source_reads += 1
            return b'final source drift' if failure == 'source_drift' and self.source_reads >= 2 else raw
        def flush(self, handle):
            return failure != 'flush'
        def rename_no_replace(self, handle):
            assert not path(E.ARCHIVE).exists()
            events.append('rename')
            path(E.STATE).rename(path(E.ARCHIVE))
            self.renamed = True
    with patch.object(E, 'SIZE', len(raw)), patch.object(E, 'SHA', E.sha(raw)), patch.object(E, 'Path', path), \
         patch.object(E, 'instance_lock', lock), patch.object(E, 'pinned_read', read), \
         patch.object(E, 'details_match', lambda *args: events.append('details_gate_model')), \
         patch.object(E, 'immutable_receipt', lambda *args: events.append('receipt')):
        if failure:
            code = {'config_drift': 'PROOF_HASH_MISMATCH', 'pointer_drift': 'PROOF_HASH_MISMATCH', 'preserved': 'PROOF_HASH_MISMATCH',
                    'source_drift': 'LAST_SOURCE_CAS', 'lock': 'ORIGINAL_WORKER_INSTANCE_LOCK_BUSY', 'flush': 'SOURCE_FLUSH_UNPROVEN'}[failure]
            hold(lambda: E.execute(Model(), proof, release, apply, terminal), code)
            assert 'rename' not in events and path(E.STATE).read_bytes() == raw
        elif not terminal:
            hold(lambda: E.execute(Model(), proof, release, apply, terminal), 'ORIGINAL_CONFIG_OUTBOX_DIR_REQUIRED_NO_CWD_GUESS')
            assert 'rename' not in events
        else:
            result = E.execute(Model(), proof, release, apply, terminal)
            assert result['outbox_status'] == 'UNLOCATED_UNSETTLED_PRESERVED' and result['original_outbox_roots'] == []
            assert result['status'] == ('EXACT_TERMINAL_ORIGINAL_ARCHIVE_ONLY_OUTBOX_UNRESOLVED' if apply else 'QUALIFIED_EXACT_TERMINAL_ARCHIVE_ONLY_NO_MUTATION')
            if apply:
                assert events.count('rename') == 1 and events.count('receipt') == 2 and path(E.ARCHIVE).read_bytes() == raw
                hold(lambda: E.execute(Model(), proof, release, apply, terminal), 'ARCHIVE_ALREADY_EXISTS_NO_OVERWRITE')
                assert events.count('rename') == 1
            else:
                assert 'rename' not in events and 'receipt' not in events and path(E.STATE).read_bytes() == raw
    record(name, synthetic_OS_model=True, native_or_details_qualification=False, events=events)


integration('narrow_qualification_no_mutation')
integration('narrow_archive_one_move_and_repeat_refusal', apply=True)
integration('default_R3_missing_key_HOLD', terminal=False)
for failure in ('config_drift', 'pointer_drift', 'preserved', 'source_drift', 'lock', 'flush'):
    integration('preserved_guard_' + failure, apply=True, failure=failure)

for args, expected in (([], (False, False)), (['--archive-original'], (True, False)),
                       (['--qualify-terminal-original'], (False, True)), (['--archive-terminal-original'], (True, True))):
    calls = []
    def execute(*values):
        calls.append(values[-2:])
        return {'status': 'CLI_MODEL_ONLY'}
    with patch.object(sys, 'argv', ['executor', *args]), patch.object(E, 'Native', lambda: object()), \
         patch.object(E, 'execute', execute), redirect_stdout(io.StringIO()):
        assert E.main() == 0 and calls == [expected]
for args in (['--qualify-terminal-original', '--archive-terminal-original'], ['--archive-original', '--archive-terminal-original']):
    with patch.object(sys, 'argv', ['executor', *args]), redirect_stderr(io.StringIO()):
        try:
            E.main()
            raise AssertionError('mutually exclusive CLI accepted')
        except SystemExit as error:
            assert error.code == 2
record('CLI_default_strong_narrow_and_exclusive_routing', dispatches=4, invalid_pairs=2, Windows_instantiated=False)

for row in manifest['files']:
    data = (INPUT / row['path']).read_bytes()
    assert len(data) == row['bytes'] and sha(data) == row['sha256']
unchanged_names = [n.name for n in trees[0].body if isinstance(n, (ast.FunctionDef, ast.ClassDef)) and n.name not in {'execute', 'main'}]
result = dict(schema='terminal_archive_R4_independent_affected_results_v1', cases=rows, independent_groups=len(rows),
              frozen_members_verified=len(manifest['files']), R3_to_R4_delta_and_gzip_rebuilt_exactly=True,
              unchanged_definitions=unchanged_names, author_original11_reused_not_rerun=True, author_new9_log_reused=True,
              script_sha256=sha(new), manifest_sha256=sha(manifest_bytes),
              candidate_scan_bound='At most four sequential calls; each retains4096 entries/32MiB/10s. Not one shared10s budget.',
              production_Windows_Hub_QQ_Provider_calls=0, candidate_modified=False,
              scope='Source delta and owned local fixture/model results only, not native archive or restart qualification')
(ROOT / 'AFFECTED_RESULTS.json').write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
print(json.dumps({'independent_groups': len(rows), 'expected_outcomes': True, 'delta_rebuild_exact': True, 'frozen_files': len(manifest['files'])}))
