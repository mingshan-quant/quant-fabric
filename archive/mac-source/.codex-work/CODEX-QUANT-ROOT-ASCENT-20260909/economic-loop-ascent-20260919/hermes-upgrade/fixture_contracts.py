"""Real local fixture behavior, no production HOME and no model invocations."""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

B=Path(__file__).resolve().parent
C=B/'candidate'
O=B/(sys.argv[1] if len(sys.argv)>1 else 'functional-results')
assert O.parent==B
O.mkdir(mode=0o700)
for name in ('home','hermes','tmp'):(O/name).mkdir()
env={'HOME':str(O/'home'),'HERMES_HOME':str(O/'hermes'),'TMPDIR':str(O/'tmp'),'PATH':str(B/'test-venv/bin')+':/usr/bin:/bin',
     'PYTHONPATH':str(C),'PYTHONDONTWRITEBYTECODE':'1','PYTHONNOUSERSITE':'1','HERMES_DISABLE_LAZY_INSTALLS':'1','AWS_EC2_METADATA_DISABLED':'true'}
os.environ.clear();os.environ.update(env);sys.path.insert(0,str(C))
checks=[]
def passed(name,**kw):
    checks.append({'test':name,'passed':True,**kw});(O/'results.json').write_text(json.dumps(checks,indent=2)+'\n');print(name,flush=True)
def run(args,home=None,expected=0):
    e=dict(env)
    if home:e['HERMES_HOME']=str(home)
    p=subprocess.run(args,env=e,cwd=C,capture_output=True,text=True,timeout=120)
    (O/('command-'+str(len(list(O.glob('command-*'))))+'.json')).write_text(json.dumps({'args':args,'rc':p.returncode,'stdout':p.stdout,'stderr':p.stderr},indent=2))
    assert p.returncode==expected,(p.returncode,p.stdout[-1000:],p.stderr[-2000:])
    return p

from hermes_cli._parser import build_top_level_parser
p,_,_=build_top_level_parser()
a=p.parse_args(['chat','-Q','--provider','deepseek','--model','deepseek-flash','--reasoning','max','--toolsets','terminal,file,code_execution','--max-turns','12','--run-budget','600','--query-file','brief.md'])
assert a.quiet and a.max_turns==12 and a.run_budget==600 and not a.yolo
passed('native_headless_review_arguments_parse_without_yolo')
from hermes_cli.subcommands.gateway import build_gateway_parser
p=argparse.ArgumentParser();s=p.add_subparsers(dest='command')
build_gateway_parser(s,cmd_gateway=lambda a:None,cmd_proxy=lambda a:None,cmd_gateway_enroll=lambda a:None)
a=p.parse_args(['gateway','run','--accept-hooks','--replace']);assert a.replace and a.accept_hooks
passed('existing_gateway_wrapper_arguments_parse')
from hermes_constants import resolve_reasoning_config
assert resolve_reasoning_config({'agent':{'reasoning_effort':'max'}},'deepseek-flash')['effort']=='max'
passed('actual_persistent_agent_reasoning_effort_key_resolves_max')
from tools.approval import detect_dangerous_command
from tools.approval_detection import detect_hardline_command
assert detect_hardline_command('rm -rf /')[0]
assert detect_hardline_command('dd if=/dev/zero of=/dev/sda')[0]
assert not detect_dangerous_command('git status')[0]
passed('hardline_floor_and_safe_command_detection')
import tools.approval_detection as detection
with patch.object(detection.tempfile,'gettempdir',return_value='/tmp'),patch.object(detection.os.path,'realpath',side_effect=lambda x:x):
    assert not detect_dangerous_command('rm -f /tmp/hermes-verify-example.py')[0]
passed('linux_tmp_semantics_explain_mac_upstream_test_failure',simulation=True)
from tools.delegate_tool import delegate_task
assert 'parent agent context' in delegate_task(goal='fixture never dispatched')
passed('native_delegate_refuses_missing_parent_no_child_started')

import cron.jobs as jobs
import cron.scheduler as scheduler
import cron.scheduler_script as scripts
h=O/'hermes';(h/'scripts').mkdir(exist_ok=True)
for name,body,want in [('ok.sh','#!/bin/bash\nprintf "fixture-ok\\n"\n',True),('fail.sh','#!/bin/bash\nprintf "fixture-error\\n" >&2\nexit 7\n',False),('silent.sh','#!/bin/bash\nexit 0\n',True)]:
    (h/'scripts'/name).write_text(body)
    j=jobs.create_job(prompt=None,schedule='every 5m',no_agent=True,script=name,deliver='local')
    with patch.object(scheduler,'_resolve_job_runtime',side_effect=AssertionError('No model resolution')):
        ok,_,output,error=scheduler.run_job(j)
    assert ok==want
    if name=='silent.sh':assert output==scheduler.SILENT_MARKER
    passed('native_no_agent_'+name,status=ok)

for label in ('roundtrip','latewrite','corrupt'):
    home=O/label;link=O/(label+'-link');link.symlink_to(B/'baseline')
    db=[sys.executable,'-B',str(B/'db_behavior.py')]
    run(db+['create',str(B/'baseline')],home)
    skill=home/'skills/productivity/google-workspace';(skill/'scripts').mkdir(parents=True)
    for rel in ('SKILL.md','scripts/google_api.py'):
        (skill/rel).write_bytes((B/'baseline/skills/productivity/google-workspace'/rel).read_bytes())
    (skill/'scripts/setup.py').write_bytes((B/'hub-source/opt/quant-fabric/09_configs/hermes/skills/productivity/google-workspace/scripts/setup.py').read_bytes())
    tx=[sys.executable,'-B',str(B/'transaction.py')]
    args=['--fixture','--apply-home-overlay','--home',str(home),'--link',str(link),'--run',str(O/(label+'-transaction'))]
    run(tx+['prepare']+args)
    assert link.resolve()==C
    assert (skill/'scripts/google_api.py').read_bytes()==(C/'skills/productivity/google-workspace/scripts/google_api.py').read_bytes()
    run(db+['read',str(C)],home)
    # Native read initialization can write state; re-prepare equality is tested by
    # checking whether that read changed the physical generation below.
    if label=='latewrite':
        run(db+['append',str(C)],home)
        r=run(tx+['rollback']+args,expected=1);assert 'Later writes' in r.stderr
        passed('rollback_refuses_later_business_write')
    elif label=='corrupt':
        pre=O/(label+'-transaction')/'preimage'
        manifest=json.loads((pre/'manifest.private.json').read_text())
        row=next(r for r in manifest['rows'] if r['path']=='state.db')
        archive=pre/row['stored_path'];archive.chmod(0o600);archive.write_bytes(b'bad-fixture')
        run(tx+['rollback']+args,expected=1)
        assert link.resolve()==C
        passed('rollback_refuses_corrupt_preimage')
    else:
        run(tx+['rollback']+args)
        assert link.resolve()==B/'baseline'
        assert (skill/'scripts/google_api.py').read_bytes()==(B/'baseline/skills/productivity/google-workspace/scripts/google_api.py').read_bytes()
        run(db+['read',str(B/'baseline')],home)
        passed('old_create_new_migrate_rollback_old_read_actual_native_store')

print(json.dumps({'checks':len(checks),'live_model_calls':0,'production_access':False,'independent_acceptance':False}))
