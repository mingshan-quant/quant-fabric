"""Main read-only custody inspection; report persistence is not receiver recovery."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import types

ROOT = Path('/opt/quant-fabric')
RELATIVE = Path('04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/registration-recovery-r10')
HERE = Path(__file__).resolve().parent
HELPER_PIN = 'cecb84c4def7f5d0497eba7d6d4413617eee05c69eaa838bdc514d81118598d4'
UNKNOWN = '09_configs/research_settlement_receiver_state/a284815558cd9332687d4768a24e03e67a9e2ff2693027e95b3f227d49d686be/observation-1790863049025428275.json'
UNKNOWN_PIN = '818733244dc5106818fde794d36970a7ceebf379d49095615d06d4a838bea1f7'


def main():
    if sys.platform != 'linux' or HERE != ROOT / RELATIVE or HERE.resolve() != HERE:
        raise ValueError('actual_Hub_owned_report_namespace')
    source = HERE / 'candidate/recover_registered_custody_r10.py'
    body = source.read_bytes()
    if source.resolve() != source or hashlib.sha256(body).hexdigest() != HELPER_PIN:
        raise ValueError('original_readonly_helper_identity')
    helper = types.ModuleType('_main_readonly_custody_r11')
    helper.__file__ = str(source)
    exec(compile(body, str(source), 'exec', dont_inherit=True), helper.__dict__)
    # inspect rechecks source, HMAC/Registry, all immutable bytes, live registry,
    # and the complete intent inventory. It has no registration/completion writer.
    # Do not take global research locks for this non-authoritative observation.
    proof = helper.inspect(ROOT, dict(path=UNKNOWN, sha256=UNKNOWN_PIN))
    value = dict(schema_version='main_lockless_custody_inspection_r11_v1',
        at=datetime.now(timezone.utc).isoformat(), business_timezone='Asia/Shanghai',
        helper=dict(path=str(source.relative_to(ROOT)), sha256=HELPER_PIN), proof=proof,
        consistency='ALL_REF_RECHECKS_AND_REGISTRY_INTENT_DOUBLE_READ_NOT_ATOMIC_TRANSACTION',
        receiver_recovery=False, acceptance=False, canonical_write=False,
        registration_calls=0, paid_calls=0, global_research_locks=False)
    output = HERE / 'r11-lockless-inspection.actual.json'
    data = (json.dumps(value, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()
    with output.open('xb') as stream:
        os.fchmod(stream.fileno(), 0o600)
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(HERE, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    print(json.dumps(dict(report=str(output.relative_to(ROOT)),
        sha256=hashlib.sha256(data).hexdigest(), bytes=len(data),
        status=proof['status'], acceptance=False, receiver_recovery=False)))


if __name__ == '__main__':
    main()
