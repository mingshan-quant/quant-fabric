"""Engineering admission reuses the exact released Worker proof grammar.

This has no program registration, allocation, result or acceptance side effect.
Actual market input is checked for quality only, never passed to calculation.
"""
import importlib.util
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit

from paired_research_contract import digest, parse, read_file, require, sha

NAME = 'local-worker-client_windows_v1'


def validate_task(task, root):
    root = Path(root).resolve(strict=True)
    packages = root / '11_packages'
    package = packages / NAME
    manifest = parse(read_file(packages / (NAME + '_manifest.json'), root))
    p = task.get('params')
    require(type(p) is dict, 'readiness_params')
    identity = p.get('require_worker_identity')
    require(type(identity) is dict, 'readiness_identity')
    expected = {
        'version': str(manifest.get('worker_version', '')).removeprefix('V'),
        'source_hash': manifest.get('source_hash'),
        'package_hash': manifest.get('package_hash'),
        'manifest_identity_hash': digest(manifest),
    }
    require(identity == expected, 'readiness_release_identity')
    require(task.get('require_worker_version') == manifest.get('worker_version') and
            task.get('required_capabilities') == ['worker_paired_readiness_v1'], 'readiness_route_binding')
    require(not task.get('research_program_id') and not task.get('protected') and
            not task.get('hot_lane'), 'readiness_not_economic_admission')
    rows = manifest.get('files')
    require(type(rows) is list and 0 < len(rows) <= 64, 'readiness_manifest_files')
    hashes = {r['path']: r['sha256'] for r in rows}
    require(len(hashes) == len(rows), 'readiness_duplicate_manifest_entry')
    require(sha(read_file(package / 'local_worker_client.py', root)) == expected['source_hash'], 'readiness_source_identity')
    names = p.get('module_sha256')
    require(type(names) is dict and len(names) == 7 and
            names.get('qf_paired_readiness.py') == hashes.get('qf_paired_readiness.py'), 'readiness_module_set')
    # Do not import a claimed module until the protected release proves its bytes.
    for name, value in names.items():
        require(type(name) is str and Path(name).name == name and
                name.endswith('.py') and hashes.get(name) == value, 'readiness_module_manifest')
        require(sha(read_file(package / name, root)) == value, 'readiness_module_bytes')
    module_path = package / 'qf_paired_readiness.py'
    spec = importlib.util.spec_from_file_location('qf_release_readiness_contract', module_path)
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(package))
    try:
        spec.loader.exec_module(module)
        # The receiver also independently binds this URL to its configured Hub.
        # Reuse the controlled release's origin, not the caller's declaration.
        source = p.get('private_input') or {}
        url = urlsplit(source.get('url', ''))
        origin = urlsplit(manifest.get('download_url', ''))
        require(origin.scheme == 'https' and origin.hostname and not origin.username and
                not origin.password and not origin.query and not origin.fragment, 'readiness_hub_origin')
        base_url = origin.scheme + '://' + origin.netloc
        module.validate_contract(task, base_url)
        if p['action'] == 'prove':
            fixture = package / module.FIXTURE
            require(sha(read_file(fixture, root, 65536)) ==
                    p['synthetic_fixture_sha256'] == hashes.get(module.FIXTURE), 'readiness_fixture_identity')
            from private_paired_artifact import PRIVATE_PATH, read_private
            matched = PRIVATE_PATH.fullmatch(url.path)
            require(matched is not None, 'readiness_private_route')
            raw = read_private(packages / 'research_artifacts', *matched.groups(),
                               task['target_node'], expected=source)
            core = package / 'qf_paired_calibration.py'
            require(sha(read_file(root / '10_scripts/qf_paired_calibration.py', root)) ==
                    names[core.name], 'readiness_hub_worker_core_parity')
            from qf_paired_calibration import validate_bundle
            quality = validate_bundle(raw, source['pins'], deadline_monotonic=time.monotonic() + 25)
            require(quality['no_economic_results_computed'] is True, 'readiness_quality_only')
        return {'schema': module.SCHEMA, 'authority_class': module.AUTHORITY,
                'action': p['action'], 'economic_trial_increment': 0}
    finally:
        sys.path.remove(str(package))
