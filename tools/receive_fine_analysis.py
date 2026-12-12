"""Join one pinned TEST export to the matching host coarse receipt.

Run python -m tools.receive_fine_analysis --help on the offline host.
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


def receive(export, coarse, output, **pins):
    overlay = join(export, coarse, **pins)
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
    receive(**vars(parser.parse_args()))
