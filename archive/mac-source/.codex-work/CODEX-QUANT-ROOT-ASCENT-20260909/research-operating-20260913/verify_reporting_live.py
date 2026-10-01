"""Read-only deployed producer/consumer smoke, never seal or send a report."""
import json
from context import B, run, save, stage_files

code = r'''
from pathlib import Path
import datetime,hashlib,json,subprocess,sys,time
R=Path('/opt/quant-fabric');sys.path.insert(0,str(R/'10_scripts'))
from reporting_snapshot import collect_snapshot,window_for
from operating_report import project_report,render_markdown
from evolution_sentinel import evaluate
now=datetime.datetime.now(datetime.timezone.utc)
end=now.astimezone(datetime.timezone(datetime.timedelta(hours=8))).replace(hour=6,minute=0,second=0,microsecond=0)
if end>now:end-=datetime.timedelta(days=1)
before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in
 (R/'04_reports/operating_daily/qf-daily-20260913-bj0600').rglob('*') if p.is_file()}
start=time.monotonic();snap=collect_snapshot(R,window_end=end,observed_at=now)
report=project_report(snap,as_of=end,generated_at=now);md=render_markdown(report)
monitor=evaluate(R,now)
after={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in
 (R/'04_reports/operating_daily/qf-daily-20260913-bj0600').rglob('*') if p.is_file()}
assert before==after
print(json.dumps({'at':now.isoformat(),'seconds':time.monotonic()-start,'report':report,
 'markdown':md,'monitor':monitor,'sealed_report_unchanged':before,'no_report_sealed':True,
 'no_notification_sent':True,'no_economic_execution':True},ensure_ascii=False))
'''
if __name__ == '__main__':
    result=run(code,120)
    p=save('report-evolution-live-smoke.json',result)
    stage_files([p])
    print(json.dumps({k:v for k,v in result.items() if k not in ('report','markdown','sealed_report_unchanged')}))
