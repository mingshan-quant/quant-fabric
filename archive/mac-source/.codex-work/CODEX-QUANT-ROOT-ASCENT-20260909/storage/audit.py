#!/usr/bin/env python3
"""Read-only bounded host audit. Emit sanitized JSON to stdout; never mutate host."""
import datetime as dt
import hashlib
import json
import os
import pathlib
import platform
import re
import sqlite3
import subprocess
import sys
import time
import urllib.request
from collections import Counter

P = pathlib.Path
HUB = platform.system() == "Linux"
ROOT = P('/opt/quant-fabric') if HUB else P.cwd()
START = time.time()
OUT = {'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(), 'host': platform.node(),
       'root': str(ROOT), 'commands': [], 'errors': []}

def run(args, timeout=25):
    try:
        r = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=timeout)
        OUT['commands'].append({'argv': args, 'rc': r.returncode})
        return r.stdout
    except Exception as e:
        OUT['errors'].append({'argv': args, 'error': type(e).__name__})
        return ''

def read(p, limit=2*1024*1024):
    try:
        if P(p).stat().st_size > limit:
            return ''
        return P(p).read_text(errors='replace')
    except OSError:
        return ''

def meta(p):
    try:
        s = P(p).lstat()
        return {'path': str(p), 'size': s.st_size, 'allocated': s.st_blocks*512,
                'mtime_ns': s.st_mtime_ns, 'inode': s.st_ino, 'device': s.st_dev,
                'mode': oct(s.st_mode & 0o777), 'symlink': P(p).is_symlink()}
    except OSError:
        return {'path': str(p), 'missing': True}

def paths(text):
    return sorted(set(re.findall(r'/(?:opt/quant-fabric|usr/local/x-ui|etc/x-ui|var/lib/hk-access-node|root/\.cache|Users/[^/\s]+/Documents)/[A-Za-z0-9_./@+\-]+', text)))

def disk(p):
    s = os.statvfs(p)
    total = s.f_blocks*s.f_frsize
    used = (s.f_blocks-s.f_bfree)*s.f_frsize
    avail = s.f_bavail*s.f_frsize
    return {'total_bytes': total, 'used_bytes': used, 'available_bytes': avail,
            'reserved_bytes': (s.f_bfree-s.f_bavail)*s.f_frsize,
            'df_usage_percent': used/(used+avail)*100, 'inodes': s.f_files,
            'free_inodes': s.f_favail, 'inode_used_percent': (s.f_files-s.f_favail)/s.f_files*100 if s.f_files else None,
            'headroom_to_85_bytes': max(0, int(.85*(used+avail)-used)),
            'headroom_to_90_bytes': max(0, int(.9*(used+avail)-used))}

def du(base, depth=1):
    args = ['du','-x','-k', '--max-depth='+str(depth),str(base)] if HUB else ['du','-x','-k','-d',str(depth),str(base)]
    records = []
    for line in run(args, 75).splitlines():
        parts = line.split('\t',1)
        if len(parts)==2 and parts[0].isdigit():
            records.append({'path':parts[1], 'allocated_bytes': int(parts[0])*1024})
    return records

def bounded_files(bases, maximum=120000, seconds=40):
    result, n, stopped = [], 0, False
    begin=time.time()
    for base in bases:
        if not base.exists():
            continue
        device=base.stat().st_dev
        for parent, dirs, files in os.walk(base, followlinks=False):
            dirs[:] = [d for d in dirs if not (P(parent)/d).is_symlink() and (P(parent)/d).stat().st_dev==device]
            for name in files:
                p=P(parent)/name
                n+=1
                if n>maximum or time.time()-begin>seconds:
                    stopped=True
                    break
                m=meta(p)
                if not m.get('missing'):
                    result.append(m)
            if stopped: break
        if stopped: break
    return result, {'files_seen':n, 'truncated':stopped, 'seconds':round(time.time()-begin,3)}

