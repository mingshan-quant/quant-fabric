"""One durable native reviewer invocation; no approval bypass or auto retry."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess

B = Path(__file__).resolve().parent
R = Path('/opt/quant-fabric')
OUT = B / 'independent-review-01'
JUDGE = R / '06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912'


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def record(name, value):
    p = OUT / name
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + '\n').encode()
    with p.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def main():
    os.umask(0o077)
    assert str(B) == '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919'
    assert not OUT.exists(), 'existing_review_must_be_reconciled_not_relaunched'
    identity = json.loads((B / 'frozen/identity.json').read_bytes())
    assert hashlib.sha256(Path(identity['manifest_path']).read_bytes()).hexdigest() == identity['manifest_sha256']
    assert subprocess.check_output(['git','-C',str(JUDGE),'rev-parse','HEAD'],text=True).strip() == '939e45c91d751fadd94dcd1b873ac3cb44846213'
    brief = B / 'frozen/independent-review.brief.md'
    request = json.loads((B / 'frozen/review-request.json').read_bytes())
    assert hashlib.sha256(brief.read_bytes()).hexdigest() == request['brief_sha256']
    assert request['delivery_identity'] == identity['delivery_identity']
    OUT.mkdir(mode=0o700)
    env = dict(os.environ)
    for name in ('HERMES_YOLO_MODE','HERMES_ACCEPT_HOOKS'):
        env.pop(name, None)
    env['HERMES_HOME'] = str(R / '09_configs/hermes')
    command = ['/usr/bin/timeout','--signal=TERM','--kill-after=30s','780s',
        '/usr/bin/nice','-n','15',str(JUDGE / 'venv/bin/hermes'),'chat','-Q',
        '--provider','deepseek','--model','deepseek-flash','--reasoning','max',
        '--toolsets','terminal,file,code_execution','--max-turns','16',
        '--run-budget','720','--query-file',str(brief)]
    record('launch.json', {'at':utc(),'pid':os.getpid(),'command':command,
        'requested_runtime':str(JUDGE),'request':request,
        'new_session':True,'resume_used':False,'approval_override_used':False,
        'reviewer_verdict':'NOT_YET_OBSERVED','canonical_consumption':False})
    with (OUT / 'native-output.private.log').open('xb') as log:
        process = subprocess.Popen(command,cwd=JUDGE,env=env,stdin=subprocess.DEVNULL,
                                   stdout=log,stderr=subprocess.STDOUT)
        record('process.json', {'at':utc(),'pid':process.pid})
        rc = process.wait()
    log = OUT / 'native-output.private.log'
    record('exit.json', {'at':utc(),'returncode':rc,'bytes':log.stat().st_size,
        'output_sha256':hashlib.sha256(log.read_bytes()).hexdigest(),
        'zero_exit_is_not_acceptance':True,'automatic_retry':False})


if __name__ == '__main__':
    main()
