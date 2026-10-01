"""Acquire existing fences once; preserve original 63-intent proof before review."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import types

ROOT=Path('/opt/quant-fabric')
BASE=ROOT/'04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4'
HERE=Path(__file__).resolve().parent
HELPER=BASE/'registration-recovery-r10/candidate/recover_registered_custody_r10.py'
UNKNOWN=dict(path='09_configs/research_settlement_receiver_state/a284815558cd9332687d4768a24e03e67a9e2ff2693027e95b3f227d49d686be/observation-1790863049025428275.json',
    sha256='818733244dc5106818fde794d36970a7ceebf379d49095615d06d4a838bea1f7')

def main():
    if HERE!=BASE/'closure-r12' or HERE.resolve()!=HERE:raise ValueError('fenced:actual_namespace')
    raw=HELPER.read_bytes()
    if HELPER.resolve()!=HELPER or hashlib.sha256(raw).hexdigest()!='cecb84c4def7f5d0497eba7d6d4413617eee05c69eaa838bdc514d81118598d4':
        raise ValueError('fenced:original_helper_identity')
    helper=types.ModuleType('_fenced_original_helper');helper.__file__=str(HELPER)
    exec(compile(raw,str(HELPER),'exec',dont_inherit=True),helper.__dict__)
    started=datetime.now(timezone.utc).isoformat()
    with helper.fences(ROOT):
        proof=helper.inspect(ROOT,UNKNOWN)
        value=dict(schema_version='original_registration_fenced_custody_v1',
            started_utc=started,finished_utc=datetime.now(timezone.utc).isoformat(),
            original_helper=dict(path=str(HELPER.relative_to(ROOT)),sha256=hashlib.sha256(raw).hexdigest()),
            original_proof=proof,all_five_original_fences_held=True,
            production_writes=False,signing=False,paid_calls=0)
        body=(json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
        path=HERE/'original-63-custody.fenced.actual.json'
        with path.open('xb') as stream:
            os.fchmod(stream.fileno(),0o600);stream.write(body);stream.flush();os.fsync(stream.fileno())
        fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    print(json.dumps(dict(path=str(path.relative_to(ROOT)),sha256=hashlib.sha256(body).hexdigest(),bytes=len(body),
        registration_calls=0,paid_calls=0,original_native_intents=63)))

if __name__=='__main__':main()
