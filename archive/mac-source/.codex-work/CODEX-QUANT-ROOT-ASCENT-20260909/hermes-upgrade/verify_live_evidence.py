"""Offline checks of downloaded safe receipts, never production operations."""
import hashlib
import json
from pathlib import Path

root=Path(__file__).resolve().parent
load=lambda n:json.loads((root/n).read_text())
verify=load('live-cutover-verification.json')
transaction=load('live-attempt4-receipt.json')
launch=load('live-attempt4-launch.json')
assert verify['result']=='VERIFIED_LIVE_0_21_1_READY_FOR_GOVERNED_CLI_NOT_FINAL_ACCEPTANCE'
assert transaction['result']=='complete' and transaction['exit_code']==0
assert hashlib.sha256((root/'live-attempt4-receipt.json').read_bytes()).hexdigest()==verify['transaction_receipt_sha256']
for name,sha in launch['scripts'].items():
    assert hashlib.sha256((root/name).read_bytes()).hexdigest()==sha
facts={x['event']:x for x in transaction['facts']}
assert facts['OLD_UNIT_STOPPED']['start_interlock_proof']['actual_production_unit_start_skipped']
assert facts['NATIVE_MIGRATION_PASS']['schema_version']==30
assert facts['FRESH_PRIVATE_MULTISTORE_PREIMAGE_PASS']['manifest_sha256']==verify['fresh_private_preimage']['manifest_sha256']
assert verify['fresh_private_preimage']['archive_files_verified']==4027
assert sum(verify['fresh_private_preimage']['required_retention_roots'].values())==4027
assert verify['exact_package_count']==108 and verify['state_schema']==30
assert verify['owned_maintenance_released'] and all(verify['configuration_bytes_unchanged'].values())
resources=transaction['resources']
assert resources['peak_copy_logical']<2_500_000_000
assert resources['peak_copy_allocated']<3*1024**3
assert resources['min_disk_available']>=6*1024**3
assert resources['min_mem_available']>=1024**3
for i in range(4):
    previous=load(f'live-attempt{i}-receipt.json')
    assert previous['result']=='rolled_back'
    assert all(x['event']!='NATIVE_MIGRATION_PASS' for x in previous['facts'])
assert load('live-duplicate-archive-reference.json')['sha256']=='16009a1feae575f8abe920d280f3657c8e7adf00f292fa8e547a207e77b205ad'
print(json.dumps(dict(result='LIVE_EVIDENCE_PASS_NOT_FINAL_ACCEPTANCE',version='0.21.1',
                     schema=30,exact_packages=108,archives=4027,prior_failures_preserved=4,
                     main_hold_released=True,no_live_operations=True)))