OUT['disk_start']=disk(ROOT)
if HUB:
    identity={}
    for k in ('instance-id','region-id','eipv4'):
        try:
            with urllib.request.urlopen('http://100.100.100.200/latest/meta-data/'+k, timeout=3) as r:
                identity[k]=r.read(256).decode().strip()
        except Exception as e: identity[k]=type(e).__name__
    OUT['identity']=identity
    if platform.node()!='cloud-hub-01' or identity.get('instance-id')!='i-j6c5p1lit9c8w4oq4wlr' or identity.get('region-id')!='cn-hongkong':
        raise SystemExit('identity mismatch')
    OUT['running_services']=run(['systemctl','list-units','--type=service','--state=running','--no-pager','--no-legend']).splitlines()
    OUT['enabled_units']=run(['systemctl','list-unit-files','--state=enabled','--no-pager','--no-legend']).splitlines()
    OUT['timers']=run(['systemctl','list-timers','--all','--no-pager','--no-legend']).splitlines()
    OUT['listeners']=run(['ss','-H','-lntup']).splitlines()
    OUT['tcp_established_counts']=dict(Counter(line.split()[2].rsplit(':',1)[-1] for line in run(['ss','-H','-nt','state','established']).splitlines() if len(line.split())>=4))
    units=[]
    control=[]
    for p in sorted(P('/etc/systemd/system').rglob('*')):
        if p.is_file() and not p.is_symlink() and p.stat().st_size<1024*1024:
            t=read(p)
            if any(x in t.lower()+p.name.lower() for x in ('quant','hermes','x-ui','xray','nginx','dashboard','proxy','retention')):
                refs=paths(t)
                control.append((p,t))
                units.append({'path':str(p),'sha256':hashlib.sha256(t.encode()).hexdigest(),'references':refs,
                              'environment_keys':sorted(set(re.findall(r'(?:Environment=|\s)([A-Z][A-Z0-9_]+)=',t))),
                              'safe_directives':[l for l in t.splitlines() if l.startswith(('WorkingDirectory=','EnvironmentFile=','OnCalendar=','OnUnitActiveSec=','Persistent=','ExecStart=','ExecStartPre=')) and not l.startswith(('ExecStart=','ExecStartPre='))]})
    OUT['unit_references']=units
    cron=[]
    for base in (P('/etc/cron.d'),P('/var/spool/cron')):
        if base.exists():
            for p in base.iterdir():
                if p.is_file():
                    t=read(p); control.append((p,t))
                    cron.append({'path':str(p),'references':paths(t),'noncomment_lines':sum(bool(l.strip()) and not l.lstrip().startswith('#') for l in t.splitlines())})
    p=ROOT/'09_configs/hermes/cron/jobs.json'
    try:
        jobs=json.loads(read(p)).get('jobs',[])
        OUT['hermes_jobs']=[{k:j.get(k) for k in ('id','name','enabled','schedule','script','last_run_at','last_status','next_run_at')} for j in jobs]
        for j in jobs:
            if j.get('enabled') and j.get('script'):
                q=ROOT/'09_configs/hermes/scripts'/j['script']
                control.append((q,read(q)))
    except Exception as e: OUT['errors'].append({'jobs':type(e).__name__})
    OUT['cron']=cron
    OUT['controls']=[{'path':str(p),'references':paths(t)} for p,t in control]
    procs=[]; openrefs=[]; envs=[]
    for proc in P('/proc').glob('[0-9]*'):
        try:
            exe=os.readlink(proc/'exe'); cwd=os.readlink(proc/'cwd'); comm=read(proc/'comm').strip()
            cmd=(proc/'cmdline').read_bytes().decode(errors='replace')
        except OSError: continue
        relevant=any(x in exe+cwd+cmd for x in ('quant-fabric','x-ui','xray','nginx','proxy','dashboard','frp','sing-box','tailscale','clash'))
        if relevant:
            procs.append({'pid':int(proc.name),'comm':comm,'exe':exe,'cwd':cwd,'argv_paths':paths(cmd)})
            try:
                entries=(proc/'environ').read_bytes().decode(errors='replace').split('\0')
                envs.append({'pid':int(proc.name),'keys':sorted(e.split('=',1)[0] for e in entries if '=' in e),
                             'path_references':paths('\n'.join(e.split('=',1)[1] for e in entries if '=' in e and e.split('=',1)[0] in ('PATH','VIRTUAL_ENV','PYTHONPATH','HERMES_HOME','XDG_CACHE_HOME','UV_CACHE_DIR')))})
            except OSError: pass
        try:
            for fd in (proc/'fd').iterdir():
                try: target=os.readlink(fd)
                except OSError: continue
                if target.startswith(('/opt/quant-fabric/','/root/.cache/','/usr/local/x-ui/','/etc/x-ui/','/var/lib/hk-access-node/')) or ' (deleted)' in target:
                    size=0
                    try: size=fd.stat().st_size
                    except OSError: pass
                    openrefs.append({'pid':int(proc.name),'comm':comm,'path':target,'size':size})
        except OSError: pass
    OUT['processes']=procs; OUT['process_environment_keys']=envs; OUT['open_files']=openrefs
    OUT['disk_groups']=sum((du(p) for p in (ROOT,P('/root/.cache'),P('/var/log'),P('/var/cache'),P('/var/lib/hk-access-node'),P('/usr/local/x-ui'),P('/etc/x-ui'))),[])
    OUT['root_groups']=du(P('/'))
    OUT['detail_groups']=sum((du(p,2) for p in (ROOT/'06_services',ROOT/'08_backups',P('/var/cache/dnf'))),[])
    OUT['journal_usage']=run(['journalctl','--disk-usage']).strip()
    OUT['mounts']=run(['findmnt','-rn','-o','TARGET,SOURCE,FSTYPE,OPTIONS']).splitlines()
    files,coverage=bounded_files([ROOT/'05_logs',ROOT/'08_backups',P('/root/.cache'),P('/var/cache'),P('/var/lib/hk-access-node')])
    OUT['file_scan_coverage']=coverage
    OUT['top_files']=sorted(files,key=lambda x:x.get('allocated',0),reverse=True)[:100]
    classes={}
    for base in (ROOT/'05_logs',ROOT/'08_backups',P('/root/.cache'),P('/var/cache'),P('/var/lib/hk-access-node')):
        subset=[f for f in files if f['path'].startswith(str(base)+'/')]
        classes[str(base)]={'count':len(subset),'allocated':sum(f['allocated'] for f in subset),'apparent':sum(f['size'] for f in subset),
            'mtime_last_24h_apparent':sum(f['size'] for f in subset if time.time()-f['mtime_ns']/1e9<86400),
            'mtime_older_14d_allocated':sum(f['allocated'] for f in subset if time.time()-f['mtime_ns']/1e9>14*86400)}
    OUT['file_classes']=classes
    OUT['retention_sources']=[]
    for base in (ROOT/'10_scripts',P('/etc/logrotate.d'),P('/etc/systemd/journald.conf.d')):
        if not base.exists(): continue
        for p in base.iterdir():
            if p.is_file() and re.search('retention|maintenance|capacity|storage|cleanup|hk-access|quant',p.name,re.I):
                t=read(p)
                OUT['retention_sources'].append({**meta(p),'sha256':hashlib.sha256(t.encode()).hexdigest(),
                    'policy_lines':[{'line':i,'text':l[:240]} for i,l in enumerate(t.splitlines(),1) if re.search(r'85|90|reserve|inode|disk_usage|rglob|retention|[0-9]+\s*\*\s*86400|rotate |maxsize|SystemMaxUse|SystemKeepFree',l,re.I) and not re.search('token|password|secret|key=',l,re.I)]})
    OUT['journald_policy']=[l for l in read('/etc/systemd/journald.conf').splitlines() if l and not l.startswith('#')]
    OUT['policy_search']=[]
    for base in (ROOT/'10_scripts',ROOT/'09_configs/hermes/scripts',ROOT/'06_services/cloud-hub-api'):
        if not base.exists(): continue
        for p in base.iterdir():
            if not p.is_file() or p.suffix not in ('.py','.sh') or p.stat().st_size>4*1024*1024: continue
            t=read(p,4*1024*1024)
            found=[{'line':i,'text':l[:240]} for i,l in enumerate(t.splitlines(),1)
                   if re.search(r'disk_usage|disk[_ ](?:percent|pressure|free|used)|statvfs|f_bavail|inode|85|90|retention|reserve|vacuum-size',l,re.I)
                   and not re.search(r'password|secret|token|api.?key',l,re.I)]
            if found: OUT['policy_search'].append({'path':str(p),'sha256':hashlib.sha256(t.encode()).hexdigest(),'lines':found})
    OUT['runtime_symlinks']=[]
    for base in (ROOT/'06_services/hermes',ROOT/'06_services/freqtrade',ROOT/'06_services/cloud-hub-api'):
        if base.exists():
            for p in base.iterdir():
                if p.is_symlink(): OUT['runtime_symlinks'].append({'path':str(p),'target':str(p.resolve())})
    OUT['xray_unit']=run(['systemctl','show','x-ui.service','-p','LoadState','-p','ActiveState','-p','FragmentPath']).splitlines()
    OUT['xray_paths']=[meta(p) for p in ('/usr/local/x-ui','/etc/x-ui','/var/lib/hk-access-node','/etc/logrotate.d/hk-access-node-x-ui')]
    # Read-only SQLite; only usage counters, never credentials or client identifiers.
    db=P('/etc/x-ui/x-ui.db')
    OUT['xray_db']=meta(db)
    try:
        c=sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True,timeout=2)
        tables={r[0] for r in c.execute("select name from sqlite_master where type='table'")}
        info={}
        for table in ('inbounds','client_traffics'):
            if table not in tables: continue
            columns={r[1] for r in c.execute('pragma table_info('+table+')')}
            selected=[k for k in ('up','down','total','enable','last_online','port','listen','protocol') if k in columns]
            info[table]=[dict(zip(selected,row)) for row in c.execute('select '+','.join('"'+k+'"' for k in selected)+' from '+table)]
        c.close(); OUT['xray_usage']=info
    except Exception as e: OUT['xray_usage_error']=type(e).__name__
