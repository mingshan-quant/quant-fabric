"""Candidate Main-only bounded cold adapter; inert import and no CLI.

This is not an issuer, service or new actuator. It extracts only the already
executed original probe primitives and adds the reviewed R3/386 preconditions
from the exact forward prepare module. No strategy child or parent is started.
"""
from dataclasses import asdict,replace
from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace
import ast,errno,fcntl,hashlib,json,os,re,sqlite3,stat,subprocess,sys,time

ORIGINAL={'bytes':41450,'sha256':'adbab0f5a03f93b1a0beb23f1d1d650e8762d64d83c37ee59e39cd429d4a19d7'}
NODES=frozenset(('need','digest','now','read_file','read_command','uid_processes',
 'exclusive','save','proc_raw','reject_packets','LOW_PROBE','ROOT_LAUNCH','probe_argv',
 'decode_probe','validate_probe','encoded','call','firewall_snapshot','probe_unit','prove_probe_stopped'))
def need(value,reason):
    if not value:raise ValueError(reason)
def pin(raw):return {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}

def assemble_original_low_probe(tree,ns):
    """Reuse only the pinned original root_main's pure LOW_PROBE assembly.

    No root_main/context/lock/start code is installed or called. The source pin
    is checked by load_original_tools before this exact AST range is selected.
    """
    extension=[n for n in tree.body if isinstance(n,ast.Assign)and len(n.targets)==1
      and isinstance(n.targets[0],ast.Name)and n.targets[0].id=='SUPPORT_EXTENSION']
    mains=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='root_main']
    need(len(extension)==len(mains)==1,'ORIGINAL_PURE_PROBE_ASSEMBLY_SOURCE')
    body=mains[0].body
    first=[i for i,n in enumerate(body)if isinstance(n,ast.Assign)and len(n.targets)==1
      and isinstance(n.targets[0],ast.Name)and n.targets[0].id=='LOW_PROBE']
    last=[i for i,n in enumerate(body)if isinstance(n,ast.Assign)and len(n.targets)==1
      and isinstance(n.targets[0],ast.Name)and n.targets[0].id=='lock']
    need(len(first)==2 and len(last)==1 and first[-1]+1==last[0],
      'ORIGINAL_PURE_PROBE_ASSEMBLY_RANGE')
    pure=body[first[0]:last[0]]
    need(len(pure)==8 and all(isinstance(n,(ast.Assign,ast.Expr))for n in pure),
      'ORIGINAL_EIGHT_PURE_PROBE_STATEMENTS')
    exec(compile(ast.Module(body=extension+pure,type_ignores=[]),
      '<pinned original pure LOW_PROBE assembly>','exec'),ns)
    compile(ns['LOW_PROBE'],'<assembled original low-UID probe>','exec')
    return ns

