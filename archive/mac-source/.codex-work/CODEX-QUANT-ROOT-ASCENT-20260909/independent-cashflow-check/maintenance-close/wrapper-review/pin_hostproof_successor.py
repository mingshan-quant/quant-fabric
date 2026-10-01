"""Pin the one-line metadata successor without overwriting prior challenge."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

own = Path(__file__).resolve().parent
source = own.parents[2]/'research/close_failed_update106.py'
old = (own/'close_failed_update106.py').read_bytes()
new = source.read_bytes()
old_sha = 'c101b45fd97db575542bb65e135e2696db69b599c2bfbb74381379618402eb00'
new_sha = 'f28e1cc08d7378fd273ed506468a6d5682e1bb88741abe55382c0ced90887373'
assert hashlib.sha256(old).hexdigest() == old_sha
assert hashlib.sha256(new).hexdigest() == new_sha
assert old.replace(b"('public-ipv4', '47.239.19.85')",b"('eipv4', '47.239.19.85')",1) == new
assert hashlib.sha256((own/'FINAL_RECEIPT.json').read_bytes()).hexdigest() == '94162969c8206d6e8bb9dceb3b1bc9c2bc827a19c751e261c32502188edab6d4'
target = own/'hostproof-successor'
target.mkdir(exist_ok=False)
with (target/'close_failed_update106.py').open('xb') as handle:
    handle.write(new)
receipt = dict(schema_version='independent_wrapper_metadata_successor_pin_v1',
    observed_at=datetime.now(timezone.utc).isoformat(),source=str(source),
    prior_sha256=old_sha,source_sha256=new_sha,
    exact_only_delta="host_proof metadata key public-ipv4 -> eipv4, expected IP unchanged",
    p1_status='OPEN: exception status query still bypasses source restoration on failure',
    p1_line=198,prior_finding_preserved=True,unchanged_tests_rerun=False,
    metadata_actual_value_verification='reported by Main, not independently queried',
    no_production_calls=True,formal_acceptance=False,permission_to_apply=False)
assert source.read_bytes() == new, 'source drift during pin'
with (target/'PIN_RECEIPT.json').open('x') as handle:
    json.dump(receipt,handle,indent=2,sort_keys=True)
print(json.dumps(receipt,indent=2))
