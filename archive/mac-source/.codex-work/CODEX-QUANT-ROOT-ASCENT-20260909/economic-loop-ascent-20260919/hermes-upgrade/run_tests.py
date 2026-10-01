"""Run each native fixture file separately under an OS-level network deny."""
import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

B=Path(__file__).resolve().parent
C=Path(os.environ.get('QF_CANDIDATE_ROOT',str(B/'candidate'))).resolve()
TESTS=[
 'tests/gateway/test_qqbot.py',
 'tests/gateway/test_qqbot_scope_paths.py',
 'tests/gateway/test_qqbot_credential_isolation.py',
 'tests/cron/test_cron_profile_isolation.py',
 'tests/cron/test_upgrade_module_skew.py',
 'tests/cron/test_cron_multiplex_profile_route_preflight.py',
 'tests/hermes_state/test_shared_session_db_registry.py',
 'tests/hermes_state/test_hermes_state_readonly_preflight.py',
 'tests/hermes_state/test_writer_conn_thread_safety.py',
 'tests/plugins/model_providers/test_deepseek_profile.py',
 'tests/agent/test_deepseek_reasoning_content_echo.py',
 'tests/tools/test_approval.py',
 'tests/tools/test_cron_approval_mode.py',
 'tests/tools/test_approval_deny_rules.py',
 'tests/tools/test_approval_timeout_overflow.py',
 'tests/hermes_cli/test_cli_approval_ui.py',
]

def main():
    name=sys.argv[1]
    assert name.replace('-','').isalnum()
    out=B/name;out.mkdir(mode=0o700)
    for n in ('home','hermes','tmp'):(out/n).mkdir()
    env={'HOME':str(out/'home'),'HERMES_HOME':str(out/'hermes'),'TMPDIR':str(out/'tmp'),
         'PATH':str(Path(sys.executable).parent)+':/usr/bin:/bin','PYTHONDONTWRITEBYTECODE':'1','PYTHONNOUSERSITE':'1',
         'HERMES_DISABLE_LAZY_INSTALLS':'1','AWS_EC2_METADATA_DISABLED':'true','TZ':'UTC','LANG':'en_US.UTF-8',
         'PYTHONHASHSEED':'0','PYTHONPATH':str(C)}
    deny='(version 1) (allow default) (deny network*)'
    guard=['/usr/bin/sandbox-exec','-p',deny] if sys.platform=='darwin' else ['unshare','--net','--fork']
    probe=subprocess.run(guard+[sys.executable,'-c',
        'import socket; s=socket.socket(); s.settimeout(2); s.connect(("1.1.1.1",443))'],env=env,capture_output=True,text=True)
    assert probe.returncode!=0 and 'Traceback' in probe.stderr and any(s in probe.stderr for s in ('Operation not permitted','Network is unreachable')),probe.stderr
    (out/'network-deny.json').write_text(json.dumps({'verified':True,'probe_rc':probe.returncode,'stderr':probe.stderr},indent=2))
    results=[]
    selected=TESTS
    if len(sys.argv)>2 and sys.argv[2]=='integration':
        selected=[
          'tests/tools/test_single_query_approval_mode.py',
          'tests/tools/test_delegate.py',
          'tests/tools/test_delegate_toolset_scope.py',
          'tests/tools/test_delegate_timeout_cleanup.py',
          'tests/skills/test_google_workspace_api.py',
          'tests/skills/test_google_workspace_credential_files.py',
        ]
    for i,test in enumerate(selected):
        start=time.monotonic();xml=out/f'{i}.xml';log=out/f'{i}.log'
        cmd=guard+[sys.executable,'-B','-m','pytest','-q','--disable-warnings','--tb=short',
             '-o','cache_dir='+str(out/'pytest-cache'),'--basetemp',str(out/f'tmp-{i}'),'--junitxml',str(xml),test]
        with log.open('wb') as f:
            try:r=subprocess.run(cmd,cwd=C,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=120);rc=r.returncode
            except subprocess.TimeoutExpired:rc=124
        counts={}
        if xml.exists():
            suites=ET.parse(xml).getroot().findall('testsuite')
            counts={k:sum(int(s.attrib.get(k,0)) for s in suites) for k in ('tests','failures','errors','skipped')}
        row={'test':test,'rc':rc,'seconds':round(time.monotonic()-start,2),'counts':counts}
        results.append(row);print(json.dumps(row),flush=True)
        (out/'results.json').write_text(json.dumps({'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
             'scope':'Builder fixtures, '+sys.platform+' Python '+sys.version,'network':guard,'results':results},indent=2)+'\n')
    return int(any(r['rc']!=0 for r in results))

if __name__=='__main__':sys.exit(main())
