"""One release, immutable source, complete archive and native isolated restore."""
import datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import time

B = Path(__file__).resolve().parent
sys.path.insert(0, str(B))
from common import EXPECTED, FLOOR, HEADROOM, ROOT, admission, available, consumers, digest, inventory
from archive_index_check import check as check_index

NAME = sys.argv[1]
assert NAME in EXPECTED
SOURCE = ROOT / NAME
CASE = B / NAME
SCRATCH = CASE / 'scratch'
PYTHON = '/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11'
phase = 'entry'
started = time.monotonic()
last_guard = 0.0
minimum_free = available(B)
commands = []


def save(name, value):
    temporary = CASE / (name + '.tmp')
    temporary.write_text(json.dumps(value, indent=2) + '\n')
    os.replace(temporary, CASE / name)


def guard(force=False):
    global last_guard, minimum_free
    now = time.monotonic()
    if not force and now - last_guard < 1:
        return
    last_guard = now
    free = available(B)
    minimum_free = min(minimum_free, free)
    assert free > FLOOR, 'FREE_FLOOR'
    assert now - started < 3300, 'DEADLINE'
    archive = CASE / 'release.tar.gz'
    part = CASE / 'release.tar.gz.part'
    save('progress.json', {'phase': phase, 'seconds': round(now - started, 2),
                          'free_bytes': free, 'minimum_sampled_free': minimum_free,
                          'archive_bytes': archive.stat().st_size if archive.exists() else part.stat().st_size if part.exists() else 0})


def run(args, label, timeout=900, output=None):
    before = time.monotonic()
    with (CASE / (label + '.stderr.private')).open('xb') as error:
        with (CASE / (output or label + '.stdout.private')).open('xb') as stdout:
            child = subprocess.Popen(args, stdout=stdout, stderr=error, stdin=subprocess.DEVNULL,
                                     env=dict(os.environ, GIT_OPTIONAL_LOCKS='0', LC_ALL='C'))
            try:
                while child.poll() is None:
                    time.sleep(1); guard()
                    assert time.monotonic() - before < timeout, 'COMMAND_TIMEOUT'
                assert child.returncode == 0, 'COMMAND_FAILED_' + label
            finally:
                if child.poll() is None:
                    child.terminate()
                    try:
                        child.wait(5)
                    except subprocess.TimeoutExpired:
                        child.kill(); child.wait()
    commands.append({'label': label, 'exit': child.returncode, 'seconds': round(time.monotonic() - before, 2)})
    save('commands.json', commands)


def archive_create():
    args = ['tar', '--format=pax', '--acls', '--xattrs', '--numeric-owner', '--sparse',
            '-C', str(ROOT), '-cpf', '-', NAME]
    before = time.monotonic()
    with (CASE / 'archive-create.stderr.private').open('xb') as error:
        with (CASE / 'release.tar.gz.part').open('xb') as output:
            tar = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=error, stdin=subprocess.DEVNULL)
            gzip_process = subprocess.Popen(['gzip', '-1'], stdin=tar.stdout, stdout=output, stderr=error)
            tar.stdout.close()
            try:
                while tar.poll() is None or gzip_process.poll() is None:
                    time.sleep(1); guard()
                    assert time.monotonic() - before < 1200
                assert tar.returncode == gzip_process.returncode == 0, 'ARCHIVE_PIPELINE_FAILED'
                output.flush(); os.fsync(output.fileno())
            finally:
                for child in (tar, gzip_process):
                    if child.poll() is None:
                        child.terminate()
                        try:
                            child.wait(5)
                        except subprocess.TimeoutExpired:
                            child.kill(); child.wait()
    assert (CASE / 'archive-create.stderr.private').stat().st_size == 0, 'TAR_WARNING'
    commands.append({'label': 'archive-create', 'tar_exit': tar.returncode, 'gzip_exit': gzip_process.returncode,
                     'seconds': round(time.monotonic() - before, 2)})
    save('commands.json', commands)


def mount(*args):
    subprocess.run(['/usr/bin/mount', *args], check=True, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, timeout=15)


