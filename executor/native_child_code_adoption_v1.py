"""Fixed BO1 code substitution, not package admission, money or warm authority.

The economic record and original input stay untouched. A reviewed Root release
may overlay exactly the bootstrap and the A6 atomic client for this one TEST run.
The quiet adoption function never stops services: the fixed deployment caller
must prove Parent and child quiet before installing the new control closure.
Normal later recovery still requires a different real boot in native_recovery.
"""
from __future__ import annotations

import ast
from contextlib import contextmanager
from dataclasses import asdict
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat

from producer.contract_v1 import ContractError, sha256

RUN = 'dry-45b3992f2ff64540946e073bb9cf751b'
PACKAGE = 'c7f54ef3b6fef41c7e86018327bb9033908062e721f2695837834c98a0414c19'
RECORD_SHA = 'e98fb7b49dac9611f3d96bf2bb1add37fc4334e79964f12a84ad898f61d2838a'
BOOT = '71259fa8-1ce1-4f3d-9610-c5b7ce23bee5'
IMMUTABLE_CFG = '9f449964802acae345c3cabce98cb936e08aaddd8b7665343f6a42e2b304ec93'
OLD_ROOT = '/opt/quant-fabric/06_services/research-executor-v1/releases/r55-f70-gc-354128c9137a6df442c9c64966e761779d830c027a7b8b678ef8ee9e554a7ae3'
KIND = 'qf.native.bo1-effective-code.v1'
NAME = 'native_effective_code_v1.json'
START = {'bytes':345,'sha256':'69b299a4ea7e1aeabc47c91684e11a0077d970d139cfd4af5e453ab2ae8ecbde'}
FILES = {
    'bootstrap': ('executor/freqtrade_bootstrap.py',
        {'bytes':31413,'sha256':'d969fda3a4803a70517e00b45763421257d6d12f9e2f0708f1be66f820f8f5c6'}),
    'client': ('executor/account_native_client.py',
        {'bytes':27919,'sha256':'73311ffc842c58b1e0c8f482e725b008779df59b64684af37fc4f1088ad6f3ff'}),
    'collector': ('executor/freqtrade_supervisor.py',
        {'bytes':29486,'sha256':'8fe3bcf2723f33e9f8aad3659f563916dae7e1a4c277691a08dfeb8267969b33'}),
}
CLIENT = {'bytes':28066,'sha256':'9e5cef16aad4438b2100098d513ed14db07aaa8c453a6a2235befd087c608621'}
COLLECTOR = {'bytes':29767,'sha256':'02a115449c9b4a29a9883ea4a88257bb948a545a96ac3a8239cfdbf760b09e4a'}
KEYS = {'schema_version','kind','LIVE','run_id','package_sha256','record_sha256',
        'original_boot_id','original_execution_root','original_configuration_sha256',
        'original_start_attempt','effective_control_root','files'}


def need(ok, reason):
    if not ok: raise ContractError('effective_code_' + reason)


def pin(raw):
    return {'bytes':len(raw),'sha256':sha256(raw)}


def encoded(value):
    from executor.freqtrade_consumer import _json
    return _json(value)


def parse(raw):
    def unique(pairs):
        value = {}
        for key,item in pairs:
            need(key not in value,'duplicate_key');value[key]=item
        return value
    return json.loads(raw,object_pairs_hook=unique)


