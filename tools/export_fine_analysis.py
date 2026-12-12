"""Stream one signed TEST owner's research evidence to a local offline copy.

Run with python -I -B - on the TEST node, stdout redirected to a private file.
Require exit 0 and the final source-evidence.json. The isolated consumer must
still verify the original report, journal and selection before reserving. This
reader neither claims a request nor copies credentials or creates a writer.
"""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import tarfile

ROOT = Path('/qf/runtime')
if __name__ == '__main__':
    sys.path[:0] = [str(ROOT / d) for d in ('', 'producer', 'runner', 'tools')]

from producer import closed_jobs_v1, fine_analysis_bridge as bridge, freqai_research as research


def require(ok, reason):
    if not ok:
        raise ValueError('fine_export_' + reason)


def signature(path):
    s = path.lstat()
    require(path.resolve() == path and stat.S_ISREG(s.st_mode) and s.st_nlink == 1, 'path')
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def read(path, limit=16_000_000):
    signature(path)
    return bridge._small_regular_file(path, limit)


def selected(root, state):
    # A reservation intent precedes the job row. Leave the shared slot to recovery
    # until this ledger has a terminal state, even for a different request.
    ledger = closed_jobs_v1.load(root, state)
    if ledger.get('native_test', {}).get('fine_analysis', {}).get('reservation_intent') is not None:
        return None
    seen = set()
    for job in ledger['supply']['jobs']:
        if job.get('stage') != 'FINE_ANALYSIS':
            continue
        if job.get('status') not in ('FINE_ANALYSIS_FAILED', 'FINE_ANALYSIS_RESULT_READY', 'FINE_ANALYSIS_CANCELLED'):
            return None
        seen.add(job['analysis_request_id'])
    directory = root / 'freeze/fine-analysis-requests'
    require(directory.resolve() == directory and directory.is_dir(), 'requests')
    for path in sorted(directory.glob('*.json')):
        request = json.loads(read(path, 50_000))
        if request.get('selection_scope') != 'DEVELOPMENT_FINE_ONLY' or request['request_id'] in seen:
            continue
        body = {k: v for k, v in request.items() if k != 'request_id'}
        require(path.stem == request['terminal_record_id'] and body['schema'] == 'qf.fine-analysis-request.v1'
                and research.digest(body) == request['request_id'], 'request')
        minimum = bridge.RESIDENT_MINIMUM_TRADES
        selection = bridge.require_request_selection(root, request, minimum_trades=minimum)
        return request, selection, path, path.with_suffix(f'.{minimum}.selection')
    return None


