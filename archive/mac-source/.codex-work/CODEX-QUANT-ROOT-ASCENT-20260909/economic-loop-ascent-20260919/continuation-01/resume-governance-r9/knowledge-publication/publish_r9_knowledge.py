"""Prepare an R9 successor for the existing knowledge consumer; publish only explicitly."""
import argparse
import copy
import importlib.util
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
DESTINATION = 'knowledge-closure-20260920-continuation01-governed-r9'
C_REL = Path('04_reports') / MISSION / 'economic-loop-ascent-20260919/continuation-01'
KP_REL = Path('resume-governance-r9/knowledge-publication')
REMOTE_C = Path('/opt/quant-fabric') / C_REL
MAPPING = {'source_record': 'source-reference.json', 'coordination': 'coordination.json'}
PENDING = {name: 'PENDING_CURRENT_REVISION_READBACK' for name in ('source', 'hub', 'google', 'mac')}
HERE = Path(__file__).resolve().parent


def require(condition, reason):
    if not condition:
        raise ValueError('r9_knowledge:' + reason)


def module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


def parsed(raw):
    def pairs(rows):
        result = {}
        for key, value in rows:
            require(key not in result, 'duplicate_json_key')
            result[key] = value
        return result
    return json.loads(raw, object_pairs_hook=pairs,
                      parse_constant=lambda value: require(False, 'nonfinite_json'))


def load(path):
    return parsed(path.read_bytes())


def reference(path, raw, io):
    return {'path': str(path), 'sha256': io.sha(raw), 'bytes': len(raw)}


def verify_references(c, references, io):
    require(isinstance(references, dict) and {'authority', 'delivery'} <= references.keys(),
            'authority_delivery_references_required')
    for name, ref in references.items():
        require(re.fullmatch('[A-Za-z0-9_-]{1,64}', name) is not None, 'reference_name')
        require(isinstance(ref, dict) and set(ref) == {'path', 'sha256'}, 'reference_fields')
        path = Path(ref['path'])
        require(not path.is_absolute() and '..' not in path.parts, 'relative_reference_path')
        require(re.fullmatch('[0-9a-f]{64}', ref['sha256']) is not None, 'reference_hash')
        io.checked(c, ref)


def records(closeout, references, remote_c, remote_bundle, inputs, io, facts):
    require(closeout.get('mission') == MISSION, 'mission')
    require(closeout.get('whole_mission_complete', False) is False, 'not_whole_mission_closeout')
    stamp = facts.timevalue(closeout.get('at'))
    require(stamp is not None, 'closeout_at_required')
    coordination = {
        'schema': 'qf_coordination_v1', 'mission': MISSION, 'at': closeout['at'],
        'state': closeout['state'], 'corrected_reconciliation': closeout['actual_changes'],
        'preferred_successor': closeout['next_receiver_and_action'],
        'economic_result': closeout['economic_result'],
        'acceptance_reference': closeout['acceptance_reference'],
        'necessary_owner_decision': closeout['necessary_owner_decision'],
        'whole_mission_complete': False, 'readbacks': PENDING,
        'knowledge_proof': 'Attributed source only; each current-revision destination readback is pending.'}
    for key in facts.COORDINATION_FIELDS:
        if key not in coordination and key in closeout:
            coordination[key] = closeout[key]
    view = facts.coordination_view(coordination, {'path': 'offline', 'sha256': '0' * 64}, stamp)
    require(view['status'] == 'HASH_BOUND_ATTRIBUTED_CLAIMS', 'coordination_field_contract')
    bound = {name: {'path': str(remote_c / ref['path']), 'sha256': ref['sha256']}
             for name, ref in references.items()}
    source = {'at': closeout['at'], 'mission': MISSION,
              'authority': bound['authority'], 'delivery': bound['delivery'],
              'references': bound,
              'closeout': reference(remote_bundle / 'closeout.json', inputs['closeout.json'], io),
              'reference_manifest': reference(remote_bundle / 'references.json', inputs['references.json'], io),
              'old_history_preserved': True, 'readbacks': PENDING}
    return {'source-reference.json': io.encoded(source), 'coordination.json': io.encoded(coordination)}


