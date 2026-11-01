"""Rebuild only the fixed R2 report closure; no deployment, sender or SDK calls.

The five R44 inputs and entry shim are EXTERNAL_PINNED_ORIGINAL dependencies.
They are physical captured sources, not expansions of runtime/hub's old snapshot.
The small addon is construction source and is never imported as a live service.
"""
from pathlib import Path
import argparse
import ast
import copy
import hashlib
import json
import os

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / 'docs/RELEASES/r55-current-report-r2.json'
ADDON = ROOT / 'tools/report_sources/r55_current_snapshot.Source.py'
HELPER = ROOT / 'executor/reporting_intake_v1.py'


def need(value, reason):
    if not value:
        raise ValueError(reason)


def pin(raw):
    return {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def compose_snapshot(snapshot, helper, addon):
    """Exact reviewed recipe. Pure bytes; fixed pins are checked by build()."""
    old = snapshot.decode(); capacity = helper.decode()
    lines = old.splitlines(True); tree = ast.parse(old)
    starts = [n.lineno for n in tree.body if isinstance(n, ast.Assign)
              and any(isinstance(t, ast.Name) and t.id == 'RI_SCHEMA' for t in n.targets)]
    ends = [n.end_lineno for n in tree.body if isinstance(n, ast.FunctionDef)
            and n.name == 'frontpage_research_operating_v1']
    need(len(starts) == len(ends) == 1 and starts[0] <= ends[0], 'EXACT_EMBEDDED_READER_BOUNDARY')
    need(capacity.count('RI_SCHEMA =') == 1, 'EXACT_CAPACITY_READER_BOUNDARY')
    capacity = capacity[capacity.index('RI_SCHEMA ='):]
    actor = 'RI_PRODUCER = "local-01-qfthin"'
    need(capacity.count(actor) == 1, 'EXACT_OLD_READER_ACTOR')
    capacity = capacity.replace(actor, 'RI_PRODUCER = "research-01"', 1)
    anchor = '        result.update(status="READ", reason=None, coverage_complete=True,\n'
    addition = '''        per_identity = {actor:{'accepted_total_as_of_observed':0,'window_first_received':0}for actor in producers}
        for actor,total,window_count in connection.execute("""SELECT producer,COUNT(*),
            COALESCE(SUM(qf_result_time(first_received_at)>=? AND qf_result_time(first_received_at)<?),0)
            FROM research_results_v1 WHERE """ + selected + " AND qf_result_time(first_received_at)<=? GROUP BY producer",
            (stamp(_ri_z(start)),stamp(_ri_z(end)),*producers,stamp(_ri_z(observed)))):
            per_identity[actor]={'accepted_total_as_of_observed':total,'window_first_received':window_count}
        if sum(row['accepted_total_as_of_observed']for row in per_identity.values()) != known_count:
            raise ValueError('CURRENT_PER_IDENTITY_COVERAGE')
        result['per_identity']=per_identity
'''
    need(capacity.count(anchor) == 1, 'EXACT_PER_IDENTITY_HOOK')
    capacity = capacity.replace(anchor, addition + anchor, 1)
    addon = addon.decode()
    old_identity = "'per_identity':receipts.get('per_identity',{}),"
    need(addon.count(old_identity) == 1, 'EXACT_MISSING_CAPACITY_GUARD')
    addon = addon.replace(old_identity, "'per_identity':receipts.get('per_identity',{})if capacity is not None else{},", 1)
    new = ''.join(lines[:starts[0]-1]) + capacity + '\n\n' + addon + '\n\n' + ''.join(lines[ends[0]:])
    oldread = "    nodes, node_source = witnessed(_read_projection, root, '14_ledgers/latest_node_state.json', observed)"
    newread = "    nodes, node_source = {}, {'status':UNKNOWN,'reason':'RETIRED_WINDOWS_CURRENT_SOURCE_NOT_READ','source_observed_at':iso(observed),'current_worker_claim':False}"
    need(new.count(oldread) == 1, 'EXACT_RETIRED_CURRENT_SOURCE')
    new = new.replace(oldread, newread, 1)
    tail = "    result['source_identity'] = digest(result['source_watermarks'])\n    return result\n"
    hook = """    result['current_state'].pop('r8_instant',None)
    result['current_state']['workers']=[]
    result['current_state']['current_mini_hub_v1']=result['research_operating_v1']['current_mini_hub_v1']
    result['source_watermarks']['current_mini_hub_v1']={'status':'OBSERVED_READ_ONLY','observed_at':result['source_observed_at'],'sha256':digest(result['current_state']['current_mini_hub_v1'])}
"""
    need(new.count(tail) == 1, 'EXACT_CURRENT_PROJECTION_HOOK')
    new = new.replace(tail, hook + tail, 1)
    compile(new, 'reporting_snapshot.py', 'exec')
    return new.encode()


def build(captured, helper, addon, shim, manifest):
    need(set(captured) == set(manifest['external_five']), 'COMPLETE_EXTERNAL_FIVE_REQUIRED')
    need({n: pin(b) for n, b in captured.items()} == manifest['external_five'], 'EXTERNAL_FIVE_PIN')
    need(pin(helper) == manifest['git_inputs']['capacity_reader']['pin'], 'CAPACITY_READER_PIN')
    need(pin(addon) == manifest['git_inputs']['addon']['pin'], 'ADDON_PIN')
    need(pin(shim) == manifest['external_entry_shim'], 'ENTRY_SHIM_PIN')
    snapshot = compose_snapshot(captured['reporting_snapshot.py'], helper, addon)
    need(pin(snapshot) == manifest['outputs']['snapshot'], 'FIXED_SNAPSHOT_OUTPUT_PIN')
    tree = ast.parse(shim); constants = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            if n.targets[0].id in ('_SPEC_ID', '_SPEC'):
                need(n.targets[0].id not in constants, 'ENTRY_DUPLICATE_SPEC_CONSTANT')
                constants[n.targets[0].id] = ast.literal_eval(n.value)
    need(set(constants) == {'_SPEC_ID', '_SPEC'}, 'ENTRY_SPEC_CONSTANTS')
    spec = constants['_SPEC']
    need(pin(encoded(spec))['sha256'] == constants['_SPEC_ID'] == manifest['external_spec_id'], 'EXTERNAL_SPEC_BINDING')
    expected = {n: {'sha256': p['sha256'], 'size_bytes': p['bytes']} for n, p in manifest['external_five'].items()}
    need(spec['new'] == expected, 'EXTERNAL_SPEC_FIVE_BINDING')
    spec['old'] = copy.deepcopy(spec['new'])
    spec['new']['reporting_snapshot.py'] = {'size_bytes': len(snapshot), 'sha256': pin(snapshot)['sha256']}
    spec_raw = encoded(spec); spec_id = pin(spec_raw)['sha256']
    need(spec_id == manifest['outputs']['spec']['sha256'], 'FIXED_SPEC_OUTPUT_PIN')
    lines = shim.decode().splitlines(True)
    need(lines[0].startswith('_SPEC_ID = ') and lines[1].startswith('_SPEC = '), 'EXACT_ENTRY_CONSTANT_LOCATION')
    lines[:2] = ['_SPEC_ID = ' + repr(spec_id) + '\n', '_SPEC = ' + repr(spec) + '\n']
    entry = ''.join(lines).encode(); compile(entry, 'operating_report.py', 'exec')
    active = encoded({'generation': 'new', 'schema': 'quant-fabric/report-closure-pointer/1', 'spec_id': spec_id})
    for raw, key in ((entry, 'entry'), (spec_raw, 'spec'), (active, 'active')):
        need(pin(raw) == manifest['outputs'][key], 'FIXED_' + key.upper() + '_OUTPUT_PIN')
    result = {'entry/operating_report.py': entry, 'SPEC.json': spec_raw, 'ACTIVE.json': active}
    for name, raw in captured.items():
        result['generations/old/' + name] = raw
        result['generations/new/' + name] = snapshot if name == 'reporting_snapshot.py' else raw
    return result


def physical_read(path):
    path = Path(path).absolute()
    need(path.resolve(strict=True) == path and path.is_file() and not path.is_symlink(), 'PHYSICAL_INPUT_REQUIRED')
    return path.read_bytes()


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--captured', required=True, type=Path)
    ap.add_argument('--entry-shim', required=True, type=Path)
    ap.add_argument('--out', required=True, type=Path)
    args = ap.parse_args(argv)
    manifest = json.loads(physical_read(MANIFEST))
    captured = {n: physical_read(args.captured / n) for n in manifest['external_five']}
    result = build(captured, physical_read(HELPER), physical_read(ADDON), physical_read(args.entry_shim), manifest)
    receipt = {'schema': 'qf.current-report-fixed-build.v1', 'external_dependency_state': 'EXTERNAL_PINNED_ORIGINAL',
        'external_five': manifest['external_five'], 'outputs': {n: pin(b) for n, b in result.items()},
        'provider_sender_job_unchanged': True, 'Root_service_or_sender_calls': 0,
        'field_adoption_or_natural_daily': 'NOT_CLAIMED'}
    result['BUILD_RECEIPT.json'] = encoded(receipt)
    output = args.out.absolute()
    need(output.parent.resolve(strict=True) == output.parent and not output.exists(), 'NEW_PHYSICAL_OUTPUT_REQUIRED')
    output.mkdir(mode=0o700)
    for name, raw in result.items():
        path = output / name; path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(raw); stream.flush(); os.fsync(stream.fileno())
    return receipt


if __name__ == '__main__':
    print(json.dumps(main(), sort_keys=True))