else:
    OUT['disk_groups']=du(ROOT)
    OUT['process_commands']=run(['ps','-axo','pid=,comm=']).splitlines()
    raw=run(['lsof','-nP','-Fpcn'],45)
    refs=[]; pid=None; comm=None
    for l in raw.splitlines():
        if l.startswith('p'): pid=l[1:]
        elif l.startswith('c'): comm=l[1:]
        elif l.startswith('n') and l[1:].startswith(str(ROOT)):
            refs.append({'pid':pid,'comm':comm,'path':l[1:]})
    OUT['open_files']=refs
    OUT['listeners']=run(['lsof','-nP','-iTCP','-sTCP:LISTEN','-Fpcn']).splitlines()
    launch=[]
    import plistlib
    for base in (P.home()/'Library/LaunchAgents',P('/Library/LaunchAgents'),P('/Library/LaunchDaemons')):
        if not base.exists(): continue
        for p in base.glob('*.plist'):
            try:
                obj=plistlib.loads(p.read_bytes()); args=obj.get('ProgramArguments',[])
                launch.append({'path':str(p),'label':obj.get('Label'),'program':obj.get('Program',args[0] if args else None),
                               'references':paths('\n'.join(str(a) for a in args)), 'working_directory':obj.get('WorkingDirectory'),
                               'env_keys':sorted(obj.get('EnvironmentVariables',{})), 'run_at_load':obj.get('RunAtLoad'),
                               'keep_alive':obj.get('KeepAlive'),'start_interval':obj.get('StartInterval')})
            except Exception as e: OUT['errors'].append({'plist':str(p),'error':type(e).__name__})
    OUT['launch_agents']=launch
    OUT['launchctl_labels']=[l for l in run(['launchctl','list']).splitlines() if re.search('quant|dashboard|proxy|vpn|shadowrocket|hermes|clash|tailscale',l,re.I)]
    cr=run(['crontab','-l']); OUT['crontab']={'noncomment_lines':sum(bool(l.strip()) and not l.lstrip().startswith('#') for l in cr.splitlines()),'references':paths(cr)}
    files,coverage=bounded_files([ROOT],maximum=180000,seconds=70)
    OUT['file_scan_coverage']=coverage
    OUT['top_files']=sorted(files,key=lambda x:x.get('allocated',0),reverse=True)[:100]
    OUT['cache_files']=[f for f in files if '/__pycache__/' in f['path'] and f['path'].endswith('.pyc')]
    OUT['dashboard_groups']=[x for x in OUT['disk_groups'] if 'dashboard' in x['path']]
OUT['disk_end']=disk(ROOT)
OUT['elapsed_seconds']=round(time.time()-START,3)
print(json.dumps(OUT,indent=2,sort_keys=True))