def originals(root, request):
    experiment, packet_id = request['experiment_id'], request['packet_sha256']
    require(re.fullmatch('coarse-panel-[a-f0-9]{64}', experiment)
            and re.fullmatch('[a-f0-9]{64}', packet_id), 'identity')
    book = root / 'freeze/coarse-books' / packet_id
    run = root / 'records' / experiment / 'native_history'
    raw = read(book / 'PACKET.json')
    require(hashlib.sha256(raw).hexdigest() == packet_id, 'packet')
    packet = json.loads(raw)
    execution = json.loads(read(run / 'REQUEST.json'))
    bound = execution['binding']
    require(bound['experiment_id'] == experiment and bound['coarse_replay']['packet_sha256'] == packet_id
            and bound['execution_config_sha256'] == request['execution_config_sha256']
            == hashlib.sha256(read(run / 'config.json')).hexdigest(), 'execution')
    invocation = dict(argv=execution['argv'], input_binding=bound,
                      execution_config_sha256=bound['execution_config_sha256'])
    require(research._core_supply(root).digest(invocation) == request['invocation_binding'], 'invocation')
    files = [book / 'PACKET.json', book / 'RECEIPT.json']
    require(hashlib.sha256(read(files[1])).hexdigest() == packet['coarse_original_receipt'], 'receipt')
    # Include every plan in this book. Cross-recipe checks use other registrations too.
    for path in sorted(book.glob('plan-*.json')):
        require(re.fullmatch(r'plan-[a-f0-9]{64}\.json', path.name), 'plan')
        files.append(path)
    plan = execution['plan']
    require(Path(plan['path']) in files[2:] and hashlib.sha256(read(Path(plan['path']))).hexdigest()
            == plan['sha256'], 'plan_binding')
    # Packet data and the actual backtest inputs differ (notably 8h funding).
    members, executed = packet['path_members'], bound['data_sha256']
    require(isinstance(members, dict) and members and isinstance(executed, dict) and executed, 'inputs')
    for name in sorted(members.keys() | executed.keys()):
        require(Path(name).name == name and name.endswith('.json'), 'member')
        path = book / 'futures' / name
        data = read(path)
        pin = hashlib.sha256(data).hexdigest()
        if name in members:
            require(len(data) == members[name]['bytes'] and pin == members[name]['sha256'], 'packet_data')
        if name in executed:
            require(pin == executed[name], 'execution_data')
        files.append(path)
    for name in ('REQUEST.json', 'main.execution.json', 'config.json', 'HOST_EXIT.json',
                 'main.stderr.txt', 'main.stdout.txt'):
        if name != 'HOST_EXIT.json' or os.path.lexists(run / name):
            files.append(run / name)
    results = run / 'user_data/backtest_results'
    archives = []
    for path in sorted(results.iterdir()):
        if re.fullmatch(r'backtest-result-[0-9_-]+\.zip', path.name):
            archives.append(path)
        elif path.name == 'observations.jsonl.gz':
            files.append(path)
    require(len(archives) == 1 and hashlib.sha256(read(archives[0])).hexdigest()
            == request['archive_sha256'], 'archive')
    return files + archives, packet


def add(out, name, raw):
    info = tarfile.TarInfo(name)
    info.size, info.mode = len(raw), 0o600
    out.addfile(info, io.BytesIO(raw))


def export(root, stream):
    state, journal = root / 'state/continuation.json', root / 'records/qfthin_research.jsonl'
    bounds = signature(state), signature(journal)
    item = selected(root, read(state, closed_jobs_v1.MAX_FILE))
    if item is None:
        return None
    request, selection, path, policy = item
    files, packet = originals(root, request)
    paths = [path, policy, *files]
    before = {p: signature(p) for p in paths}
    pins = {}
    with tarfile.open(fileobj=stream, mode='w|') as out:
        for p in paths:
            relative = str(p.relative_to(root))
            data = bridge._small_regular_file(p, 16_000_000, empty=p.name.startswith('main.std'))
            pins[relative] = [len(data), hashlib.sha256(data).hexdigest()]
            add(out, 'runtime/' + relative, data)
        # A four-row slice hides competing registrations. Stream the entire journal once.
        info = tarfile.TarInfo('runtime/records/qfthin_research.jsonl')
        info.size, info.mode = bounds[1][2], 0o600
        digest = hashlib.sha256()
        with journal.open('rb') as source:
            class HashingReader:
                def read(self, size):
                    chunk = source.read(size)
                    digest.update(chunk)
                    return chunk

            out.addfile(info, HashingReader())
        pins['records/qfthin_research.jsonl'] = [info.size, digest.hexdigest()]
        require(before == {p: signature(p) for p in paths} and bounds == (signature(state), signature(journal))
                and item == selected(root, read(state, closed_jobs_v1.MAX_FILE)), 'changed')
        manifest = dict(request=request['request_id'], selection=selection, experiment=request['experiment_id'],
                        terminal=request['terminal_record_id'], block=packet['coarse_original_block'],
                        receipt=packet['coarse_original_receipt'], pins=pins)
        add(out, 'source-evidence.json', json.dumps(manifest, sort_keys=True).encode())
    return manifest


if __name__ == '__main__':
    require(os.environ.get('QF_NATIVE_TEST_RESIDENT') == os.environ.get('QF_LOCAL_RESEARCH_ONLY') == '1'
            and not sys.stdout.isatty(), 'test_only')
    os.nice(15)
    if export(ROOT, sys.stdout.buffer) is None:
        sys.exit('no selected development request')
