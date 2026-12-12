"""Join one pinned TEST export to the matching host coarse receipt.

Run python -m tools.receive_fine_analysis --help in the offline repository_layout
view. For the source set, give absolute paths, the original PIT and
configuration hashes and the digest of the entire frozen coarse ledger.
Supply --funding-pages DIR with the source set to include the archived
<sha256>.json objects needed by MULTIPARENT_FUNDING_V1. Without that
directory the legacy overlay contains only the funding index.
Keep that snapshot for replays. Appending rows changes the input identity.
Use the request and selection from the receiver's independent queue snapshot,
and the SHA256 of a successfully completed export. The output is a data-only
overlay for a fresh isolated research copy, never a reservation or a release.
The publisher must still verify the report, market sources and local ledger.
"""
import argparse
import io
import json
import os
from pathlib import Path
import re
import tarfile
import tempfile

from producer import fine_analysis_bridge as bridge, freqai_research as research
from tools import run_research_block as blocks


def require(ok, reason):
    if not ok:
        raise ValueError('fine_receive_' + reason)


def check_contents(files, manifest, request_id, selection):
    terminal, name = manifest['terminal'], manifest['experiment']
    require(re.fullmatch('[0-9a-f]{64}', terminal) and re.fullmatch('coarse-panel-[0-9a-f]{64}', name), 'name')
    prefix = 'freeze/fine-analysis-requests/' + terminal
    request_path = prefix + '.json'
    req = json.loads(files[request_path])
    require(req['schema'] == 'qf.fine-analysis-request.v1' and req['terminal_record_id'] == terminal
            and req['experiment_id'] == name and req['selection_scope'] == 'DEVELOPMENT_FINE_ONLY'
            and research.digest({k: v for k, v in req.items() if k != 'request_id'})
            == req['request_id'] == request_id == manifest['request'], 'request')
    minimum = bridge.RESIDENT_MINIMUM_TRADES
    policy_path = f'{prefix}.{minimum}.selection'
    policy = json.loads(files[policy_path])
    require(research.digest(policy) == selection == manifest['selection']
            and policy['schema'] == 'qf.fine-analysis-selection-binding.v1'
            and policy['request_id'] == request_id and policy['terminal_record_id'] == terminal
            and policy['selection_policy']['schema'] == 'qf.fine-analysis-selection.v1'
            and policy['selection_policy']['minimum_trades'] == minimum
            and req['trades'] >= minimum and req['fee_multiplier'] == policy['selection_policy']['fee_multiplier'] == 2
            and req['economic_qualification'] == policy['selection_policy']['economic_qualification'] == 'NOT_GRANTED'
            and files[policy_path] == research._core_supply().canonical(policy) + b'\n', 'selection')

    packet_id = req['packet_sha256']
    book = f'freeze/coarse-books/{packet_id}/'
    run = f'records/{name}/native_history/'
    packet = json.loads(files[book + 'PACKET.json'])
    require(research.digest(files[book + 'PACKET.json']) == packet_id
            and packet['coarse_original_block'] == manifest['block']
            and packet['coarse_original_receipt'] == manifest['receipt'], 'packet')
    execution = json.loads(files[run + 'REQUEST.json'])
    bound = execution['binding']
    plan = execution['plan']
    plans = {p for p in files if p.startswith(book) and re.fullmatch(r'plan-[a-f0-9]{64}\.json', p[len(book):])}
    invocation = dict(argv=execution['argv'], input_binding=bound,
                      execution_config_sha256=bound['execution_config_sha256'])
    require(research._core_supply().digest(invocation) == req['invocation_binding']
            and bound['experiment_id'] == name and bound['coarse_replay']['packet_sha256'] == packet_id
            and research.digest(files[run + 'config.json']) == req['execution_config_sha256']
            == bound['execution_config_sha256']
            and any(plan['path'] == '/qf/runtime/' + p and research.digest(files[p]) == plan['sha256']
                    for p in plans), 'execution')
    data = set()
    require(bound['data_sha256'] and packet['path_members'], 'data')
    for key in bound['data_sha256'].keys() | packet['path_members'].keys():
        require(Path(key).name == key and key.endswith('.json'), 'data_name')
        path = book + 'futures/' + key
        require(path in files, 'missing_data')
        pin = research.digest(files[path])
        if key in bound['data_sha256']:
            require(pin == bound['data_sha256'][key], 'execution_data')
        if key in packet['path_members']:
            row = packet['path_members'][key]
            require(pin == row['sha256'] and len(files[path]) == row['bytes'], 'packet_data')
        data.add(path)
    results = run + 'user_data/backtest_results/'
    archives = {p for p in files if p.startswith(results)
                and re.fullmatch(r'backtest-result-[0-9_-]+\.zip', p[len(results):])}
    require(len(archives) == 1 and research.digest(files[next(iter(archives))]) == req['archive_sha256'], 'archive')
    required = {request_path, policy_path, book + 'PACKET.json', book + 'RECEIPT.json',
                'records/qfthin_research.jsonl', run + 'REQUEST.json', run + 'config.json',
                run + 'main.execution.json', run + 'main.stderr.txt', run + 'main.stdout.txt'}
    optional = {run + 'HOST_EXIT.json', results + 'observations.jsonl.gz'}
    require(required <= files.keys() <= required | optional | plans | data | archives, 'paths')
    return files[book + 'RECEIPT.json']


