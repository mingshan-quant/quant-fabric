"""Fixture-only actual CLI/cron/store/link behavior; separate from acceptance."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
from paths import FINAL

B=Path(__file__).resolve().parent
C=FINAL
OLD=Path('/opt/quant-fabric/06_services/hermes/hermes-agent-v0.21.1-2237be355906-20260909')
OUT=B/sys.argv[1]
assert OUT.is_relative_to(B) and not OUT.exists()
OUT.mkdir(mode=0o700)
H=OUT/'hermes';H.mkdir()
env=dict(HOME=str(OUT/'home'),HERMES_HOME=str(H),TMPDIR=str(OUT/'tmp'),PATH=str(C/'venv/bin')+':/usr/bin:/bin',
         PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1',HERMES_DISABLE_LAZY_INSTALLS='1',AWS_EC2_METADATA_DISABLED='true')
(OUT/'home').mkdir();(OUT/'tmp').mkdir()
os.environ.clear();os.environ.update(env)
sys.path.insert(0,str(C))
checks=[]
def check(name,**kwargs):
    checks.append(dict(name=name,passed=True,**kwargs));print('PASS '+name,flush=True)
    (OUT/'results.json').write_text(json.dumps(checks,indent=2)+'\n')
def run(args,*,expected=0,env_override=None):
    e=dict(env);e.update(env_override or {})
    r=subprocess.run(args,cwd=C,env=e,text=True,capture_output=True,timeout=180)
    (OUT/('command-'+str(len(list(OUT.glob('command-*'))))+'.json')).write_text(json.dumps(dict(argv=args,rc=r.returncode,stdout=r.stdout,stderr=r.stderr),indent=2)+'\n')
    assert r.returncode==expected,(r.returncode,r.stdout[-1200:],r.stderr[-1500:])
    return r

r=run([str(C/'venv/bin/hermes'),'--version'])
assert '0.21.2' in r.stdout
check('native_cli_version',output=r.stdout.strip())
from hermes_cli.subcommands.gateway import build_gateway_parser
p=argparse.ArgumentParser();s=p.add_subparsers(dest='command');seen=[]
build_gateway_parser(s,cmd_gateway=seen.append,cmd_proxy=seen.append,cmd_gateway_enroll=seen.append)
a=p.parse_args(['gateway','run','--accept-hooks','--replace']);a.func(a)
assert a.accept_hooks and a.replace and seen==[a]
check('unchanged_project_wrapper_arguments_accepted_no_gateway_started')
import cron.jobs as jobs
import cron.scheduler as scheduler
import cron.scheduler_script as scripts
(H/'scripts').mkdir()
def job(name,body):
    f=H/'scripts'/name;f.write_text(body)
    return jobs.create_job(prompt=None,schedule='every 5m',no_agent=True,script=name,deliver='local')
with patch.object(scheduler,'_resolve_job_runtime',side_effect=AssertionError('No provider resolution')):
    j=job('ok.sh','#!/bin/bash\nprintf "fixture-ok\\n"\n')
    ok,_,out,error=scheduler.run_job(j)
    assert ok and error is None and out.strip()=='fixture-ok'
    check('real_no_agent_success_no_provider')
    j=job('fail.sh','#!/bin/bash\nprintf "fixture-error\\n" >&2\nexit 7\n')
    ok,_,_,error=scheduler.run_job(j)
    assert not ok and 'fixture-error' in error
    check('real_no_agent_failure_visible')
    j=job('empty.sh','#!/bin/bash\nexit 0\n')
    ok,_,out,error=scheduler.run_job(j)
    assert ok and out==scheduler.SILENT_MARKER
    check('no_agent_empty_output_remains_silent')
    j=job('slow.py','import time\ntime.sleep(8)\n')
    with patch.object(scripts,'_get_script_timeout',return_value=1):
        ok,_,_,error=scheduler.run_job(j)
    assert not ok and 'timed out' in error.lower()
    check('no_agent_timeout_failure')

for label in ('restore','late-write','corrupt-preimage'):
    home=OUT/label;link=OUT/(label+'-link');link.symlink_to(OLD)
    e={'HERMES_HOME':str(home)}
    oldcmd=[str(OLD/'venv/bin/python'),'-B',str(B/'db_behavior.py')]
    newcmd=[str(C/'venv/bin/python'),'-B',str(B/'db_behavior.py')]
    run(oldcmd+['create',str(OLD)],env_override=e)
    (home/'.env').write_text('FIXTURE_ONLY=not-a-real-credential\n')
    (home/'backups').mkdir();(home/'backups/old-archive.fixture').write_text('retained reference only')
    (home/'.restart_pending.json').write_text('{"fixture":true}\n')
    transaction=OUT/(label+'-transaction')
    args=[str(C/'venv/bin/python'),'-B',str(B/'transaction.py')]
    fields=['--home',str(home),'--link',str(link),'--run',str(transaction)]
    run(args+['prepare']+fields)
    assert link.resolve()==C
    manifest=json.loads((transaction/'preimage/manifest.private.json').read_text())
    assert not any(r['path'].startswith('backups/') or r['path']=='.restart_pending.json' for r in manifest['rows'])
    check('quiesced_prepare_'+label,archive_and_transient_controls_not_replayed=True)
    if label=='late-write':
        run(newcmd+['append',str(C)],env_override=e)
        r=run(args+['rollback']+fields,expected=1)
        assert 'Later writes' in r.stderr and link.resolve()==C
        check('rollback_refuses_post_switch_business_writes')
    elif label=='corrupt-preimage':
        row=next(r for r in manifest['rows'] if r['path']=='state.db')
        archive=transaction/'preimage'/row['stored_path'];archive.chmod(0o600)
        archive.write_bytes(b'corrupt-fixture')
        before=hashlib.sha256((home/'state.db').read_bytes()).hexdigest()
        run(args+['rollback']+fields,expected=1)
        assert hashlib.sha256((home/'state.db').read_bytes()).hexdigest()==before and link.resolve()==C
        assert not (transaction/'failed-generation').exists()
        check('bad_preimage_rejected_before_mutating_current_state')
    else:
        run(args+['rollback']+fields)
        assert link.resolve()==OLD
        r=run(oldcmd+['read',str(OLD)],env_override=e)
        assert json.loads(r.stdout)['messages']==1
        check('restored_old_runtime_reads_actual_session_and_message')
print(json.dumps(dict(status='BUILDER_FIXTURE_BEHAVIORS_PASS',checks=len(checks),economic_evidence=0,live_provider_calls=0)))