def load_original_tools(raw,*,release,package,run,strict_cgroup_members):
    """No old context/stage03/flat/status rewrites are loaded or called."""
    need(pin(raw)==ORIGINAL,'EXACT_ORIGINAL_PROBE_SOURCE')
    need(callable(strict_cgroup_members),'REVIEWED_STRICT_CGROUP_READER_REQUIRED')
    release=Path(release)
    need(release.parent==Path('/opt/quant-fabric/06_services/research-executor-v1/releases')
      and re.fullmatch('[0-9a-f]{40}',release.name)and re.fullmatch('[0-9a-f]{64}',package)
      and run=='dry-'+hashlib.sha256((package+':freqtrade2026.9:v1').encode()).hexdigest()[:32],
      'EXACT_FORWARD_RELEASE_AND_TARGET')
    tree=ast.parse(raw);selected=[];names=[]
    for n in tree.body:
        key=n.name if isinstance(n,ast.FunctionDef)else(n.targets[0].id if isinstance(n,ast.Assign)
            and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)else None)
        if key in NODES:selected.append(n);names.append(key)
    need(len(names)==len(set(names))and set(names)==NODES,'EXACT_PROBE_PRIMITIVES')
    ns={n:globals()[n]for n in ('asdict','datetime','timedelta','timezone','Path','errno','hashlib',
      'json','os','stat','subprocess','sys','time')}
    ns.update(RELEASE=Path(release),NEW=package,NEW_RUN=run,UID=65532,
      RAW_PY=Path('/opt/quant-fabric/06_services/python/cpython-3.11.15-sqlite-3.53.1-hermes-v0205/bin/python3.11'),
      PROBE_UNIT='qf-r44-cold-'+run[4:]+'.service',PROBE_EXPECTED_COMMANDS=[],
      CHAINS=(('/usr/sbin/iptables','QF_R36_PAPER_4'),('/usr/sbin/ip6tables','QF_R36_PAPER_6')),
      PUBLIC_NAMES=('api.binance.com','fapi.binance.com','www.binance.com','dapi.binance.com'))
    # Stronger existing R5 reader treats missing/masked hierarchy as UNKNOWN;
    # never inherit the old helper's "missing cgroup path means []" shortcut.
    ns['cgroup_pids']=lambda name:sorted(strict_cgroup_members(name))
    exec(compile(ast.Module(body=selected,type_ignores=[]),'<pinned original probe primitives>','exec'),ns)
    return assemble_original_low_probe(tree,ns)

