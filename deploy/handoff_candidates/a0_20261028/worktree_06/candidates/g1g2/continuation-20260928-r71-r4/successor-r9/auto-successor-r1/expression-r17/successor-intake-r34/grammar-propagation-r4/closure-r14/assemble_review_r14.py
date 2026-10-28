"""Derive a new frozen review without editing any old target or authority."""
import json
from pathlib import Path
import scoped_review_r14_v2 as Q


def main():
    g, _, _, _ = Q.helpers()
    resource = g.decode(g.raw(Q.RESOURCE))
    old_path = Q.OLD / 'qualification-r2/manifest.json'
    prior = g.decode(g.checked(Q.ROOT, resource['historical_qualification']['manifest']))
    terminal = Q.HERE.parent / 'receiver-terminal-r14/retire_epoch_r14.py'
    scope = dict(prior['receiver_terminal_r13'])
    scope.update(schema_version='receiver_terminal_r14_v1', candidate=g.reference(Q.ROOT, terminal),
                 qualified_resource_revision=g.reference(Q.ROOT, Q.RESOURCE),
                 qualified_native_intent=dict(path=str(Q.intent('qualification').relative_to(Q.ROOT)),
                     unit='qf-native-' + Q.purpose('qualification')['run_id']),
                 historical_qualification=resource['historical_qualification'])
    manifest = dict(prior)
    manifest.pop('receiver_terminal_r13')
    manifest.update(manifest_id='closure-r14-phase-legal-terminal-qualification-v1',
                    scoped_review_resource=resource,
                    scoped_review_resource_reference=g.reference(Q.ROOT, Q.RESOURCE),
                    historical_qualification=resource['historical_qualification'],
                    receiver_terminal_r14=scope,
                    candidate_sources={'receiver_terminal_r14': g.reference(Q.ROOT, terminal)},
                    current_deployment_state='CANDIDATE_NOT_DEPLOYED',
                    phase_model=dict(pre_review='INPUTS_CURRENT_RESOURCE_TESTS_HISTORY',
                                     post_native='CAPTURE_SIGNATURE_REGISTRY_CONSUMPTION',
                                     deployment='QUALIFIED_NATIVE_CHAIN_AND_EXACT_CAS'))
    paths = [Q.ROOT / row['path'] for row in prior['files']]
    paths += [old_path, Q.RESOURCE, Q.PREPARED_V1, Q.HERE / 'scoped_review_r14.py', Q.HERE / 'OWNER_RECEIVED.txt',
              Q.HERE / 'OPERATING_PROFILE_SOP-2.16.md', terminal,
              Path(__file__).resolve(), Q.HERE / 'scoped_review_r14_v2.py',
              Q.HERE / 'consume_review_r14.py', Q.HERE / 'request.txt']
    paths += [Q.ROOT / ref['path'] for ref in resource['historical_qualification'].values()]
    paths += list(Q.HERE.glob('test_*.py'))
    paths += list(terminal.parent.glob('test_*.py'))
    paths += list(Q.HERE.glob('raw-tests*.txt'))
    paths += list(Q.HERE.glob('independent-technical-review*.json'))
    rows = {}
    for path in paths:
        ref = g.reference(Q.ROOT, path)
        row = dict(ref, bytes=len(g.checked(Q.ROOT, ref)))
        Q.require(row['path'] not in rows or rows[row['path']] == row, 'duplicate_ref_conflict')
        rows[row['path']] = row
    Q.require(len(rows) <= 96, 'bounded_scope')
    manifest['files'] = list(rows.values())
    target = Q.ROOT / Q.purpose('qualification')['target_path']
    target.parent.mkdir(mode=0o700, exist_ok=True)
    g.freeze(target, manifest)
    print(json.dumps(g.reference(Q.ROOT, target)))


if __name__ == '__main__':
    main()