def read(path, maximum=200000, *, mode=None):
    """Fixed files: no symlink, extra hardlink, writable leaf or unbounded read."""
    path=Path(path);s=path.lstat()
    need(path.is_absolute() and path.resolve(strict=True)==path,'physical_path')
    need(stat.S_ISREG(s.st_mode) and s.st_uid==0 and s.st_nlink==1
         and not s.st_mode&0o022 and 0<s.st_size<=maximum,'protected_file')
    if mode is not None:need(stat.S_IMODE(s.st_mode)==mode,'file_mode')
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
    try:
        before=os.fstat(fd);raw=os.read(fd,maximum+1);after=os.fstat(fd)
        need((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==
             (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)
             and len(raw)==before.st_size,'read_changed')
    finally:os.close(fd)
    return raw


def _base(supervisor,record):
    need(record.get('run_id')==RUN and record.get('package_sha256')==PACKAGE
         and record.get('mode')=='DRYRUN' and record.get('freqtrade_version_required')=='2026.10'
         and record.get('account_gate_scope',{}).get('environment')=='TEST'
         and record['account_gate_scope'].get('live_enabled') is False
         and sha256(encoded(record))==RECORD_SHA,'exact_original_TEST_record')
    from executor import freqtrade_native_supervisor as N
    need(supervisor.consumer.directory==N.ROOT/'14_ledgers/research_consumer_v1','fixed_consumer_directory')
    base=supervisor.consumer.directory/PACKAGE
    need(base.resolve(strict=True)==base,'physical_run')
    for path in (supervisor.consumer.directory,base,base/'input',base/'control'):
        N._physical(path,directory=True)
    return base


def _validated(supervisor,record,raw):
    """Only current externally pinned control code can authorize substitutions."""
    from executor import freqtrade_native_supervisor as N
    from executor import native_recovery_v1 as R
    from executor.native_prepare_profile import check_profile
    need(os.geteuid()==0,'Root_required')
    base=_base(supervisor,record);p=parse(raw)
    need(type(p)is dict and set(p)==KEYS and type(p['schema_version'])is int
         and p['schema_version']==1 and p['kind']==KIND and p['LIVE']is False,'policy_fields')
    need(p['run_id']==RUN and p['package_sha256']==PACKAGE and p['record_sha256']==RECORD_SHA
         and p['original_boot_id']==BOOT and p['original_execution_root']==OLD_ROOT
         and p['original_configuration_sha256']==IMMUTABLE_CFG
         and p['original_start_attempt']==START,'original_authority')
    cfg=N._configuration();control=Path(__file__).resolve().parent.parent
    need(p['effective_control_root']==str(control)
         and supervisor.limits.release_root==OLD_ROOT
         and sha256(R.encoded(R.immutable_configuration(cfg)))==IMMUTABLE_CFG,'immutable_configuration')
    # _configuration has checked the protected boot policy, exact manifest and
    # every current control member, including this module. No request pin wins.
    manifest=parse(read(control/'SOURCE_MANIFEST.json',30000))['files']
    need(type(p['files'])is dict and set(p['files'])==set(FILES),'member_set')
    for name,(relative,old)in FILES.items():
        expected={'source':relative,'original':old,'effective':manifest[relative]}
        need(p['files'][name]==expected,'member_binding')
        need(pin(read(Path(OLD_ROOT)/relative))==old,'original_execution_source')
        need(pin(read(control/relative))==manifest[relative],'effective_execution_source')
    need(p['files']['client']['effective']==CLIENT
         and p['files']['collector']['effective']==COLLECTOR,'exact_A6_atomic_members')
    need(pin(read(base/'input/binding.json',50000))=={'bytes':6619,'sha256':RECORD_SHA}
         and pin(read(base/'input/qf_runtime_bootstrap.py'))==FILES['bootstrap'][1]
         and pin(read(base/'input/qf_daily_support/executor/account_native_client.py'))==FILES['client'][1]
         and pin(read(base/'control/native_engine_upgrade_start_attempt.json',50000))==START,
         'original_input_or_start_changed')
    check_profile(base/'input',record,owner=0)
    return p


def load_optional(supervisor,record):
    # Other runs do not inspect this fixed BO1 authority at all.
    if record.get('run_id')!=RUN or record.get('package_sha256')!=PACKAGE:return None
    path=supervisor.consumer.directory/PACKAGE/'control'/NAME
    if not os.path.lexists(path):return None
    raw=read(path,30000,mode=0o644)
    return _validated(supervisor,record,raw),raw


def control_root(supervisor,record):
    active=load_optional(supervisor,record)
    return active[0]['effective_control_root']if active else supervisor.limits.release_root


def apply_plan(supervisor,record,payload):
    active=load_optional(supervisor,record)
    if active is None:return payload
    p,raw=active;root=Path(p['effective_control_root'])
    argv=list(payload['argv']);old='PYTHONPATH='+OLD_ROOT
    need(argv.count(old)==1,'outer_launcher_count')
    argv[argv.index(old)]='PYTHONPATH='+str(root)
    bw=list(payload['bwrap_argv'])
    need(bw[-3:]==[supervisor.limits.python_entry,'-B','/input/qf_runtime_bootstrap.py'], 'bootstrap_tail')
    overlays=['--ro-bind',str(root/FILES['bootstrap'][0]),'/input/qf_runtime_bootstrap.py',
              '--ro-bind',str(root/FILES['client'][0]),'/input/qf_daily_support/executor/account_native_client.py']
    bw=bw[:-3]+overlays+bw[-3:]
    return dict(payload,argv=argv,bwrap_argv=bw,effective_execution_code_policy_sha256=sha256(raw))


def collector_pin(supervisor,record):
    active=load_optional(supervisor,record)
    return active[0]['files']['collector']['effective']['sha256']if active else supervisor.limits.collector_source_sha256


def effective_support(supervisor,record):
    value=dict(record['daily_support_sha256'])
    if load_optional(supervisor,record):value['executor/account_native_client.py']=CLIENT['sha256']
    return value


def expected_receipt(supervisor,record):
    active=load_optional(supervisor,record)
    if active is None:return None
    p,raw=active
    return {'kind':KIND,'policy_sha256':sha256(raw),'original_record_sha256':RECORD_SHA,
            'bootstrap':p['files']['bootstrap']['effective'],'support_sha256':effective_support(supervisor,record)}


def verify_loaded(supervisor,record,loaded):
    need(loaded.get('effective_execution_code')==expected_receipt(supervisor,record),'loaded_proof')


def verify_process(supervisor,record,pid):
    active=load_optional(supervisor,record)
    if active is None:return
    p,_=active;root=Path('/proc')/str(pid)/'root'
    # /proc/PID/root is deliberately a kernel symlink. Hash actual namespace
    # bytes; process birth is rechecked by the caller's existing engine proof.
    for key,relative in (('bootstrap','input/qf_runtime_bootstrap.py'),
                         ('client','input/qf_daily_support/executor/account_native_client.py')):
        with open(root/relative,'rb')as f:raw=f.read(200001)
        need(len(raw)<=200000 and pin(raw)==p['files'][key]['effective'],'actual_process_code')


def probe_source(supervisor,record,source):
    """The exact probe uses the same support validator as the actual bootstrap."""
    active=load_optional(supervisor,record)
    if active is None:return source
    p,_=active;bootstrap=read(Path(p['effective_control_root'])/FILES['bootstrap'][0]).decode()
    tree=ast.parse(bootstrap);names=('effective_support_manifest','native_support')
    parts=[]
    for name in names:
        rows=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name==name]
        need(len(rows)==1 and not rows[0].decorator_list,'probe_validator_source')
        parts.append(ast.get_source_segment(bootstrap,rows[0]))
    oldtree=ast.parse(source);rows=[n for n in oldtree.body if isinstance(n,ast.FunctionDef)and n.name=='native_support']
    need(len(rows)==1 and not rows[0].decorator_list,'original_probe_validator')
    old=ast.get_source_segment(source,rows[0]);need(source.count(old)==1,'probe_validator_count')
    source=source.replace(old,'\n\n'.join(parts))
    old="for rel,pin in binding['daily_support_sha256'].items():"
    need(source.count(old)==1,'probe_effective_loop_count')
    source=source.replace(old,'for rel,pin in effective_support_manifest(binding,control_owner).items():')
    compile(source,'<fixed_effective_code_probe>','exec')
    return source


