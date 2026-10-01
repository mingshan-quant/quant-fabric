"""Render-only explicit bindings; prints JSON, never installs or edits Root."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / 'candidate'))
import receiver_identity17 as I


def encoded(value):
    return (json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()


def config_delta(existing, binding, artifacts):
    """No new caps, time window, event allowance, native budget or policy mutation."""
    value = copy.deepcopy(existing)
    release = dict(path=str(I.HERE/'receiver-expression-binding.json'),
                   sha256=hashlib.sha256(encoded(binding)).hexdigest())
    value.update(release=release,runner=artifacts['receiver_entry17.py'],
        intake_helper=artifacts['prepare_native_intake17.py'],
        qualification_adapter=artifacts['qualification_adapter17.py'],
        engineering_manifest=binding['migration_manifest'])
    additions = [release,*artifacts.values(),binding['consumer_migration'],binding['migration_scope'],
                 binding['migration_manifest'],binding['original_publication'],binding['engineering'],
                 binding['successor_template']]
    for ref in additions:
        if ref not in value['pinned_inputs']:
            value['pinned_inputs'].append(copy.deepcopy(ref))
    return value


def render(root, explicit):
    root = Path(root)
    old = I.retained(root)
    h, _ = old.original(root)
    I.require(set(explicit) == {'migration_manifest','migration_scope','original_publication',
                              'engineering','successor_template'}, 'explicit_renderer_references')
    programs = h.decode(h.read(root/'09_configs/research_programs_v1.json'))
    pointer = programs['development_supply']
    I.require(pointer.get('enabled') is True and 'consumer_migration' in pointer,
              'accepted_current_migration_required')
    binding = dict(schema_version=I.SCHEMA,authority=False,
        policy={k:pointer[k] for k in ('path','sha256')},consumer_migration=pointer['consumer_migration'],**explicit)
    migration = h.decode(h.checked_ref(root,binding['consumer_migration']))
    I.require(migration['schema_version'] == I.EXPRESSION, 'expression_migration_required')
    manifest = h.decode(h.checked_ref(root,binding['migration_manifest']))
    scope = h.decode(h.checked_ref(root,binding['migration_scope']))
    I.require(scope == migration['scope'] == manifest['consumer_migration_scope']
              and scope['policy'] == binding['policy'], 'exact_renderer_scope')
    artifacts = {}
    for name in I.ARTIFACTS:
        rel = str(I.HERE/name)
        rows = [row for row in manifest['files'] if row['path'] == rel]
        I.require(len(rows) == 1, 'renderer_signed_artifact')
        row = rows[0]
        raw = old.raw(root/rel,row['sha256'],1048576)
        I.require(len(raw) == row['bytes'], 'renderer_artifact_bytes')
        artifacts[name] = dict(path=rel,sha256=row['sha256'])
    config = h.decode(h.read(root/'09_configs/research_settlement_receiver.json'))
    return dict(status='RENDERED_ONLY_NOT_AUTHENTICATED_OR_INSTALLED',binding=binding,
        binding_sha256=hashlib.sha256(encoded(binding)).hexdigest(),
        receiver_config_candidate=config_delta(config,binding,artifacts),
        required_before_activation=['independent_review_and_original_Hermes_acceptance',
            'Main_fence_and_identity17_installed_authentication',
            'Main_existing_resource_revision_config_rebinding_without_counter_reset',
            'derived_policy_v3_material_and_qualification_preflight'],
        paid_calls=0,root_writes=False,quota_reset=False)


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--root',required=True,type=Path)
    p.add_argument('--explicit-references',required=True,type=Path)
    args = p.parse_args()
    raw = args.explicit_references.read_bytes()
    I.require(len(raw) <= 262144,'reference_file_bound')
    print(json.dumps(render(args.root,json.loads(raw)),sort_keys=True,indent=2))