def run_closed_probe(P,expected_spec_sha,identity_check,original_cold_raw):
    """Requires a Main-pinned, forward prepared module and actual PREPARED row.

    Original prepare/current-intake verification runs before probe side effects.
    Any existing probe work/unit/unknown outcome is STATUS_ONLY. Main must first
    independently pin this adapter and P; this function never treats itself as
    source review, authorization, activation, new credentials or financial proof.
    """
    need(os.geteuid()==0 and callable(identity_check),'MAIN_ROOT_ORIGINAL_GUARD_REQUIRED')
    need(type(expected_spec_sha)is str and len(expected_spec_sha)==64,'MAIN_FIXED_PREPARE_SPEC_PIN')
    x=P.source(expected_spec_sha)
    with P.locked():
        rows=P.root_view(x)['tables']['runs']
        selected=[v for v in rows if v['digest']==P.PACKAGE or v['run_id']==P.RUN]
        need(len(selected)==1 and selected[0]['digest']==P.PACKAGE and selected[0]['run_id']==P.RUN
          and selected[0]['status']=='PREPARED','ACTUAL_UNIQUE_PREPARED_T_REQUIRED')
        row=selected[0];ctx=P.checks(x,identity_check,prepared=row)
        record=x.P._json_sql(row['record']);x.C.Consumer._check_prepared(SimpleNamespace(directory=P.BASE,db=P.DB),record)
        # No Consumer/Intake constructor and no schema/init writes in cold phase.
        class PreparedOnly:
            directory=P.BASE
            db=P.DB
            def _authoritative(self,r):
                fresh=P.root_view(x);targets=[v for v in fresh['tables']['runs']if v['run_id']==P.RUN]
                need(len(targets)==1 and targets[0]==row and r==record,'PREPARED_CHANGED')
                x.C.Consumer._check_prepared(self,r);return r
        consumer=PreparedOnly();old=P.parse(P.read(P.CONFIG,expected=P.CFG_PIN))
        limits=dict(old['limits']);limits.update(release_root=str(x.release),local_preflight_sha256='0'*64)
        limits=x.N.NativeLimits(**limits);limits.validate()
        need(limits.uid==65532 and limits.state_bytes==128*1024**2,'ORIGINAL_UID_AND_EXT4_QUOTA')
        need(limits.collector_source_sha256==x.spec['files']['executor/freqtrade_supervisor.py']['sha256'],'ACTUAL_RETAINED_COLLECTOR')
        now=P.now();guard=P.guard(identity_check,reserve_image=False)
        need(guard['RAM']['MemAvailable']-limits.memory_bytes>=guard['RAM']['MemTotal']//4,'ACTUAL_CHILD_RESERVE25')
        native=x.N.NativeSupervisor(consumer,limits);plan=native.plan(record)
        tools=load_original_tools(original_cold_raw,release=x.release,package=P.PACKAGE,run=P.RUN,
          strict_cgroup_members=x.P._cgroup_members)
        work=P.E/('R44_CLOSED_PROBE_ONCE_'+P.RUN[4:]);need(not os.path.lexists(work),'PRIOR_PROBE_STATUS_ONLY')
        u=tools['probe_unit']();need(u.get('LoadState')=='not-found'and not tools['cgroup_pids'](tools['PROBE_UNIT']),
          'EXISTING_PROBE_UNIT_STATUS_ONLY')
        need(not tools['uid_processes'](),'PROJECT_UID_OCCUPIED')
        need(not any((P.BASE/P.PACKAGE/'state'/n).exists()for n in
          ('loaded_runtime.json','trades.dryrun.sqlite','entry_attempts.sqlite3','account_request.json',
           'r40_no_strategy_probe_'+P.RUN[4:20]+'.txt')),'TARGET_ALREADY_RAN_OR_PROBED_STATUS_ONLY')
        work.mkdir(mode=0o700)
        fd=os.open(work.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(fd)
        finally:os.close(fd)
        def save(name,value):tools['save'](work/name,value)
        # Intent precedes original firewall/quota/cgroup/probe operations.
        save('PROBE.intent.json',{'at':P.stamp(),'package_sha256':P.PACKAGE,'run_id':P.RUN,
          'plan_sha256':plan['plan_sha256'],'source_commit':x.spec['source_commit'],
          'previous_history':'R3_STOP_UNRECONCILED_AND_FULL386_UNCHANGED','strategy':False,'orders':False})
        native._firewall();native._quota(P.BASE/P.PACKAGE/'state')
        tmp=P.BASE/P.PACKAGE/'state/tmp';tmp.mkdir(mode=0o700,exist_ok=True)
        need(tmp.resolve(strict=True)==tmp,'PHYSICAL_NEW_TMP')
        fd=os.open(tmp,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fchown(fd,65532,65532);os.fchmod(fd,0o700)
        finally:os.close(fd)
        save('NEW_NATIVE_PLAN.json',plan)
        before=tools['firewall_snapshot']();save('FIREWALL_BEFORE.json',before)
        argv=tools['probe_argv'](plan,limits)
        tools['PROBE_EXPECTED_COMMANDS']=[argv[-5:],plan['bwrap_argv'][:-3]+[limits.python_entry,'-B','-c',tools['LOW_PROBE']]]
        need(tools['probe_unit']().get('LoadState')=='not-found'and not tools['uid_processes'](),'PROBE_CHANGED_BEFORE_START')
        save('PROBE_ARGV.json',{'argv':argv,'strategy':False,'orders':False})
        started=False;failure=None;secondary=[];quiescent=False;postcheck='NOT_ATTEMPTED'
        try:
            started=True
            try:
                response=tools['call'](argv,timeout=80,check=False)
                host,low,transport=tools['decode_probe'](response.stdout,response.stderr,response.returncode,work)
            except subprocess.TimeoutExpired as e:
                tools['decode_probe'](e.stdout or b'',e.stderr or b'',-124,work);raise
            after=tools['firewall_snapshot']();save('FIREWALL_AFTER.json',after)
            negatives=tools['validate_probe'](host,low,record,limits.allowed_binance_ips,
              tools['reject_packets'](before),tools['reject_packets'](after))
            fs=os.statvfs(P.BASE/P.PACKAGE/'state')
            objects={
              'network_effective':{'before':before,'after':after,'negatives':negatives,'positive':low['positive']},
              'namespace_filesystem':{'root_launch':host,'sandbox':low,'bwrap_sha256':tools['digest'](tools['encoded'](plan['bwrap_argv']))},
              'quota_mount':{'path':str(P.BASE/P.PACKAGE/'state'),'aggregate_bytes':fs.f_blocks*fs.f_frsize,'available_bytes':fs.f_bavail*fs.f_frsize},
              'runtime_physical_paths':{'source':x.spec['source_commit'],'release_manifest':x.spec['release_manifest'],
                'actual_custody':x.spec['source_custody_receipt'],'mounts':limits.readonly_runtime_mounts,
                'ca_sha256':tools['digest'](tools['read_file'](Path(limits.ca_path),maximum=1000000))},
              'uid_permissions':{'host':host['host_uid'],'low_uid':low['uid'],'input':low['input_sha256'],
                'readonly':low['input_control_mount_ro'],'state_write':low['state_write']},'cgroup_limits':host['kernel']}
            proofs={k:tools['digest'](tools['encoded'](v))for k,v in objects.items()}
            for name,value in objects.items():save('proof.'+name+'.json',value)
            observed=datetime.now(timezone.utc)
            proof={'schema':'native_freqtrade_preflight_v1','run_id':P.RUN,'plan_sha256':plan['plan_sha256'],
              'uid':65532,'network_mode':plan['network_mode'],'observed_at':observed.isoformat().replace('+00:00','Z'),
              'valid_until':(observed+timedelta(minutes=30)).isoformat().replace('+00:00','Z'),
              'proofs':proofs,'network_negatives':negatives,'binance_public_https':'TLS_VERIFIED_PUBLIC_DATA'}
            fixed=replace(limits,local_preflight_sha256=tools['digest'](x.N._json(proof)))
            n=x.N.NativeSupervisor(consumer,fixed);need(n.plan(record)['plan_sha256']==plan['plan_sha256'],'PLAN_CHANGED')
            n._preflight(record,plan,proof);n._firewall()
            cfg={'selected_package_sha256':P.PACKAGE,'limits':asdict(fixed),'preflight':proof}
            save('NEW_NATIVE_CONFIG.json',cfg)
            outcome={'at':P.stamp(),'phase':'REAL_COLD_SIX_PROOFS_ONLY_NOT_CONFIGURED_OR_STARTED',
              'package_sha256':P.PACKAGE,'run_id':P.RUN,'plan_sha256':plan['plan_sha256'],
              'proof_sha256':fixed.local_preflight_sha256,'transport':transport,
              'activation':False,'LIVE':False}
        except BaseException as exc:
            failure=exc
        finally:
            try:
                if started:save('PROBE_QUIESCENCE.json',tools['prove_probe_stopped']())
                quiescent=True
            except BaseException as exc:
                secondary.append(('quiescence',exc))
            # On failure too, double-read old13 only after own probe is proven
            # quiescent. Keep the original exception; UNKNOWN never retries.
            if quiescent:
                try:
                    P.checks(x,identity_check,prepared=row,expected_healthy=ctx['healthy'],expected_old_gate_sha=ctx['old_gate_sha256'])
                    postcheck='PASSED'
                except BaseException as exc:
                    postcheck='FAILED';secondary.append(('historical_postcheck',exc))
            else:postcheck='NOT_ATTEMPTED_NOT_QUIESCENT'
        if failure is not None or secondary:
            original=failure if failure is not None else secondary[0][1]
            for stage,exc in secondary:
                if exc is not original:original.add_note('R44 '+stage+' also failed: '+type(exc).__name__)
            try:
                save('PROBE_FAILURE.json',{'at':P.stamp(),'phase':'FAILED_STATUS_ONLY',
                  'original_error_type':type(original).__name__,
                  'original_error_sha256':hashlib.sha256(str(original).encode()).hexdigest(),
                  'quiescence_verified':quiescent,'historical_postcheck':postcheck,
                  'secondary_errors':[{'stage':stage,'type':type(exc).__name__}for stage,exc in secondary],
                  'retry_authorized':False,'activation':False,'LIVE':False})
            except BaseException as exc:
                original.add_note('R44 failure receipt also failed: '+type(exc).__name__)
            raise original
        save('RESULT.json',outcome)
        return outcome
