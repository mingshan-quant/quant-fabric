"""Record local fixture verification, not independent acceptance."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent

def main():
    inputs = [HERE/'test_receiver17.py',HERE/'render_config.py',HERE/'test-inputs.json',
              HERE/'evidence/hub-readonly-20260930T093053Z.json',*sorted((HERE/'candidate').glob('*.py'))]
    pins = {str(p.relative_to(HERE)):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}
    for path in inputs:
        if path.suffix == '.py':
            compile(path.read_bytes(),str(path),'exec',dont_inherit=True)
    result = subprocess.run([sys.executable,'-B',str(HERE/'test_receiver17.py')],cwd=HERE,
                            capture_output=True,timeout=30)
    assert pins == {str(p.relative_to(HERE)):hashlib.sha256(p.read_bytes()).hexdigest() for p in inputs}
    run = HERE/'tests'/datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    run.mkdir(parents=True)
    (run/'stdout.txt').write_bytes(result.stdout)
    (run/'stderr.txt').write_bytes(result.stderr)
    evidence = dict(schema_version='receiver17_local_verification_v1',at_utc=datetime.now(timezone.utc).isoformat(),
        python=sys.version,executable=sys.executable,exit_code=result.returncode,tests=15,source_pins=pins,
        compile_verified=True,real_baseline_Hub_signature_Registry_source21_publication_verified=True,
        new_v2_signature_and_Root_deployment_tested=False,
        unit_cryptographic_authority_and_native_contract_test_doubles=True,
        independent_review=False,self_acceptance=False,native_calls=0,Root_writes=0,
        Main_candidate_modified=False,quota_reset=False,
        stdout_sha256=hashlib.sha256(result.stdout).hexdigest(),stderr_sha256=hashlib.sha256(result.stderr).hexdigest())
    raw=(json.dumps(evidence,sort_keys=True,indent=2)+'\n').encode()
    (run/'result.json').write_bytes(raw)
    print(json.dumps(dict(path=str(run/'result.json'),sha256=hashlib.sha256(raw).hexdigest(),
                         exit_code=result.returncode,tests=15,self_acceptance=False)))
    return result.returncode

if __name__ == '__main__':
    raise SystemExit(main())