def main():
    global phase
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_AS, (1536 * 1024**2, 1536 * 1024**2))
    resource.setrlimit(resource.RLIMIT_CPU, (3000, 3100))
    assert os.readlink('/proc/self/ns/mnt') != sys.argv[2]
    assert os.readlink('/proc/self/ns/net') != sys.argv[3]
    mount('--make-rprivate', '/')
    mount('--bind', '/opt/quant-fabric', '/opt/quant-fabric')
    mount('-o', 'remount,bind,ro', '/opt/quant-fabric')
    mount('--bind', str(B), str(B))
    mount('-o', 'remount,bind,rw', str(B))
    assert os.statvfs(SOURCE).f_flag & os.ST_RDONLY
    source_id = [SOURCE.stat().st_dev, SOURCE.stat().st_ino]
    scope = json.loads((B / 'scope.json').read_text())
    phase = 'fresh-consumer-admission'
    proof = consumers(scope, NAME); save('consumers-before.json', proof)
    assert proof['clear'], 'SOURCE_HAS_CONSUMER_OR_UNKNOWN'
    meta = inventory(SOURCE, guard=guard)
    gate = admission(SOURCE, meta, B); save('admission.json', gate)
    assert gate['eligible'], 'WORST_CASE_CAPACITY'
    assert gate['free_inodes'] > meta['counters']['entries'] * 2 + 10000
    phase = 'source-content-before'
    original = inventory(SOURCE, content=True, guard=guard)
    with gzip.open(CASE / 'source-index.private.json.gz', 'xb', compresslevel=1) as stream:
        stream.write(json.dumps(original, sort_keys=True, separators=(',', ':')).encode())
    save('source-before.json', {k: v for k, v in original.items() if k != 'rows'})
    assert admission(SOURCE, original, B)['eligible'], 'CAPACITY_CHANGED_BEFORE_ARCHIVE'
    phase = 'archive-create'; guard(True)
    archive_create()
    archive = CASE / 'release.tar.gz.part'
    assert archive.stat().st_size <= original['counters']['gzip_upper_bytes']
    phase = 'archive-validate'
    run(['gzip', '-t', str(archive)], 'gzip-test')
    save('index-check.json', check_index(archive, NAME)); guard(True)
    run(['tar', '--acls', '--xattrs', '--compare', '-zf', str(archive), '-C', str(ROOT)], 'source-tar-compare')
    archive.rename(CASE / 'release.tar.gz')
    archive = CASE / 'release.tar.gz'; archive.chmod(0o400)
    archive_sha = digest(archive)
    save('archive.json', {'sha256': archive_sha, 'bytes': archive.stat().st_size,
                          'allocated_bytes': archive.stat().st_blocks * 512})
    phase = 'source-content-after-archive'
    after = inventory(SOURCE, content=True, guard=guard)
    save('source-after-archive.json', {k: v for k, v in after.items() if k != 'rows'})
    assert original['aggregate_sha256'] == after['aggregate_sha256']
    assert original['counters'] == after['counters']
    postproof = consumers(scope, NAME); save('consumers-after-archive.json', postproof)
    assert postproof['clear'] and postproof['history'] == proof['history']
    phase = 'restore-extract'
    assert available(B) - original['counters']['extraction_upper_bytes'] - HEADROOM > FLOOR
    SCRATCH.mkdir(mode=0o700)
    for name in ('restore', 'fixture-home', 'empty-home', 'tmp'):
        (SCRATCH / name).mkdir(mode=0o700)
    run(['tar', '--acls', '--xattrs', '--numeric-owner', '--same-owner', '--keep-old-files',
         '-xpf', str(archive), '-C', str(SCRATCH / 'restore')], 'restore-extract')
    phase = 'restore-byte-compare'
    run(['tar', '--acls', '--xattrs', '--compare', '-zf', str(archive),
         '-C', str(SCRATCH / 'restore')], 'restored-tar-compare')
    restored = inventory(SCRATCH / 'restore' / NAME, content=True, guard=guard)
    save('restored-content.json', {k: v for k, v in restored.items() if k != 'rows'})
    assert restored['aggregate_sha256'] == original['aggregate_sha256'], 'RESTORED_CONTENT_OR_METADATA_MISMATCH'
    phase = 'native-original-path-drill'
    run(['/usr/bin/unshare', '--mount', '--net', '--pid', '--fork', '--mount-proc', PYTHON,
         '-I', '-B', str(B / 'native_namespace.py'), NAME, os.readlink('/proc/self/ns/mnt'),
         os.readlink('/proc/self/ns/net')], 'native-drill', 180, 'native-drill.json')
    native = json.loads((CASE / 'native-drill.json').read_text())
    assert native['status'] == 'SYNTHETIC_RESTORED_RUNTIME_PASS' and native['sha'] == EXPECTED[NAME]
    assert [SOURCE.stat().st_dev, SOURCE.stat().st_ino] == source_id
    assert digest(archive) == archive_sha
    phase = 'source-final-proof'
    final = inventory(SOURCE, content=True, guard=guard)
    save('source-final.json', {k: v for k, v in final.items() if k != 'rows'})
    assert final['aggregate_sha256'] == original['aggregate_sha256'] and final['counters'] == original['counters']
    finalproof = consumers(scope, NAME); save('consumers-final.json', finalproof)
    assert finalproof['clear'] and finalproof['history'] == proof['history']
    archive_info = json.loads((CASE / 'archive.json').read_text())
    custody = {'status': 'BUILDER_VERIFIED_PENDING_MAIN_ACCEPTANCE', 'original_path': str(SOURCE),
        'source_commit': EXPECTED[NAME], 'archive_path': str(archive), **archive_info,
        'source_index_path': str(CASE / 'source-index.private.json.gz'),
        'source_index_sha256': digest(CASE / 'source-index.private.json.gz'),
        'source_tree_aggregate_sha256': original['aggregate_sha256'],
        'shared_python_keep': gate['python_realpath'],
        'symlink_dependencies': [r for r in original['rows'] if r['kind'] == 'symlink'],
        'external_link_inode_count': original['counters']['external_link_inodes'],
        'historical_consumers': proof['history'], 'historical_sources_unchanged': True,
        'original_path_restoration_mapping': {'archive_member_prefix': NAME,
            'future_restore_parent': str(ROOT), 'required_destination': str(SOURCE),
            'private_drill_bind': {'from': str(SCRATCH / 'restore' / NAME), 'to': str(SOURCE)},
            'future_host_restore_requires_separate_main_authorization': True},
        'original_install_retained': True, 'main_recovery_registry_adoption': 'PENDING',
        'historical_private_db_replayed': False, 'source_deletion_authorized': False}
    save('custody.json', custody)
    phase = 'pass-scratch-cleanup'; guard(True)
    free_before = available(B)
    scratch_bytes = int(subprocess.check_output(['du', '-sxB1', str(SCRATCH)], text=True).split()[0])
    assert SCRATCH.resolve() == CASE / 'scratch' and not SCRATCH.is_symlink()
    assert not os.path.ismount(SCRATCH / 'restore' / NAME)
    shutil.rmtree(SCRATCH)
    assert not SCRATCH.exists() and SOURCE.is_dir()
    free_after = available(B)
    phase = 'PASS_CLEANED'
    result = {'status': phase, 'at': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'name': NAME, 'source_sha': EXPECTED[NAME], 'archive': archive_info,
        'counters': original['counters'], 'source_before_after_final_hash': original['aggregate_sha256'],
        'restored_tree_same_hash': True, 'tar_source_and_restored_compare': True,
        'native': native, 'fresh_consumers_clear_before_after_final': True,
        'history_files': len(proof['history']), 'custody_sha256': digest(CASE / 'custody.json'),
        'source_index_sha256': digest(CASE / 'source-index.private.json.gz'),
        'source_inode_unchanged': True, 'source_original_retained': True,
        'scratch_removed': True, 'scratch_allocated_before_cleanup': scratch_bytes,
        'scratch_allocated_after_cleanup': 0, 'scratch_cleanup_observed_free_delta': free_after - free_before,
        'free_before_archive': gate['free_bytes'], 'free_after_completion': free_after,
        'minimum_sampled_free_bytes': minimum_free, 'free_floor_bytes': FLOOR,
        'net_observed_free_change': free_after - gate['free_bytes'],
        'free_delta_caveat': 'Concurrent live writers; retained archive cost is not reclamation',
        'old_install_reclaimed_bytes': 0, 'seconds': round(time.monotonic() - started, 2),
        'production_mutation': False, 'model_calls': False, 'secret_contents_emitted': False,
        'independent_acceptance': 'PENDING_MAIN', 'historical_registry_adoption': 'PENDING_MAIN'}
    save('result.json', result)
    guard(True)


if __name__ == '__main__':
    try:
        main()
    except BaseException as exc:
        save('failure.json', {'phase': phase, 'type': type(exc).__name__, 'scratch_retained': SCRATCH.exists(),
                              'source_deletion_attempted': False, 'minimum_sampled_free_bytes': minimum_free})
        raise SystemExit(1)