@contextmanager
def _slot(supervisor):
    path=supervisor.consumer.directory/'single_bot.lock'
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
    try:
        s=os.fstat(fd);need(stat.S_ISREG(s.st_mode)and s.st_uid==0 and s.st_nlink==1
            and not s.st_mode&0o022,'original_slot_lock')
        fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
        yield
    finally:os.close(fd)


def _parent_quiet(supervisor):
    from executor.account_native_root import _isolated_source
    unit='qf-native-supervisor.service';row=supervisor._inspect(unit)
    need(row is not None and row.get('ActiveState')in('inactive','failed')
         and row.get('MainPID')=='0'and row.get('ControlPID','0')=='0'
         and not _isolated_source()._cgroup_members(unit),'parent_not_quiet')


def _publish_policy(path,raw):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW|os.O_CLOEXEC,0o644)
    try:
        os.fchmod(fd,0o644)
        with os.fdopen(fd,'wb',closefd=False)as f:
            f.write(raw);f.flush();os.fsync(f.fileno())
    finally:os.close(fd)
    directory=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:os.fsync(directory)
    finally:os.close(directory)


def adopt_quiet_same_run(supervisor,record,policy_raw):
    """One fixed deployment transition after the reviewed caller stopped both.

    No stop, kill, new package, new run, money reset or policy generalization.
    Once intent exists this API is inspect-only; a nonzero or timeout is never
    blindly resent. A later real boot uses the ordinary recovery function.
    """
    from executor import freqtrade_native_supervisor as N
    from executor import native_recovery_v1 as R
    record=supervisor.consumer._authoritative(record);base=_base(supervisor,record)
    need(Path('/proc/sys/kernel/random/boot_id').read_text().strip()==BOOT,'initial_real_boot_changed')
    _validated(supervisor,record,policy_raw)
    control=base/'control';history=control/'native_effective_code_adoption_v1'
    need(not os.path.lexists(history),'adoption_attempt_unknown_inspect_only')
    work=history/BOOT
    with _slot(supervisor):
        _parent_quiet(supervisor);R._quiet(supervisor,record)
        need(not os.path.lexists(control/NAME),'policy_already_exists_inspect_only')
        gate=parse(N._read(control/'entry_gate.json'))
        need(gate.get('run_id')==RUN and gate.get('package_sha256')==PACKAGE,'gate_identity')
        # No manual permission write. The old gate must actually have expired,
        # or the original observer must already have closed new entries.
        from datetime import datetime,timezone
        from producer.contract_v1 import utc
        need(gate.get('new_entries_allowed')is False or utc(gate['valid_until'])<=datetime.now(timezone.utc),
             'old_gate_still_allows_entries')
        before=R.state_snapshot(supervisor,record)
        need(before['trades']['tables'].get('trades',0)>0,'nonempty_original_trade_ledger_required')
        history.mkdir(mode=0o700)
        directory=os.open(control,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(directory)
        finally:os.close(directory)
        work.mkdir(mode=0o700)
        directory=os.open(history,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:os.fsync(directory)
        finally:os.close(directory)
        R.save(work/'INTENT.json',{'kind':KIND,'run_id':RUN,'package_sha256':PACKAGE,
            'boot_id':BOOT,'original_record_sha256':RECORD_SHA,'policy':pin(policy_raw),
            'ledger_before':before,'new_run_created':False,'LIVE':False})
        cfgraw=N._read(N.CONFIG)
        try:
            # Atomic exclusive publication and directory fsync precede proof
            # and all sends. Original input files are never modified.
            _publish_policy(control/NAME,policy_raw)
            need(read(control/NAME,30000,mode=0o644)==policy_raw,'policy_full_readback')
            R.save(work/'POLICY_ACTIVE.json',{'policy':pin(policy_raw),'input_unchanged':True})
            quota=R.verify_restored_mounts(supervisor,record,R.configuration_policy(N._configuration()),work)
            limits,proof,plan=R._fresh_proof(supervisor,record,work,BOOT,quota,before)
            supervisor.limits=limits
            newcfg={'selected_package_sha256':PACKAGE,'limits':asdict(limits),'preflight':proof}
            R._cas_configuration(cfgraw,newcfg)
            R.save(work/'PROOF_CONFIGURATION_CAS.json',{'before':pin(cfgraw),'after':pin(N._json(newcfg)),
                'immutable_configuration_sha256':IMMUTABLE_CFG})
            _parent_quiet(supervisor)
            result=R._start_reserved(supervisor,record,plan,proof,work,before)
            R.save(work/'EFFECTIVE_CHILD_START_RESULT.json',{'state':'SOURCE_START_VERIFIED_OBSERVATION_PENDING',
                'run_id':RUN,'result':result,'expected_effective_code':expected_receipt(supervisor,record),
                'loaded_and_reconciliation_PASS':False,'new_entries_allowed':False,'LIVE':False})
            return result
        except BaseException as exc:
            R.save(work/'FAILED_INSPECT_ONLY.json',{'state':'UNKNOWN_INSPECT_ONLY_NEVER_RESEND',
                'error_type':type(exc).__name__,'reason':str(exc)[:180],
                'original_input_retained':True,'new_entries_allowed':False,'LIVE':False})
            raise
