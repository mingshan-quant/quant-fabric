"""Bounded read-only morning/report ownership audit; no replay or notification."""
from run_remote import HERE, remote

code = (HERE / 'remote_capacity.py').read_text().split("if __name__ == '__main__':")[0]
code += r'''
import sqlite3
identity()
R = Path('/opt/quant-fabric')
Q = R / '04_reports/operating_daily/qf-daily-20260912-bj0600'
def read(p):
    assert p.stat().st_size < 200000
    return json.loads(p.read_bytes())
def selected(d, names):
    return {k: d.get(k) for k in names}
pointer = read(Q / 'current.json')
report = read(Q / pointer['json']['path'])
assert digest(Q / pointer['json']['path']) == pointer['json']['sha256']
assert digest(Q / pointer['md']['path']) == pointer['md']['sha256']
seal = read(Q / 'seal.json')
delivery = read(Q / 'delivery.json')
# Approval/chat destination IDs and provider payloads are intentionally excluded.
safe_delivery = {k: v for k, v in delivery.items() if k in {
    'status', 'report_id', 'revision', 'scheduled_at', 'started_at', 'sent_at', 'finished_at',
    'content_sha256', 'message_sha256', 'json_sha256', 'md_sha256', 'source_identity',
    'attempts', 'job_id', 'delivery_id', 'execution_id', 'receipt_id', 'intent_id', 'confirmed_sent_at'}}
jobs = read(R / '09_configs/hermes/cron/jobs.json')
rows = jobs.get('jobs', []) if isinstance(jobs, dict) else jobs
jobs_out = []
ids = []
for job in rows:
    if job.get('id') == 'fa3182fe5911' or 'evolution-sentinel' in job.get('name', ''):
        jobs_out.append(selected(job, ['id','name','enabled','state','schedule','script','no_agent','last_run_at',
                                     'last_status','last_error','next_run_at']))
        ids.append(job['id'])
db = sqlite3.connect('file:' + str(R / '09_configs/hermes/cron/executions.db') + '?mode=ro', uri=True)
db.row_factory = sqlite3.Row
tables = [r[0] for r in db.execute("select name from sqlite_master where type='table'")]
executions = {}
for table in tables:
    columns = [r[1] for r in db.execute('pragma table_info("' + table.replace('"','""') + '")')]
    if 'job_id' not in columns:
        continue
    allowed = [c for c in ('id','execution_id','job_id','status','started_at','finished_at','exit_code',
                          'delivered','delivery_status','created_at','output_path','output_ref') if c in columns]
    sql = 'select ' + ','.join('"'+c+'"' for c in allowed) + ' from "'+table+'" where job_id in ('+','.join('?' for _ in ids)+') order by rowid desc limit 8'
    executions[table] = [dict(r) for r in db.execute(sql, ids)]
db.close()
ledger_tails = []
for name in ('daily_five_dimension_delta.jsonl', 'daily_five_dimension_snapshot.jsonl',
             'profit_evolution_trace.jsonl','self_growth_decision.jsonl','worker_value_trace.jsonl'):
    p = R / '14_ledgers' / name
    with p.open('rb') as f:
        f.seek(max(0, p.stat().st_size - 65536))
        raw = f.read().splitlines()[-1]
    row = json.loads(raw)
    ledger_tails.append({'path': str(p), 'last_line_sha256': hashlib.sha256(raw).hexdigest(),
                         **selected(row,['event','date','generated_at','source_file'])})
refs=[]
for root in [R/'09_configs/hermes/scripts',R/'10_scripts']:
    for p in root.rglob('*'):
        if p.suffix not in ('.py','.sh') or not p.is_file() or p.is_symlink() or p.stat().st_size > 300000:
            continue
        lines = p.read_text(errors='replace').splitlines()
        hits=[{'line': i+1,'text': line[:280]} for i,line in enumerate(lines)
              if any(key in line for key in ('daily_evolution_organ', 'daily_five_dimension_', 'evolution_sentinel'))]
        if hits:
            refs.append({'path': str(p),'sha256':digest(p),'hits':hits[:20]})
snapshot_source = (R/'10_scripts/reporting_snapshot.py').read_text()
reporting_refs = [{'line': i+1,'text':line} for i,line in enumerate(snapshot_source.splitlines())
                  if any(x in line for x in ('DEVELOPMENT_TASKS','root-ascent-20260909-', 'CURRENT_MISSION_EXPOSED', 'OTHER_SCOPES','task_type'))]
result = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'mode':'READ_ONLY_NO_REPORT_REGENERATION',
          'report_pointer':pointer, 'report_identity_hashes_verified':True,'seal':seal,
          'report':selected(report,['schema_version','status','window','scheduled_at','as_of','generated_at','source_observed_at',
                     'implementation_gaps','coverage_scope','coverage_complete','metrics','changes','corrections']),
          'delivery':safe_delivery, 'delivery_keys':sorted(delivery),
          'delivery_message_md_sha256':digest(Q/'delivery_message.md'),
          'same_sealed_md_delivered':digest(Q/'delivery_message.md') == pointer['md']['sha256'],
          'root_cron': [l for l in subprocess.check_output(['crontab','-l'],text=True).splitlines() if 'daily_report.sh' in l],
          'jobs': jobs_out,'executions':executions,'ledger_tails':ledger_tails,'consumer_producer_refs':refs,
          'reporting_reader': {'path': str(R/'10_scripts/reporting_snapshot.py'),'sha256':digest(R/'10_scripts/reporting_snapshot.py'),'lines':reporting_refs},
          'current_scope_finding':'Current morning reader hard-codes seven exposed development task IDs; blind Discovery is not in its admitted scope. -003 occurred after this morning cutoff, so its absence from today report is temporally correct; next-window coverage remains incomplete.',
          'watchdog_migration_gap':'Current daily wrapper no longer calls daily_evolution_organ; watchdog still checks five old output ledgers. No formal retirement/redirect was located in this bounded current script/schedule surface; do not infer global absence of a migration artifact.',
          'production_changes':False,'canonical_acceptance':False}
save('morning-watchdog-audit.json', result)
print(json.dumps(result))
'''
r = remote(code, 'morning-watchdog-readback.json', show=False)
assert r.returncode == 0
import json
data = json.loads(r.stdout)
print(json.dumps({k: data[k] for k in ('at','report','delivery','same_sealed_md_delivered','root_cron','jobs','executions','ledger_tails','current_scope_finding','watchdog_migration_gap')},ensure_ascii=False))
