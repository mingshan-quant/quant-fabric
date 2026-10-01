"""Immutable staged108 package; no publication, installation or task emission."""
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parent
OLD = ROOT.parent/'worker-v107'
REVIEW = ROOT.parent/'independent-cashflow-check/execution-contract-target'
ADDED = ('qf_native_execution_artifact.py', 'qf_native_execution_contract.py')
CAPABILITY = 'freqtrade_native_execution_conformance_v1123_108'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def create(name, raw):
    with (ROOT/name).open('xb') as handle:
        handle.write(raw)


pins = json.loads((ROOT/'BASE_PINS.json').read_bytes())
for name, expected in pins['worker-v107'].items():
    assert sha((OLD/name).read_bytes()) == expected, name
for name, expected in pins['independent_field_review'].items():
    assert sha((REVIEW/name).read_bytes()) == expected, name
review = json.loads((REVIEW/'FINAL_RECEIPT.json').read_bytes())
assert review['results'] == {'passed':36,'total':36}
assert review['artifacts']['native_execution_contract.py'] == sha((ROOT/'qf_native_execution_contract.py').read_bytes())
manifest = json.loads((OLD/'local-worker-client_windows_v1_v107_manifest.json').read_bytes())
members = {}
with zipfile.ZipFile(OLD/'local-worker-client_windows_v1_v107.zip') as base:
    for item in manifest['files']:
        name = item['path']
        members[name] = (ROOT/name).read_bytes()
        if name != 'local_worker_client.py':
            assert members[name] == base.read(name) and sha(members[name]) == item['sha256']
for name in ADDED:
    members[name] = (ROOT/name).read_bytes()
for name, raw in members.items():
    if name.endswith('.py'):
        compile(raw, name, 'exec')
assert len(members) == 22 and b'VERSION = "1.1.23.108"' in members['local_worker_client.py']
verification = json.loads((ROOT/'verification.json').read_bytes())
assert verification['passed'] and verification['tests'] == 107 and verification['sealed107_unchanged']
assert verification['source_sha256'] == sha(members['local_worker_client.py'])
buffer = io.BytesIO()
with zipfile.ZipFile(buffer, 'w') as archive:
    for name, raw in sorted(members.items()):
        assert Path(name).name == name and '/' not in name and '\\' not in name
        info = zipfile.ZipInfo(name, date_time=(2026,9,9,0,0,0))
        info.external_attr = 0o644 << 16
        archive.writestr(info, raw, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
package = buffer.getvalue()
with zipfile.ZipFile(io.BytesIO(package)) as archive:
    assert archive.testzip() is None and set(archive.namelist()) == set(members)
    for name, raw in members.items():
        assert archive.read(name) == raw
contract = dict(request_flag='require_native_execution_contract_v1', absent_request='legacy_unchanged',
    schema_version='native_execution_conformance_v1', capability=CAPABILITY,
    capsule_schema='native_execution_source_capsule_v1', evidence_type='freqtrade_native_execution_sources',
    capsule_members=['source.json','stats.json','export_metadata.json','strategy.py','runtime_audit.json'],
    capsule_max_bytes=36*1024*1024, native_zip_max_bytes=32*1024*1024,
    native_stats_max_bytes=32*1024*1024, metadata_max_bytes=1024*1024,
    embedded_strategy_max_bytes=1024*1024, runtime_audit_max_bytes=256*1024,
    raw_native_zip_uploaded=False, native_config_uploaded=False, arbitrary_zip_members_uploaded=False,
    native_zip_hash_scope='worker_observed_not_recomputed_from_filtered_capsule',
    capsule_hash_scope='actual_transport_bytes_recomputed_by_Hub',
    conformance_scope='requested_supported_native_fields_and_summary_only',
    zero_trade_fee='NOT_OBSERVED_NO_TRADES', original_recovery_unchanged=True,
    economic_threshold_changes=False, funding_source_changes=False, runtime_bindings_required=False,
    independent_package_acceptance=False,
    checker_sha256=sha(members['qf_native_execution_contract.py']),
    artifact_helper_sha256=sha(members['qf_native_execution_artifact.py']))
for key in ('capabilities','required_capabilities','routing_capabilities','runtime_capabilities'):
    assert isinstance(manifest[key], list) and CAPABILITY not in manifest[key]
    manifest[key].append(CAPABILITY)
now = datetime.now(timezone.utc).isoformat()
manifest.update(worker_version='V1.1.23.108', current_worker_version='V1.1.23.108',
    manifest_id='local-worker-client_windows_v1_V1.1.23.108', generated_at=now, updated_at=now,
    source_hash=sha(members['local_worker_client.py']), package_hash=sha(package), zip_sha256=sha(package),
    package_size_bytes=len(package), files=[dict(path=name,sha256=sha(raw)) for name,raw in sorted(members.items())],
    native_execution_contract=contract,
    based_on_staged_release=dict(version='1.1.23.107', published=False,
        source_sha256=pins['worker-v107']['local_worker_client.py'],
        package_sha256=pins['worker-v107']['local-worker-client_windows_v1_v107.zip']),
    rollback=dict(scope='Main-owned formal v106 rollback', restores_worker_version='V1.1.23.106'))
raw_manifest = (json.dumps(manifest, ensure_ascii=False, indent=2)+'\n').encode()
identity = sha(json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(',',':')).encode())
hub_caller = ROOT.parent/'candidate/native_execution_result_custody.py'
receipt = dict(status='SEALED_STAGED_NOT_PUBLISHED_AWAITING_INDEPENDENT_PACKAGE_REVIEW', version='1.1.23.108',
    cas_bases=pins, source_sha256=manifest['source_hash'], package_sha256=sha(package),
    manifest_sha256=sha(raw_manifest), manifest_identity_sha256=identity,
    package_members=22, changed_original_members=['local_worker_client.py'], added_members=list(ADDED),
    unchanged_original_members=19, native_execution_contract=contract,
    paired_hub_modules={name:sha(members[name]) for name in (*ADDED,'qf_research_cashflow.py')},
    tested_main_custody_caller_sha256=sha(hub_caller.read_bytes()),
    independent_field_review_receipt_sha256=sha((REVIEW/'FINAL_RECEIPT.json').read_bytes()),
    test_output_sha256=sha((ROOT/'TEST_OUTPUT.txt').read_bytes()),
    verification_sha256=sha((ROOT/'verification.json').read_bytes()),
    tests=107, inherited107_tests=93, new_tests=14, independent_field_cases=36,
    actual_native_engine_invoked=False, actual_Hub_invoked=False, published=False,
    trading_authority_changed=False, economic_acceptance=False, formal_acceptance=False)
create('local-worker-client_windows_v1_v108.zip', package)
create('local-worker-client_windows_v1_v108_manifest.json', raw_manifest)
create('CAS_RECEIPT.json', (json.dumps(receipt, indent=2)+'\n').encode())
print(json.dumps(receipt, indent=2))
