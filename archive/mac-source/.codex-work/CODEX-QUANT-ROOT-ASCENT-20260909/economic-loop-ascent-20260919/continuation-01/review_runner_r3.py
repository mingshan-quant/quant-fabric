"""One new correction-review session; old sessions and verdicts stay immutable."""
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess

B = Path(__file__).resolve().parent
R = Path('/opt/quant-fabric')
OUT = B/'independent-review-03'
JUDGE = R/'06_services/hermes/hermes-agent-v0.21.2-939e45c91d75-20260912'


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def record(name, value):
    with (OUT/name).open('xb') as stream:
        stream.write((json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode())
        stream.flush()
        os.fsync(stream.fileno())


def main():
    os.umask(0o077)
    assert str(B) == '/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/economic-loop-ascent-20260919/continuation-01'
    assert not OUT.exists(), 'reconcile_existing_review_do_not_retry'
    identity = json.loads((B/'successor-frozen/identity.json').read_bytes())
    assert sha(Path(identity['manifest_path']).read_bytes()) == identity['manifest_sha256']
    assert subprocess.check_output(['git','-C',str(JUDGE),'rev-parse','HEAD'], text=True).strip() == '939e45c91d751fadd94dcd1b873ac3cb44846213'
    brief = B/'review.brief.r3.md'
    request = json.loads((B/'review-request-r3.json').read_bytes())
    assert sha(brief.read_bytes()) == request['brief_sha256']
    assert request['delivery_identity'] == identity['delivery_identity']
    OUT.mkdir(mode=0o700)
    env = dict(os.environ)
    for key in ('HERMES_YOLO_MODE','HERMES_ACCEPT_HOOKS'):
        env.pop(key, None)
    env['HERMES_HOME'] = str(R/'09_configs/hermes')
    command = ['/usr/bin/timeout','--signal=TERM','--kill-after=30s','1260s',
        '/usr/bin/nice','-n','15',str(JUDGE/'venv/bin/hermes'),'chat','-Q',
        '--provider','deepseek','--model','deepseek-flash','--reasoning','max',
        '--toolsets','terminal,file,code_execution','--max-turns','48',
        '--run-budget','1200','--query-file',str(brief)]
    record('launch.json', {'at':utc(),'pid':os.getpid(),'command':command,
        'request':request,'new_session':True,'old_session_resumed':False,
        'approval_override':False,'automatic_retry':False})
    log = OUT/'native-output.private.log'
    with log.open('xb') as stream:
        process = subprocess.Popen(command,cwd=JUDGE,env=env,stdin=subprocess.DEVNULL,
            stdout=stream,stderr=subprocess.STDOUT)
        record('process.json',{'at':utc(),'pid':process.pid})
        result = process.wait()
    record('exit.json',{'at':utc(),'returncode':result,'bytes':log.stat().st_size,
        'output_sha256':sha(log.read_bytes()),'zero_exit_is_not_acceptance':True,
        'automatic_retry':False})


if __name__ == '__main__':
    main()