def join(export, coarse, *, sha256, request, selection):
    raw = export.read_bytes()
    require(research.digest(raw) == sha256, 'digest')
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:') as src:
        members = src.getmembers()
        require(members and members[-1].name == 'source-evidence.json', 'commit')
        require(len(set(src.getnames())) == len(members)
                and all(m.isfile() and not m.issparse() for m in members), 'members')
        evidence = src.extractfile(members[-1]).read()
        manifest = json.loads(evidence)
        require(evidence == json.dumps(manifest, sort_keys=True).encode(), 'manifest')
        pins = manifest['pins']
        require({m.name for m in members[:-1]} == {'runtime/' + p for p in pins}, 'inventory')
        files = {}
        for m in members[:-1]:
            relative = m.name[len('runtime/'):]
            data = src.extractfile(m).read()
            require(pins[relative] == [len(data), research.digest(data)], 'file')
            files[relative] = data
    del raw
    receipt = check_contents(files, manifest, request, selection)
    block = manifest['block']
    require(re.fullmatch('[0-9a-f]{64}', block), 'block')
    log = coarse / 'blocks.jsonl'
    journal = blocks.read_log_bytes(log)
    row = blocks.latest_of(blocks.decode_log(journal, log)).get(block)
    require(row and row['status'] == 'DONE' and blocks.receipt_name(row) == block + '.json'
            and row['receipt_sha256'] == manifest['receipt'] == research.digest(receipt)
            and json.loads(receipt)['block_id'] == block
            and blocks.bound_receipt_bytes(coarse, row) == receipt, 'receipt')
    overlay = {'runtime/' + p: b for p, b in files.items()}
    overlay['source-evidence.json'] = evidence
    overlay['runtime/freeze/fine-analysis-sources/coarse/blocks.jsonl'] = journal
    overlay['runtime/freeze/fine-analysis-sources/coarse/receipts/' + block + '.json'] = receipt
    return overlay


PREFIX = 'runtime/freeze/fine-analysis-sources/'


def checked_file(path, pin):
    require(path.resolve() == path and path.is_file() and not path.is_symlink(), 'source_path')
    raw = path.read_bytes()
    require(research.digest(raw) == pin, 'source_digest')
    return raw


