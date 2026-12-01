"""Owner-operated fixed qf-live on/off/status. No order API exists here.

Only `on` hands the existing systemd supervisor to the LIVE environment.
`off` closes new entries and leaves the sole Freqtrade writer managing stock.
An interrupted on is inspected from its durable phase before any new start.
"""
from contextlib import closing,contextmanager
from dataclasses import asdict,replace
from datetime import datetime,timezone,timedelta
import fcntl
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess

# on() verifies signed candidates; a missing verifier must also fail status.
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from executor.account_native_client import read_fixed,atomic
from executor.intake_v1 import Intake
from executor.freqtrade_consumer import Consumer
from executor.freqtrade_supervisor import collect_native,_atomic
from executor.freqtrade_native_supervisor import NativeSupervisor,NativeLimits
from executor.freqtrade_bootstrap import LIVE_MAINTENANCE_SCHEMA
from executor.native_test_rotation import _prepare_state,runtime_configuration,_candidate,atomic as publish
from executor.native_prepare_profile import LIVE_SUPPORT
from executor.live_selection_v1 import selection_lock
from executor.native_recovery_v1 import _quiet
from tools.build_input_support import build
from producer.contract_v1 import canonical,sha256
from executor.live_venue_v1 import BinanceReads
from executor.position_policy import is_dynamic,validate_policy
import executor.execution_environment
import executor.account_native_root
import executor.keyless_test_incident_root_source_v1

ROOT=Path('/opt/quant-fabric')
PARENT='qf-native-supervisor.service'


def need(ok,code):
    if not ok:raise ValueError('qf_live_'+code)


def frozen_window(now):
    jst=now.astimezone(timezone(timedelta(hours=9)))
    return(6,30)<=(jst.hour,jst.minute)<(7,30)


def command(argv):
    timeout=120 if argv[:2]==['/usr/bin/systemctl','stop']else 45
    result=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,
                          env={'PATH':'/usr/sbin:/usr/bin:/sbin:/bin','LANG':'C.UTF-8'})
    need(result.returncode==0,'command_unknown_inspect')
    return result


def trade_counts(base):
    """One local LIVE database snapshot; no venue calls or ledger writes."""
    db=base/'state/trades.live.sqlite'
    need(db.resolve()==db and db.is_file() and not db.is_symlink(),'count_database_unavailable')
    with closing(sqlite3.connect(db.as_uri()+'?mode=ro',uri=True,timeout=.25))as c:
        c.execute('PRAGMA query_only=ON')
        c.execute('PRAGMA trusted_schema=OFF')
        for table in ('trades','orders'):
            row=c.execute('SELECT type,rootpage FROM sqlite_schema WHERE name=?',(table,)).fetchone()
            need(row is not None and row[0]=='table' and row[1]>0,'count_schema')
        row=c.execute('SELECT (SELECT count(*) FROM trades),(SELECT count(*) FROM orders),'
            '(SELECT count(*) FROM trades WHERE is_open=1),'
            '(SELECT count(*) FROM orders WHERE ft_is_open=1)').fetchone()
    return dict(zip(('trade_count','order_count','open_trade_count','open_order_count'),row))


