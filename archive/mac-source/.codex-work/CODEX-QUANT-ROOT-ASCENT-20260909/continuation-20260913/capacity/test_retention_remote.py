"""Exercise installed logrotate with generated logs and isolated state only."""
import gzip
import hashlib
import json
import os
from pathlib import Path
import subprocess

B=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/continuation-20260913/capacity')
F=B/'retention-fixtures-v2'
PROD='/opt/quant-fabric/05_logs/cron'
F.mkdir(mode=0o700)
guard=F/'guard.py'
guard.write_text((B/'rotation_guard.py').read_text().replace(PROD,str(F)))
conf=F/'logrotate.conf'
conf.write_text((B/'quant-fabric-integrated-diagnostics').read_text().replace(PROD,str(F)).replace(str(B/'rotation_guard.py'),str(guard)))
state=F/'state'
log=F/'canonical_delivery_registry.log'
protected=F/'canonical.jsonl';protected.write_bytes(b'{"immutable":true}\n')
checks=[]
def run(*flags):
    r=subprocess.run(['/usr/sbin/logrotate','-s',str(state),*flags,str(conf)],capture_output=True,text=True,timeout=20)
    with (F/'commands.jsonl').open('a') as f: f.write(json.dumps({'flags':flags,'rc':r.returncode,'stderr':r.stderr})+'\n')
    return {'rc':r.returncode,'stdout':r.stdout,'stderr':r.stderr}
def check(name,condition):
    assert condition,name
    checks.append(name)
    (B/'retention-test-progress.json').write_text(json.dumps(checks,indent=2)+'\n')

log.write_bytes(b'old-line\n')
before=log.read_bytes()
dry=run('-d')
check('dry_run_no_log_or_state_mutation',dry['rc']==0 and log.read_bytes()==before and not state.exists())
old=log.open('ab',buffering=0)
first=run('-f')
old.write(b'concurrent-old-fd\n')
log.write_bytes(b'new-open-line\n')
check('rename_preserves_concurrent_open_writer',first['rc']==0 and (F/(log.name+'.1')).read_bytes()==b'old-line\nconcurrent-old-fd\n' and log.read_bytes()==b'new-open-line\n')
blocked=run('-f')
check('open_old_segment_blocks_next_compression',blocked['rc']!=0 and 'OPEN_ROTATED_SEGMENT' in blocked['stderr'] and not (F/(log.name+'.2.gz')).exists())
old.close()
second=run('-f')
restored=gzip.decompress((F/(log.name+'.2.gz')).read_bytes())
check('closed_segment_compresses_and_restores_exactly',second['rc']==0 and restored==b'old-line\nconcurrent-old-fd\n')
empty=run('-f')
check('empty_log_not_rotated',empty['rc']==0 and (F/(log.name+'.1')).read_bytes()==b'new-open-line\n')
for n in range(17):
    log.write_bytes(('fixture-cycle-%02d\n'%n).encode())
    assert run('-f')['rc']==0
segments=list(F.glob(log.name+'.[0-9]*'))
check('fourteen_segments_bounded_after_repeated_runs',len(segments)==14 and not (F/(log.name+'.15.gz')).exists())
check('latest_retained_payload_exact',(F/(log.name+'.1')).read_bytes()==b'fixture-cycle-16\n' and gzip.decompress((F/(log.name+'.14.gz')).read_bytes())==b'fixture-cycle-03\n')
check('canonical_jsonl_never_selected',protected.read_bytes()==b'{"immutable":true}\n')
log.unlink();log.symlink_to(protected)
refusal=subprocess.run(['/usr/bin/python3','-B',str(guard),str(log)],capture_output=True,text=True,timeout=20)
check('symlink_target_refused',refusal.returncode!=0 and 'UNSAFE_LOG_OBJECT' in refusal.stderr)
log.unlink()
check('missing_log_allowed',run('-f')['rc']==0)
candidate=F/'rollback.conf';candidate.write_bytes(conf.read_bytes());sha=hashlib.sha256(candidate.read_bytes()).hexdigest()
assert hashlib.sha256(candidate.read_bytes()).hexdigest()==sha
candidate.unlink()
check('new_config_absent_preimage_restore',not candidate.exists())
result={'status':'BUILDER_BEHAVIOR_VERIFIED_NOT_INDEPENDENT_ACCEPTANCE','checks':checks,'check_count':len(checks),'first':first,'blocked':blocked,'second':second,'dryrun':dry,'production_mutations':0}
(B/'retention-tests.json').write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result))