def project_pit(packet, pit, manifest_sha256):
    """Relocate only the original hourly archives used by this packet."""
    raw = checked_file(pit / 'manifest.json', manifest_sha256)
    state = json.loads(raw)
    require(state['schema'] == 'QF_PIT_HISTORY_ACQUISITION_V1'
            and json.dumps(state, sort_keys=True, separators=(',', ':'), allow_nan=False).encode() + b'\n' == raw,
            'pit_manifest')
    lo, hi, pool = packet['data_start_ms'], packet['data_end_ms'], packet['pool']
    require(type(lo) is type(hi) is int and 0 <= lo < hi and lo % 3600000 == hi % 3600000 == 0
            and isinstance(pool, list) and len(pool) == len(set(pool)) == 30
            and all(re.fullmatch('[A-Z0-9]+USDT', s) for s in pool), 'pit_scope')
    covered = {symbol: [] for symbol in pool}
    sources = {}
    for task in state['tasks'].values():
        if task.get('kind') != 'klines' or task.get('state') != 'ACQUIRED' or task.get('symbol') not in covered:
            continue
        start, end = task['start_ms'], task['end_ms']
        if start >= hi or end <= lo:
            continue
        pin = task['originals']['archive']
        digest = pin['sha256']
        require(re.fullmatch('[0-9a-f]{64}', digest), 'archive_hash')
        path = pit / 'objects' / (digest + '.zip')
        require(pin['path'] == str(path), 'archive_path')
        raw = checked_file(path, digest)
        require(type(pin['bytes']) is int and len(raw) == pin['bytes'], 'archive_length')
        member = PREFIX + 'pit/objects/' + path.name
        require(member not in sources, 'duplicate_archive')
        sources[member] = raw
        pin['path'] = '/qf/' + member
        covered[task['symbol']].append((max(start, lo), min(end, hi)))
    for spans in covered.values():
        cursor = lo
        for start, end in sorted(spans):
            require(start == cursor and end > start, 'archive_coverage')
            cursor = end
        require(cursor == hi, 'archive_coverage')
    sources[PREFIX + 'pit/manifest.json'] = json.dumps(
        state, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
    return sources


def project_funding(pool, raw_index, directory):
    """Project the selected pool by digest. Host paths in the index are historical."""
    from producer import funding_source_lineage_v1 as lineage

    index = lineage._json(raw_index)
    pages = {}
    for symbol in pool:
        entries = index.get(symbol) if isinstance(index, dict) else None
        require(isinstance(entries, list) and entries, 'funding_entries')
        for entry in entries:
            require(isinstance(entry, dict) and isinstance(entry.get('sha256'), str)
                    and re.fullmatch('[0-9a-f]{64}', entry['sha256'])
                    and type(entry.get('bytes')) is int and 0 < entry['bytes'] <= 8_000_000,
                    'funding_pin')
            filename = entry['sha256'] + '.json'
            member = PREFIX + 'funding-pages/' + filename
            require(member not in pages, 'duplicate_funding_page')
            path = directory / filename
            require(path.resolve() == path and path.is_file()
                    and path.stat().st_size == entry['bytes'], 'funding_source')
            data = path.read_bytes()
            require(len(data) == entry['bytes'] and research.digest(data) == entry['sha256'],
                    'funding_bytes')
            pages[member] = data
    return pages


def add_sources(overlay, *, pit, pit_sha256, template, coarse_config, config_sha256, funding_index,
                blocks_sha256, funding_pages=None):
    from producer import expression_renderer_research_v1 as renderer
    require(research.digest(overlay[PREFIX + 'coarse/blocks.jsonl']) == blocks_sha256, 'coarse_snapshot')
    packet_raw, = (raw for key, raw in overlay.items() if key.endswith('/PACKET.json'))
    packet = json.loads(packet_raw)
    sources = project_pit(packet, pit, pit_sha256)
    sources[PREFIX + 'template.py'] = checked_file(template, renderer.TEMPLATE_SHA256)
    sources[PREFIX + 'coarse-config.json'] = checked_file(coarse_config, config_sha256)
    index = checked_file(funding_index, packet['exact_funding_index_sha256'])
    sources[PREFIX + 'funding-index.json'] = index
    if funding_pages is not None:
        sources.update(project_funding(packet['pool'], index, funding_pages))
    require(sources.keys().isdisjoint(overlay), 'duplicate_member')
    overlay.update(sources)


def receive(export, coarse, output, *, sources=None, **pins):
    overlay = join(export, coarse, **pins)
    if sources is not None:
        add_sources(overlay, **sources)
    # Publish only a complete archive. A second invocation cannot replace the first.
    with tempfile.NamedTemporaryFile(dir=output.parent) as temp:
        with tarfile.open(fileobj=temp, mode='w') as dest:
            for name, data in overlay.items():
                member = tarfile.TarInfo(name)
                member.size, member.mode = len(data), 0o600
                dest.addfile(member, io.BytesIO(data))
        temp.flush()
        os.fsync(temp.fileno())
        os.link(temp.name, output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('export', 'coarse', 'output'):
        parser.add_argument(arg, type=Path)
    for arg in ('sha256', 'request', 'selection'):
        parser.add_argument('--' + arg, required=True)
    group = parser.add_argument_group('TEST sources (provide all or none)')
    parser.add_argument('--funding-pages', type=Path, help='archived funding object directory, requires TEST sources')
    keys = ('pit', 'template', 'coarse_config', 'funding_index', 'pit_sha256', 'config_sha256', 'blocks_sha256')
    for key in keys:
        group.add_argument('--' + key.replace('_', '-'), type=str if key.endswith('sha256') else Path)
    args = vars(parser.parse_args())
    sources = {k: args.pop(k) for k in keys}
    pages = args.pop('funding_pages')
    if (pages is not None or any(sources.values())) and not all(sources.values()):
        parser.error('incomplete TEST source arguments')
    if pages is not None:
        sources['funding_pages'] = pages
    receive(**args, sources=sources if all(sources.values()) else None)
