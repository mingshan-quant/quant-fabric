"""Staged-only checks and original cashflow regressions. No live Worker."""
import hashlib
import ast
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT))
import test_v105 as tests

suite = unittest.defaultTestLoader.loadTestsFromModule(tests)
for cls in (tests.legacy.CashflowTests, tests.legacy.LoaderTests):
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(cls))
tests.legacy.worker_module = tests.worker
for name in ('test_no_promotion_even_valid_development_cashflows',
             'test_worker_pipeline_success_and_mismatch_status_gate',
             'test_worker_pipeline_unknown_fee_and_parser_failure'):
    suite.addTest(tests.legacy.WorkerIntegrationTests(name))
original_temp = tempfile.TemporaryDirectory


def owned_temp(*args, **kwargs):
    kwargs['dir'] = ROOT
    return original_temp(*args, **kwargs)


log = io.StringIO()
with patch.object(tempfile, 'TemporaryDirectory', owned_temp):
    result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
(ROOT / 'test_results.txt').write_text(log.getvalue())
print(log.getvalue())
assert result.wasSuccessful()
receipt = json.loads((ROOT / 'CAS_RECEIPT.json').read_bytes())
correction = receipt['staged_correction']
preserved = ROOT / correction['preserved_release_directory']
preservation = json.loads((preserved / 'PRESERVATION.json').read_bytes())
for name, expected in preservation['files'].items():
    assert hashlib.sha256((preserved / name).read_bytes()).hexdigest() == expected
for name, expected in receipt['changed_source_sha256'].items():
    assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == expected
    if name not in correction['corrected_members']:
        assert (ROOT / name).read_bytes() == (preserved / name).read_bytes()
assert hashlib.sha256((ROOT / 'local-worker-client_windows_v1_v105.zip').read_bytes()).hexdigest() == receipt['package_sha256']
assert hashlib.sha256((ROOT / 'local-worker-client_windows_v1_v105_manifest.json').read_bytes()).hexdigest() == receipt['manifest_sha256']
for name, expected in receipt['cas_bases'].items():
    assert hashlib.sha256((ROOT.parent / name).read_bytes()).hexdigest() == expected
manifest = json.loads((ROOT / 'local-worker-client_windows_v1_v105_manifest.json').read_bytes())
assert hashlib.sha256(json.dumps(manifest, ensure_ascii=False, sort_keys=True,
                                 separators=(',', ':')).encode()).hexdigest() == receipt['manifest_identity_sha256']
with zipfile.ZipFile(ROOT / 'local-worker-client_windows_v1_v105.zip') as archive:
    with zipfile.ZipFile(preserved / 'local-worker-client_windows_v1_v105.zip') as previous:
        assert set(previous.namelist()) == set(archive.namelist())
        for name in previous.namelist():
            if name != 'local_worker_client.py':
                assert previous.read(name) == archive.read(name), 'R2 changed unrelated member: ' + name
        def worker_methods(raw):
            cls = next(node for node in ast.parse(raw).body
                       if isinstance(node, ast.ClassDef) and node.name == 'LocalWorker')
            return {node.name: ast.dump(node, include_attributes=False) for node in cls.body
                    if isinstance(node, ast.FunctionDef)}
        before = worker_methods(previous.read('local_worker_client.py'))
        after = worker_methods(archive.read('local_worker_client.py'))
        assert set(after) - set(before) == {'_original_export_recovery_claim', '_original_export_recovery_upload_ok'}
        assert {name for name in before if before[name] != after[name]} == {
            'execute_task', '_execute_freqtrade_original_export_recovery'}
    for item in manifest['files']:
        assert hashlib.sha256(archive.read(item['path'])).hexdigest() == item['sha256']
    with zipfile.ZipFile(ROOT.parent / 'worker-transport/local-worker-client_windows_v1_v104.zip') as old:
        native_helper = old.read('qf_freqtrade_offline_metadata.py')
        old_worker = old.read('local_worker_client.py')
        audit_dicts = [node for node in ast.walk(ast.parse(native_helper)) if isinstance(node, ast.Dict)
                      and any(isinstance(v, ast.Constant) and v.value == 'freqtrade_offline_metadata_runtime_audit_v1'
                              for v in node.values)]
        assert len(audit_dicts) == 1
        audit_fields = {k.value: ast.unparse(v) for k, v in zip(audit_dicts[0].keys, audit_dicts[0].values)
                        if isinstance(k, ast.Constant)}
        assert audit_fields['installed_at'] == '_utc_now()'
        assert audit_fields['freqtrade_version'] == "getattr(freqtrade, '__version__', '')"
        errors = [node for node in ast.walk(ast.parse(old_worker)) if isinstance(node, ast.Dict)
                  and {k.value for k in node.keys if isinstance(k, ast.Constant)}
                  == {'task_id', 'error', 'traceback', 'timestamp'}]
        assert len(errors) == 1
        error_fields = {k.value: ast.unparse(v) for k, v in zip(errors[0].keys, errors[0].values)}
        assert error_fields['error'] == 'str(e)' and error_fields['timestamp'] == 'now_iso()'
        source_proof = dict(source='actual_frozen_v104_zip_members',
                            metadata_helper_sha256=hashlib.sha256(native_helper).hexdigest(),
                            worker_sha256=hashlib.sha256(old_worker).hexdigest(),
                            runtime_audit_fields=audit_fields, task_error_fields=error_fields)
        (ROOT / 'v104_source_contract_verification.json').write_text(json.dumps(source_proof, indent=2) + '\n')
        changed = set(receipt['changed_source_sha256'])
        for name in old.namelist():
            if name not in changed:
                assert archive.read(name) == old.read(name), 'unexpected package drift: ' + name
summary = dict(passed=True, tests=result.testsRun, original_bases_unchanged=True,
               stage_revision='r2', superseded_r1_snapshot_verified=True,
               r2_only_worker_member_changed=True,
               all_package_members_verified=True, unrelated_package_members_byte_identical=True,
               live_writes=False, original_economic_export_read=False, economic_rerun=False,
               source_sha256=receipt['source_sha256'], package_sha256=receipt['package_sha256'])
(ROOT / 'verification.json').write_text(json.dumps(summary, indent=2) + '\n')
print(json.dumps(summary, indent=2))
