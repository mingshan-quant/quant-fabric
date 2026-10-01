"""Capture focused builder runs; this is not native or independent acceptance."""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys

HERE=Path(__file__).resolve().parent
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def main():
    out=HERE/'evidence'/('builder-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    out.mkdir(parents=True,exist_ok=False)
    result=[]
    for name in ('test_expression_v3.py','test_migration_contract.py','test_request_transport.py'):
        run=subprocess.run([sys.executable,'-B',str(HERE/name)],cwd=HERE,capture_output=True,timeout=90)
        (out/(name+'.stdout.txt')).write_bytes(run.stdout)
        (out/(name+'.stderr.txt')).write_bytes(run.stderr)
        result.append(dict(test=name,sha256=digest(HERE/name),exit_code=run.returncode,
                           stdout_sha256=digest(out/(name+'.stdout.txt')),
                           stderr_sha256=digest(out/(name+'.stderr.txt'))))
    value=dict(at_utc=datetime.now(timezone.utc).isoformat(),runtime=sys.executable,
               authority='BUILDER_TESTS_NOT_ACCEPTANCE',runs=result,
               all_exit_zero=all(x['exit_code']==0 for x in result),
               fixtures_not_full_archive_or_live_dispatch=True)
    (out/'results.json').write_text(json.dumps(value,indent=2)+'\n')
    print(json.dumps(value));return 0 if value['all_exit_zero'] else 1
if __name__=='__main__':raise SystemExit(main())
