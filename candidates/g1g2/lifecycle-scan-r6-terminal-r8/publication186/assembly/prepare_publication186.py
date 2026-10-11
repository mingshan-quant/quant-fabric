"""Create only the existing publisher's fixed identity/manifest bindings, not a review."""
import importlib.util
import json
from pathlib import Path
import sys
sys.dont_write_bytecode = True
HERE = Path(__file__).absolute().parent
spec = importlib.util.spec_from_file_location('builder186', HERE / 'build_release186.py')
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)


def main():
    identity = json.loads(b.read(HERE / 'BUILD_IDENTITY.json'))
    paths = [b.PACKAGE, b.MANIFEST, 'BUILD_IDENTITY.json', 'FIXED_CONFIG_RELEASE_BOUND.json',
        'PRESERVATION.json', 'INSTALL_MAP.json', 'SOURCE_PATH_MAPPING.json', 'publish_worker186.py',
        'source/INSTALL_DELTA.json', 'source/DIAGNOSTIC_CONTRACT_FINAL.json',
        'source/DELIVERY_CONTRACT.json', 'review/source-results.json',
        'reuse/publish_worker169.py', 'reuse/publish_worker170.py']
    files = []
    for name in paths:
        raw = b.read(HERE / name)
        files.append(dict(path=name, bytes=len(raw), sha256=b.sha(raw)))
    manifest = dict(schema='fixed_worker186_original_publisher_binding_v1', scope=b.SCOPE, files=files)
    raw = b.encode(manifest)
    release = {k: identity[k] for k in ('worker_version', 'scope', 'package_sha256',
        'manifest_sha256', 'source_hash', 'manifest_identity_hash')}
    release.update(binding_delta_manifest_sha256=b.sha(raw),
        assembly_build_identity_sha256=b.sha(b.read(HERE / 'BUILD_IDENTITY.json')),
        author_thread_ids=[b.AUTHOR], source_review_sha256=b.SOURCE_REVIEW,
        source_candidate_manifest_sha256=b.SOURCE_MANIFEST,
        qualification='CANDIDATE_NOT_AUTHORIZED_NO_NATIVE_GENERATION',
        actual_generation=None, publication=False, dispatch=False)
    requirements = dict(schema='REQUIREMENTS_ONLY_NOT_A_REVIEW_OR_GO',
        review_path='review/results.json', actual_review_sha256='MAIN_ACTUAL_POPPER_REVIEW_ONLY',
        exact_fields={k: release[k] for k in ('scope', 'package_sha256', 'manifest_sha256',
            'source_hash', 'manifest_identity_hash', 'binding_delta_manifest_sha256',
            'assembly_build_identity_sha256')})
    expected = requirements['exact_fields']
    expected.update(verdict='QUALIFIED_WORKER186_TERMINAL_ABSENCE_R8_PUBLICATION',
        reviewer_thread_id='01a12469-ab95-7950-b017-861ed7189976',
        publisher_sha256=b.sha(b.read(HERE / 'publish_worker186.py')),
        source_review_sha256=b.SOURCE_REVIEW, source_candidate_manifest_sha256=b.SOURCE_MANIFEST,
        diagnostic_contract_sha256=b.CONTRACT_SHA, install_delta_sha256=b.DELTA_SHA,
        blocking_findings=[])
    for key in ('readonly_diagnostic_only', 'source_scope_qualified', 'package_binding_qualified',
                'publisher_scope_qualified', 'adoption_intent_absent', 'claimed_preflight_only_package_qualified',
                'source_preflight_only', 'shared180_consumers_preserved_qualified',
                'actual185_members_preserved_qualified', 'terminal_absence_only_qualified'):
        expected[key] = True
    for key in ('formal_research_activation_authorized', 'model_execution_authorized',
                'freqtrade_switch_authorized', 'Hermes_signature', 'Registry_signature', 'resource_grant',
                'full_forward_research_qualified', 'Provider_authorized', 'new_budget_authorized',
                'engine_authorized', 'first_adopt_mutation_qualified', 'research_grant',
                'native_Windows_already_passed', 'requires_full_D_or_first_adopt'):
        expected[key] = False
    outputs = {'binding-delta-MANIFEST.json': raw, 'RELEASE_IDENTITY.json': b.encode(release),
               'PUBLICATION_REVIEW_REQUIREMENTS.json': b.encode(requirements)}
    for name in outputs:
        b.need(not (HERE / name).exists(), 'create_only:' + name)
    for name, content in outputs.items():
        b.create(HERE / name, content)
    print(json.dumps(dict(binding_sha256=b.sha(raw), identity=release,
                         review_generated=False, publication=False)))


if __name__ == '__main__':
    main()