def prepare(c, closeout_path, references_path, io, facts, *, remote_c=REMOTE_C):
    # All input bytes are copied into a content-addressed, immutable local bundle.
    c = c.resolve()
    closeout_path.resolve().relative_to(c / 'resume-governance-r9')
    references_path.resolve().relative_to(c)
    inputs = {'closeout.json': closeout_path.read_bytes(), 'references.json': references_path.read_bytes(),
              'publish_r9_knowledge.py': Path(__file__).read_bytes()}
    closeout, references = parsed(inputs['closeout.json']), parsed(inputs['references.json'])
    verify_references(c, references, io)
    bundle = c / KP_REL / 'prepared' / io.sha(io.encoded({k: io.sha(v) for k, v in inputs.items()}))
    remote_bundle = remote_c / bundle.relative_to(c)
    inputs.update(records(closeout, references, remote_c, remote_bundle, inputs, io, facts))
    manifest = {'mission': MISSION, 'destination': DESTINATION,
                'files': {name: io.sha(raw) for name, raw in inputs.items()}}
    for name, raw in inputs.items():
        io.frozen(bundle / name, raw)
    io.frozen(bundle / 'manifest.json', io.encoded(manifest))
    return bundle


def verify_bundle(c, bundle, io, facts):
    require(bundle.resolve().parent == (c / KP_REL / 'prepared').resolve(), 'bundle_scope')
    manifest = load(bundle / 'manifest.json')
    names = {'closeout.json', 'references.json', 'publish_r9_knowledge.py', *MAPPING.values()}
    require(manifest.get('mission') == MISSION and manifest.get('destination') == DESTINATION
            and set(manifest['files']) == names, 'manifest_scope')
    inputs = {name: io.checked(bundle, {'path': name, 'sha256': digest}).read_bytes()
              for name, digest in manifest['files'].items()}
    closeout, references = parsed(inputs['closeout.json']), parsed(inputs['references.json'])
    verify_references(c, references, io)
    expected = records(closeout, references, c, bundle, inputs, io, facts)
    require(all(inputs[name] == raw for name, raw in expected.items()), 'record_binding')
    return closeout, inputs


def commit(root, bundle, io, facts, *, now=None):
    """Existing lock + CAS only. Existing destination always requires reconciliation."""
    root = root.resolve()
    c = root / C_REL
    closeout, inputs = verify_bundle(c, bundle, io, facts)
    now = now or datetime.now(timezone.utc)
    d = root / '04_reports' / MISSION
    index, dest = d / 'knowledge/delivery-checkpoint.json', d / DESTINATION
    with io.lock(d / 'knowledge/runtime/delivery-checkpoint.lock'):
        require(not dest.exists() and not dest.is_symlink(), 'destination_exists_reconcile')
        before = index.read_bytes()
        old = parsed(before)
        old_roles = [e['role'] for e in old['entries']]
        require(len(old_roles) == len(set(old_roles)), 'duplicate_old_role')
        entries = [copy.deepcopy(e) for e in old['entries'] if e['role'] not in MAPPING]
        entries += [{'role': role, 'path': str(Path(DESTINATION) / name),
                     'sha256': io.sha(inputs[name]), 'recorded_at': closeout['at']}
                    for role, name in MAPPING.items()]
        require(set(old) == {'schema', 'mission', 'entries'} and old['mission'] == MISSION
                and old['schema'] == 'mission-knowledge-index/v1', 'old_index_scope')
        after = io.encoded(dict(old, entries=entries))

        def reader(path, limit):
            raw = after if path == index else inputs[path.name] if path.parent == dest else path.read_bytes()
            require(len(raw) <= limit, 'reader_limit')
            return raw

        coordination = {}
        checked = facts.knowledge_records(root, reader, {}, coordination, now)
        require(checked['status'] == 'EXPLICIT_REFERENCES'
                and all(e['status'] == 'HASH_BOUND_RECORD_NOT_LIVE_PROBE' for e in checked['records']),
                'knowledge_records_contract')
        require(coordination['status'] == 'HASH_BOUND_ATTRIBUTED_CLAIMS', 'coordination_contract')
        # Validate before writing; never replace existing closure records.
        dest.mkdir()
        io.frozen(dest / 'delivery-checkpoint.preimage.json', before)
        for name in MAPPING.values():
            io.frozen(dest / name, inputs[name])
        io.replace_checked(index, before, after)
        receipt = {'at': now.isoformat(), 'status': 'EXISTING_KNOWLEDGE_INDEX_UPDATED',
                   'mission': MISSION, 'destination': str(dest), 'index': str(index),
                   'before_sha256': io.sha(before), 'after_sha256': io.sha(after),
                   'records': entries, 'old_records_preserved': True,
                   'readbacks': PENDING, 'new_publisher': False, 'new_scheduler': False,
                   'independent_acceptance': False, 'google_connector_write': False,
                   'runtime_sources': {name: io.sha(Path(mod.__file__).read_bytes())
                                       for name, mod in [('program_activation', io), ('mission_live_facts', facts)]}}
        io.frozen(dest / 'receipt.json', io.encoded(receipt))
        return receipt