class Controller:
    def __init__(self,root=ROOT,*,clock=None,run=command,reader_factory=None,systemd_directory=Path('/etc/systemd/system')):
        self.root=Path(root);self.cfg=self.root/'09_configs/research_executor_v1'
        self.switch=self.cfg/'live_switch.json';self.clock=clock or(lambda:datetime.now(timezone.utc))
        self.run=run
        self.units=Path(systemd_directory)
        self.reader_factory=reader_factory or BinanceReads

    @contextmanager
    def lock(self):
        fd=os.open(self.cfg/'live_transition.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:
            st=os.fstat(fd)
            need(st.st_uid==0 and st.st_nlink==1 and not st.st_mode&0o077,'transition_lock')
            fcntl.flock(fd,fcntl.LOCK_EX);yield
        finally:os.close(fd)

    def deployment(self):
        d=read_fixed(self.cfg/'live_deployment.json',0)
        need(set(d)=={'schema_version','source_commit','release_root','credentials_file','credentials_identity','limits'}
             and d['schema_version']==1 and re.fullmatch('[0-9a-f]{40}',d['source_commit']),'deployment_fields')
        release=Path(d['release_root'])
        need(release.resolve()==release and release.is_dir()
             and release.parent==self.root/'06_services/research-executor-v1/releases','fixed_release')
        manifest=read_fixed(release/'SOURCE_MANIFEST.json',0,50000)
        need(manifest.get('source_commit')==d['source_commit'],'release_commit_binding')
        files=manifest.get('files',manifest.get('file_sha256'))
        need(type(files)is dict and files,'release_manifest')
        for name,pin in files.items():
            need(type(name)is str and '..'not in Path(name).parts and not Path(name).is_absolute(),'release_path')
            path=release/name
            expected=pin.get('sha256')if type(pin)is dict else pin
            need(path.resolve()==path and sha256(path.read_bytes())==expected,'release_content_changed')
        return d

    def intake_ready(self,commit):
        row=self.run(['/usr/bin/systemctl','show','cloud-hub-api-tls.service','--property=MainPID','--value'])
        pid=row.stdout.decode().strip()
        need(pid.isascii()and pid.isdigit()and int(pid)>0,'intake_not_running')
        allowed={b'QF_RESEARCH_READ_SOURCE_COMMIT',b'QF_RESEARCH_FEEDBACK_V1',b'QF_RESEARCH_TURNOVER_V1'}
        values={k.decode():v.decode()for part in Path('/proc',pid,'environ').read_bytes().split(b'\0')if b'='in part
                for k,v in[part.split(b'=',1)]if k in allowed}
        need(values.get('QF_RESEARCH_READ_SOURCE_COMMIT')==commit and values.get('QF_RESEARCH_FEEDBACK_V1')=='1'
             and values.get('QF_RESEARCH_TURNOVER_V1')=='1','intake_live_release_not_loaded')

    def state(self):
        if not self.switch.exists():return{'schema_version':1,'enabled':False,'manage_existing':False,'phase':'OFF'}
        value=read_fixed(self.switch,0)
        need(value.get('schema_version')==1 and type(value.get('enabled'))is bool
             and type(value.get('manage_existing'))is bool,'switch_fields')
        return value

    def maintenance_generation(self, value):
        config = self.cfg / 'native_live_runtime.json'
        if not config.exists():
            return None
        selected = read_fixed(config,0,50000)
        proof = selected.get('preflight',{})
        if proof.get('schema') != LIVE_MAINTENANCE_SCHEMA:
            return None
        pin = proof.get('generation_sha256')
        need(type(pin) is str and re.fullmatch('[0-9a-f]{64}',pin)
             and selected.get('selected_package_sha256') == value.get('package_sha256')
             and all(proof.get(k) == value.get(k) for k in ('run_id','package_sha256')),
             'maintenance_selection_changed')
        return pin

    def status(self):
        value=self.state()
        result={'requested_enabled':value['enabled'],'manage_existing':value['manage_existing'],
                'phase':value['phase'],'source_commit':value.get('source_commit'),'actual_loaded_live':False,
                'new_entries_allowed':False,'reconciliation':'UNKNOWN','run_id':value.get('run_id'),
                'trade_count':'UNKNOWN','order_count':'UNKNOWN',
                'open_trade_count':'UNKNOWN','open_order_count':'UNKNOWN'}
        if value.get('package_sha256'):
            base=self.root/'14_ledgers/research_live_consumer_v1'/value['package_sha256']
            try:
                maintenance = self.maintenance_generation(value)
                gate=read_fixed(base/'control/entry_gate.json',0,50000)
                loaded=read_fixed(base/'state/loaded_runtime.json',65532,50000)
                fresh=datetime.fromisoformat(gate['valid_until'].replace('Z','+00:00'))>self.clock()
                bound=all(gate.get(k)==value.get(k)==loaded.get(k)for k in('run_id','package_sha256'))
                bound = bound and loaded.get('live_maintenance_sha256') == maintenance
                if maintenance is not None:
                    born = loaded.get('process_start_ticks')
                    bound = (bound and fresh and loaded.get('freqtrade_version') == '2026.11'
                             and gate.get('live_maintenance_sha256') == maintenance and type(born) is int and born > 0
                             and gate.get('live_maintenance_process_start_ticks') == born
                             and datetime.fromisoformat(gate['observed_at'].replace('Z','+00:00'))
                             >= datetime.fromisoformat(loaded['started_at'].replace('Z','+00:00')))
                    result['live_maintenance_sha256'] = maintenance
                result.update(actual_loaded_live=bound and loaded.get('dry_run')is False
                    and loaded.get('exchange_credentials_present')is True,
                    engine=loaded.get('freqtrade_version'),source_at=gate.get('observed_at'),
                    new_entries_allowed=maintenance is None and bound and fresh and gate.get('new_entries_allowed')is True,
                    reconciliation=gate.get('reconciliation')if bound and fresh else'UNKNOWN')
                if (bound and value.get('run_id') and loaded.get('dry_run')is False
                        and re.fullmatch('[0-9a-f]{64}',value['package_sha256'])):
                    result.update(trade_counts(base))
            except(OSError,ValueError,KeyError,sqlite3.Error):pass
        return result

    def worker_switch(self,value):
        if value.get('package_sha256'):
            path=self.root/'14_ledgers/research_live_consumer_v1'/value['package_sha256']/'control/owner_live_switch.json'
            atomic(path,{k:value[k]for k in('schema_version','enabled','source_commit','run_id','package_sha256')},mode=0o444)

    def off(self):
        with self.lock():
            value=self.state()
            value.update(enabled=False,phase='OFF_MANAGING'if value['manage_existing']else'OFF',at=self.clock().isoformat())
            atomic(self.switch,value)
            self.worker_switch(value)
            if value.get('package_sha256'):
                p=self.root/'14_ledgers/research_live_consumer_v1'/value['package_sha256']/'control/entry_gate.json'
                if p.exists():
                    gate=read_fixed(p,0,50000);gate['new_entries_allowed']=False
                    from executor.freqtrade_supervisor import _atomic
                    _atomic(p,gate)
            return self.status()

    def on(self):
        with self.lock():
            prior=self.state()
            need(not frozen_window(self.clock()),'WAIT_0630_0730_JST')
            need(self.maintenance_generation(prior) is None, 'maintenance_exit_only')
            d=self.deployment()
            if prior['manage_existing']:
                need(prior.get('source_commit')==d['source_commit'],'active_release_migration_required')
                need(prior.get('phase')in('ON','OFF_MANAGING'),'interrupted_transition_inspect')
                self.run(['/usr/bin/systemctl','daemon-reload'])
                prior=dict(prior,enabled=True,phase='ON',at=self.clock().isoformat())
                atomic(self.switch,prior);self.worker_switch(prior)
                self.run(['/usr/bin/systemctl','start',PARENT])
                return self.status()
            need(prior['phase']=='OFF','interrupted_transition_inspect')
            self.intake_ready(d['source_commit'])
            reader=self.reader_factory(d['credentials_file'],credential_identity=d['credentials_identity'])
            venue=reader.snapshot();permissions=reader.permissions()
            need(0<=(self.clock()-datetime.fromisoformat(venue['observed_at'].replace('Z','+00:00'))).total_seconds()<=20,'exchange_observation_stale')
            need(all(permissions.values())and venue['modes_ok'],'exchange_permissions_or_modes')
            need(not venue['positions']and not venue['open_orders'],'unmanaged_exchange_exposure')
            test=Consumer(Intake(self.root/'14_ledgers/research_intake_v1'),self.root/'14_ledgers/research_consumer_v1')
            oldcfg=read_fixed(self.cfg/'native_runtime.json',0,50000)
            old=test._authoritative(test.prepare(oldcfg['selected_package_sha256']))
            oldbase=test.directory/old['package_sha256']
            snap=collect_native(oldbase/'state',old)
            need(not any(t['is_open']for t in snap['trades'])and not any(o['ft_is_open']for o in snap['orders']),'WAIT_TEST_FLAT')
            release=Path(d['release_root']);support=release/'live-input-support'
            if not support.exists():build(release,support,live=True)
            hashes={name:sha256((support/name).read_bytes())for name in LIVE_SUPPORT}
            profile=release/'live-profile.json'
            body={'schema_version':1,'environment':'LIVE','exchange':'binance','account_id':'owner-binance-usdm',
                  'source_commit':d['source_commit'],'signal_ttl_seconds':60,'daily_diagnostic':True,'legacy_run_ids':[],
                  'support_directory':str(support),'support_sha256':hashes,'execution_profile':old['execution_profile'],
                  'credentials_file':d['credentials_file'],'credentials_identity':d['credentials_identity'],
                  'live_switch_file':str(self.switch)}
            if profile.exists():
                saved=read_fixed(profile,0)
                if is_dynamic(saved):
                    validate_policy(saved['account_policy'])
                    body['account_policy']=saved['account_policy']
                need(saved==body,'prepared_profile_changed')
            else:atomic(profile,body)
            live=Consumer(test.intake,self.root/'14_ledgers/research_live_consumer_v1')
            selected=_candidate(live,profile,self.clock(),{},execution_mode='LIVE')
            need(selected is not None,'no_eligible_verified_candidate')
            need(selected['new_entries_allowed'],'candidate_expired')
            record=live._authoritative(selected)
            limits=NativeLimits(**d['limits'])
            limits=replace(limits,release_root=str(release),collector_source_sha256=sha256((release/'executor/freqtrade_supervisor.py').read_bytes()))
            supervisor=NativeSupervisor(live,limits);_prepare_state(supervisor,record)
            plan=supervisor.plan(record);proof=runtime_configuration(record,plan,limits)
            limits=replace(limits,local_preflight_sha256=sha256(canonical(proof)))
            runtime={'selected_package_sha256':record['package_sha256'],'limits':asdict(limits),'preflight':proof}
            with selection_lock(self.root):atomic(self.cfg/'native_live_runtime.json',runtime)
            event={'schema_version':1,'enabled':False,'manage_existing':False,'phase':'STOP_TEST_INTENT',
                   'source_commit':d['source_commit'],'run_id':record['run_id'],'package_sha256':record['package_sha256'],
                   'at':self.clock().isoformat()}
            atomic(self.switch,event)
            self.run(['/usr/bin/systemctl','stop',PARENT])
            # Freeze before stopping the old writer; observe again after stop.
            gate=read_fixed(oldbase/'control/entry_gate.json',0,50000);gate['new_entries_allowed']=False
            _atomic(oldbase/'control/entry_gate.json',gate)
            self.run(['/usr/bin/systemctl','stop','qf-native-'+old['run_id']+'.service'])
            snap=collect_native(oldbase/'state',old)
            if any(t['is_open']for t in snap['trades'])or any(o['ft_is_open']for o in snap['orders']):
                atomic(self.switch,{'schema_version':1,'enabled':False,'manage_existing':False,'phase':'OFF'})
                self.run(['/usr/bin/systemctl','start','qf-native-'+old['run_id']+'.service'])
                self.run(['/usr/bin/systemctl','start',PARENT])
                raise ValueError('qf_live_TEST_RACING_FILL_RESUMED')
            # The existing global sandbox UID check also excludes any second bot.
            _quiet(supervisor,record)
            drop=self.units/(PARENT+'.d');drop.mkdir(mode=0o755,exist_ok=True)
            # The existing parent interpreter carries Ed25519 dependencies.
            # The bare sandbox launcher remains fixed in NativeLimits.
            parent_python=self.root/'06_services/cloud-hub-api/venv/bin/python'
            text='[Service]\nEnvironment=QF_EXECUTION_ENVIRONMENT=LIVE\nEnvironment=PYTHONPATH='+str(release)+'\nExecStart=\nExecStart='+str(parent_python)+' -s -B -m executor.freqtrade_native_supervisor --supervise-fixed\n'
            publish(drop/'live.conf',text.encode(),mode=0o644)
            self.run(['/usr/bin/systemctl','daemon-reload'])
            event.update(enabled=True,manage_existing=True,phase='ON')
            atomic(self.switch,event)
            self.worker_switch(event)
            self.run(['/usr/bin/systemctl','start',PARENT])
            return self.status()


def main():
    import sys
    need(os.geteuid()==0,'root_required')
    need(sys.argv[1:]in(['on'],['off'],['status']),'fixed_command_only')
    c=Controller()
    try:result=getattr(c,sys.argv[1])()
    except Exception as error:
        # No raw vendor exception, signed URL, configuration or secret output.
        code=str(error)if isinstance(error,ValueError)and re.fullmatch('[A-Za-z0-9_]+',str(error))else type(error).__name__
        print(json.dumps({'state':'UNKNOWN_OR_BLOCKED','error':code}));raise SystemExit(1)from None
    print(json.dumps(result,sort_keys=True))


if __name__=='__main__':main()