def publish(c, bundle, context, io):
    require(context.B.resolve() == c.resolve() and Path(context.REMOTE) == REMOTE_C, 'context_scope')
    paths = sorted(bundle.iterdir())
    require({p.name for p in paths} == {'manifest.json', 'closeout.json', 'references.json',
            'publish_r9_knowledge.py', *MAPPING.values()}, 'bundle_file_set')
    # Staging preserves identical existing bytes and refuses conflicting files.
    stage = context.stage_files(paths)
    io.frozen(bundle.parent.parent / ('stage-' + bundle.name + '.json'), io.encoded(stage))
    remote = REMOTE_C / bundle.relative_to(c)
    code = 'BUNDLE=' + repr(str(remote)) + '\nHELPER_SHA=' + repr(io.sha((bundle / 'publish_r9_knowledge.py').read_bytes())) + '\n' + r'''
import hashlib, importlib.util, json, sys
from pathlib import Path
sys.dont_write_bytecode=True
R=Path('/opt/quant-fabric'); bundle=Path(BUNDLE)
p=bundle/'publish_r9_knowledge.py'
if hashlib.sha256(p.read_bytes()).hexdigest()!=HELPER_SHA: raise ValueError('staged_helper_hash')
s=importlib.util.spec_from_file_location('r9_knowledge',p); h=importlib.util.module_from_spec(s);s.loader.exec_module(h)
io=h.module(R/h.C_REL.parent/'program_activation.py','r9_io')
facts=h.module(R/'10_scripts/mission_live_facts.py','r9_facts')
print(json.dumps(h.commit(R,bundle,io,facts)))
'''
    receipt = context.run(code, 60)
    io.frozen(bundle.parent.parent / ('publication-' + bundle.name + '.json'), io.encoded(receipt))
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--closeout', type=Path, required=True)
    parser.add_argument('--references', type=Path, required=True)
    parser.add_argument('--publish', action='store_true', help='Explicit Main action; uses existing context transport.')
    args = parser.parse_args()
    sys.dont_write_bytecode = True
    c = HERE.parents[1]
    io = module(c.parent / 'program_activation.py', 'r9_io')
    facts = module(c / 'operations/candidate/10_scripts/mission_live_facts.py', 'r9_facts')
    bundle = prepare(c, args.closeout, args.references, io, facts)
    result = {'status': 'LOCAL_PREPARED_NOT_PUBLISHED', 'bundle': str(bundle),
              'readbacks': PENDING, 'independent_acceptance': False}
    if args.publish:
        context = module(c / 'context.py', 'r9_context')
        result = publish(c, bundle, context, io)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
