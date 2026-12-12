"""Protected qf-live operations. No order API exists here.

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
import stat
import subprocess

# on() verifies signed candidates; a missing verifier must also fail status.
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from executor.account_native_client import read_fixed,atomic
from executor.intake_v1 import Intake
from executor.freqtrade_consumer import Consumer
from executor.live_first_entry_v1 import DEVELOPMENT, HOLDOUT
from executor.freqtrade_supervisor import collect_native,_atomic
from executor.freqtrade_native_supervisor import NativeSupervisor,NativeLimits
from executor.freqtrade_bootstrap import LIVE_GENERATION_SCHEMAS
from executor.native_test_rotation import _prepare_state,runtime_configuration,_candidate,atomic as publish
from executor.native_prepare_profile import LIVE_SUPPORT
from executor.live_selection_v1 import selection_lock
from executor.native_recovery_v1 import _quiet
from tools.build_input_support import build
from producer.contract_v1 import canonical,sha256
from executor.live_venue_v1 import BinanceReads
from executor.position_policy import MINIMUM_ENTRY_SIZING,dynamic_policy,is_dynamic,validate_policy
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


def history_prefetch_view(value):
    """Expose only the bounded diagnostic fields from a bound worker heartbeat."""
    unavailable = {'state':'STATUS_UNAVAILABLE'}
    if type(value) is not dict or type(value.get('state')) is not str:
        return unavailable
    state = value['state']
    if state in ('CLEAR','STATUS_UNAVAILABLE','UNCONFIGURED'):
        return {'state':state} if set(value) == {'state'} else unavailable
    if state == 'UNKNOWN_PENDING':
        if (set(value) != {'state','pair','boundary','request_id'}
                or type(value['pair']) is not str or not 0 < len(value['pair']) <= 128
                or not value['pair'].isprintable() or type(value['boundary']) is not int
                or value['boundary'] <= 0 or value['boundary'] % 3_600_000
                or type(value['request_id']) is not str
                or not re.fullmatch('[0-9a-f]{32}',value['request_id'])):
            return unavailable
        return dict(value)
    if state == 'RATE_LIMITED':
        if (set(value) != {'state','until_ms','status'} or type(value['until_ms']) is not int
                or not 0 <= value['until_ms'] <= 2**63-1
                or type(value['status']) is not int or value['status'] not in (403,418,429,503)):
            return unavailable
        return dict(value)
    return unavailable


class Controller:
    def __init__(self,root=ROOT,*,clock=None,run=command,reader_factory=None,systemd_directory=Path('/etc/systemd/system')):
        self.root=Path(root);self.cfg=self.root/'09_configs/research_executor_v1'
        self.switch=self.cfg/'live_switch.json';self.clock=clock or(lambda:datetime.now(timezone.utc))
        self.run=run
        self.units=Path(systemd_directory)
        self.reader_factory=reader_factory or BinanceReads

    @contextmanager
    def lock(self, *, blocking=True):
        fd=os.open(self.cfg/'live_transition.lock',os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
        try:
            st=os.fstat(fd)
            need(st.st_uid==0 and st.st_nlink==1 and not st.st_mode&0o077,'transition_lock')
            fcntl.flock(fd,fcntl.LOCK_EX if blocking else fcntl.LOCK_EX|fcntl.LOCK_NB);yield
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

    @contextmanager
    def _admission_publisher(self, source, kind, required):
        from executor.freqtrade_consumer import _ClosingConnection

        def read_database(path):
            return sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, factory=_ClosingConnection)

        class ReadOnlyIntake(Intake):
            def __init__(self, database):
                self.db = database
                self.directory = database.parent

            def connect(self):
                return read_database(self.db)

        class ReadOnlyConsumer(Consumer):
            def connect(self):
                return read_database(self.db)

        with selection_lock(self.root):
            deployment = self.deployment()
            release = Path(deployment['release_root'])
            manifest = read_fixed(release / 'SOURCE_MANIFEST.json', 0, 50000)
            members = manifest.get('files', manifest.get('file_sha256'))
            need(required | {'executor/live_ctl.py', 'executor/freqtrade_consumer.py', 'executor/live_first_entry_v1.py',
                  'executor/engineering_source_v1.py', 'live-profile.json'} <= members.keys(),
                 kind + '_publisher_release_scope')
            profile = release / 'live-profile.json'
            publisher_source = deployment['source_commit']
            if 'runtime_financial_profile_separate' in manifest or 'component_sources' in manifest:
                need(manifest.get('runtime_financial_profile_separate') is True,
                     kind + '_publisher_component_sources')
                components = manifest.get('component_sources')
                need(type(components) is dict and set(components) == members.keys() - {'live-profile.json'},
                     kind + '_publisher_component_sources')
                publisher_source = components['executor/live_ctl.py']
                # Admission uses one closed executable release even when the retained
                # financial profile has a different source identity.
                need(type(publisher_source) is str and re.fullmatch('[0-9a-f]{40}', publisher_source)
                     and all(value == publisher_source for value in components.values()),
                     kind + '_publisher_component_sources')
                financial_profile = read_fixed(profile, 0, 16384)
                need(type(financial_profile) is dict
                     and financial_profile.get('source_commit') == deployment['source_commit'],
                     kind + '_publisher_financial_profile')
            need(source == publisher_source and Path(__file__).resolve().parents[1] == release,
                 kind + '_publisher_release_changed')
            ledgers = self.root / '14_ledgers'
            intake = ledgers / 'research_intake_v1/intake.sqlite3'
            consumer = ReadOnlyConsumer.__new__(ReadOnlyConsumer)
            consumer.directory = ledgers / 'research_live_consumer_v1'
            consumer.db = consumer.directory / 'consumer.sqlite3'
            for path in (intake, consumer.db):
                info = path.lstat()
                need(path.resolve() == path and stat.S_ISREG(info.st_mode) and info.st_uid == 0
                     and info.st_nlink == 1 and not info.st_mode & 0o022, kind + '_publisher_ledger_boundary')
            consumer.intake = ReadOnlyIntake(intake)
            yield consumer, profile

    def renewal_receipt(self, source, digest, original_sha256, previous, captures):
        """Hold the existing selection lock while accepting a separate captured original."""
        required = {'executor/native_renewal_custody.py', 'producer/freqai_fit_observation.py'}
        with self._admission_publisher(source, 'renewal', required) as (consumer, profile):
            pin = consumer.publish_live_renewal(digest, profile, now=self.clock(),
                expected_original_sha256=original_sha256, expected_predecessor=previous, captures=captures)
        return {'state': 'CUSTODIED_RENEWAL_RECEIPT_PUBLISHED', 'package_sha256': digest, 'receipt_sha256': pin}

    def holdout_custody_ready(self, directory):
        """Check the intake process's actual isolation before using its separate originals."""
        command = ['/usr/bin/systemctl', 'show', 'cloud-hub-api-tls.service', '--property=MainPID', '--value']
        pid = self.run(command).stdout.decode().strip()
        need(pid.isascii() and pid.isdigit() and int(pid) > 1, 'holdout_intake_not_running')
        proc = Path('/proc') / pid
        flags = {}
        for line in (proc / 'status').read_text().splitlines():
            key, _, value = line.partition(':')
            if key in ('CapEff', 'CapBnd', 'NoNewPrivs', 'Seccomp'):
                flags[key] = int(value.strip(), 16 if key.startswith('Cap') else 10)
        need(flags == dict(CapEff=0, CapBnd=0, NoNewPrivs=1, Seccomp=2), 'holdout_intake_isolation_missing')
        for path in (Path('/proc'), directory):
            host = path.stat()
            masked = (proc / 'root' / path.relative_to('/')).stat()
            need(stat.S_IMODE(masked.st_mode) == 0
                 and (host.st_dev, host.st_ino) != (masked.st_dev, masked.st_ino), 'holdout_intake_custody_visible')
        need(self.run(command).stdout.decode().strip() == pid, 'holdout_intake_changed')

    def holdout_receipt(self, source, digest, evaluation_sha256, *, kind=HOLDOUT):
        need(re.fullmatch('[0-9a-f]{40}', source) and all(re.fullmatch('[0-9a-f]{64}', item)
             for item in (digest, evaluation_sha256)), 'holdout_receipt_identity')
        with self._admission_publisher(source, 'holdout', set()) as (consumer, profile):
            self.holdout_custody_ready(consumer.live_entry_receipt_path(digest).parent)
            pin = consumer.publish_live_holdout(digest, profile, now=self.clock(),
                                               evaluation_sha256=evaluation_sha256, kind=kind)
        state = 'CUSTODIED_DEVELOPMENT_RECEIPT_PUBLISHED' if kind == DEVELOPMENT else 'CUSTODIED_HOLDOUT_RECEIPT_PUBLISHED'
        return {'state': state, 'package_sha256': digest, 'receipt_sha256': pin}

    def register_holdout(self, source, freeze_sha256, *, kind=HOLDOUT):
        need(re.fullmatch('[0-9a-f]{40}', source) and re.fullmatch('[0-9a-f]{64}', freeze_sha256),
             'holdout_registration_identity')
        with self._admission_publisher(source, 'holdout', set()) as (consumer, _):
            self.holdout_custody_ready(consumer.directory / 'live_entry_receipts')
            pin = consumer.register_live_holdout(freeze_sha256, source=source, clock=self.clock, kind=kind)
        state = 'CUSTODIED_DEVELOPMENT_REGISTERED' if kind == DEVELOPMENT else 'CUSTODIED_HOLDOUT_REGISTERED'
        return {'state': state, 'freeze_sha256': freeze_sha256, 'registration_sha256': pin}

    def cost_probe(self, source, plan_sha256, *, digest=None):
        need(re.fullmatch('[0-9a-f]{40}', source) and re.fullmatch('[0-9a-f]{64}', plan_sha256)
             and (digest is None or re.fullmatch('[0-9a-f]{64}', digest)), 'probe_custody_identity')
        required = {'producer/contract_v1.py', 'producer/cost_quote_window_v2.py',
                    'executor/intake_v1.py', 'executor/native_prepare_profile.py'}
        with self._admission_publisher(source, 'probe', required) as (consumer, profile):
            self.holdout_custody_ready(consumer.directory / 'live_entry_receipts')
            if digest is None:
                pin = consumer.register_live_probe(plan_sha256, clock=self.clock, source=source)
                return {'state': 'CUSTODIED_PROBE_REGISTERED', 'plan_sha256': plan_sha256, 'registration_sha256': pin}
            pin = consumer.publish_live_probe(digest, profile, now=self.clock(), plan_sha256=plan_sha256)
        return {'state': 'CUSTODIED_PROBE_RECEIPT_PUBLISHED', 'package_sha256': digest, 'receipt_sha256': pin}

    def net_probe_data(self, source, digest, plan_sha256, expected_run, expected_revision):
        """Read the probe's data contract using the original writer's fixed inputs."""
        from executor.account_gate_v1 import encoded, stamp
        from executor.account_native_client import (_protected_document, check_entry_control, net_activation_enabled,
                                                    read_fixed_bytes)
        from producer.contract_v1 import strict_json, utc

        need(re.fullmatch('[0-9a-f]{40}', source)
             and all(re.fullmatch('[0-9a-f]{64}', pin) for pin in (digest, plan_sha256, expected_revision))
             and re.fullmatch('live-[0-9a-f]{32}', expected_run), 'net_probe_identity')
        required = {'producer/contract_v1.py', 'producer/cost_quote_window_v2.py',
                    'executor/intake_v1.py', 'executor/native_prepare_profile.py'}
        # Check intake outside the selection lock so its systemctl reads
        # cannot delay a locked transition waiting on package selection.
        custody = self.root / '14_ledgers/research_live_consumer_v1/live_entry_receipts'
        self.holdout_custody_ready(custody)
        with self._admission_publisher(source, 'probe', required) as (consumer, _):
            selected = self.state()
            writer_package = selected['package_sha256']
            need(selected['enabled'] is True and selected['manage_existing'] is True
                 and selected['phase'] == 'ON' and selected['run_id'] == expected_run
                 and re.fullmatch('[0-9a-f]{64}', writer_package), 'rule_original_live_writer_required')
            runtime = read_fixed(self.cfg / 'native_live_runtime.json', 0, 50000)
            preflight = runtime['preflight']
            need(preflight['schema'] == 'native_current_LIVE_runtime_v1'
                 and runtime['selected_package_sha256'] == preflight['package_sha256'] == writer_package
                 and preflight['run_id'] == expected_run, 'rule_original_ordinary_runtime_required')

            def writer_rows(connection):
                return connection.execute("SELECT status,digest,run_id,record FROM runs "
                                          "WHERE status IN ('STARTING','RUNNING')").fetchall()

            with consumer.connect() as connection:
                rows = writer_rows(connection)
            need(len(rows) == 1 and rows[0][:3] == ('RUNNING', writer_package, expected_run),
                 'rule_original_live_writer_required')
            writer = consumer._authoritative(json.loads(rows[0][3]))
            need(writer['account_gate_scope']['source_commit'] == selected['source_commit'],
                 'rule_original_source_changed')
            scope = encoded([writer['account_gate_scope'][key] for key in ('environment', 'exchange', 'account_id')])
            base = consumer.directory / writer_package
            control_path = base / 'control/entry_gate.json'

            def checked_observation():
                gate = read_fixed(control_path, 0, 50000)
                with consumer.connect() as connection:
                    connection.execute('BEGIN')
                    need(writer_rows(connection) == rows, 'net_probe_original_writer_changed')
                    publication = connection.execute('''SELECT p.revision_sha256, r.body
                        FROM live_rule_publications p LEFT JOIN live_rule_revisions r USING(scope,revision,revision_sha256)
                        WHERE p.scope=? AND p.run_id=? ORDER BY p.revision DESC LIMIT 1''',
                        (scope, expected_run)).fetchone()
                need(publication is not None and publication[0] == expected_revision and isinstance(publication[1], str),
                     'net_probe_original_rule_revision_required')
                raw = read_fixed_bytes(base / 'control' / 'rule-revisions' / (expected_revision + '.json'), 0, 4_000_000)
                rule = strict_json(raw, limit=4_000_000)
                need(raw == publication[1].encode() and sha256(raw) == expected_revision
                     and rule['writer_run_id'] == expected_run and rule['writer_package_sha256'] == writer_package,
                     'net_probe_original_rule_revision_changed')
                need(self.state() == selected and read_fixed(self.cfg / 'native_live_runtime.json', 0, 50000) == runtime,
                     'net_probe_original_writer_changed')
                at = self.clock()
                check_entry_control(writer, gate, now=at)
                need(gate['reconciliation'] == 'PASS' and gate.get('live_rule_execution') == 'SIGNED_NET_TARGET_V1'
                     and gate.get('live_rule_revision_sha256') == expected_revision
                     and net_activation_enabled(control_path, 0, writer)
                     and not any(gate.get(key) for key in ('live_maintenance_sha256', 'live_retirement',
                                                           'live_retirement_hold', 'live_retirement_error')),
                     'net_probe_original_rule_revision_required')
                return gate, at

            checked_observation()
            raw_config = read_fixed_bytes(base / 'input/config.json', 0, 50000)
            need(sha256(raw_config) == writer['config_sha256'], 'net_probe_original_config_changed')
            config = _protected_document(raw_config)
            proof = consumer.verify_net_probe_data(digest, plan_sha256, writer, expected_revision,
                                                   timeframe=config['timeframe'], now=self.clock())
            gate, at = checked_observation()
            until = min(utc(proof['package_valid_until']), utc(gate['valid_until']),
                        utc(gate['observed_at']) + timedelta(seconds=20))
            need(at < until, 'net_probe_observation_expired')
        observation = dict(schema='qf.live.net-probe-observation.v2', state='NET_PROBE_DATA_VERIFIED',
                           data_sha256=sha256(canonical(proof)), data=proof, checked_at=stamp(at),
                           observation_valid_until=stamp(until), gate_sha256=sha256(encoded(gate).encode()))
        return dict(observation, observation_sha256=sha256(canonical(observation)))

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
        if proof.get('schema') not in LIVE_GENERATION_SCHEMAS:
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
                if bound and fresh:
                    revision = gate.get('live_rule_revision_sha256')
                    if revision:
                        result['live_rule_revision_sha256'] = revision
                    try:
                        heartbeat = read_fixed(base/'state/guardian_heartbeat.json',65532,50000)
                        inputs = heartbeat.get('live_rule_inputs')
                        at = datetime.fromisoformat(heartbeat['at'].replace('Z','+00:00'))
                        if (0 <= (self.clock()-at).total_seconds() <= 20
                                and heartbeat['run_id'] == value['run_id']
                                and heartbeat['process_start_ticks'] == loaded['process_start_ticks']):
                            if (revision and type(inputs) is dict
                                    and inputs.get('revision_sha256') == revision):
                                result['live_rule_inputs'] = inputs
                            if ('history_prefetch' in heartbeat
                                    and type(value.get('run_id')) is str
                                    and re.fullmatch('live-[0-9a-f]{32}',value['run_id'])
                                    and type(loaded['process_start_ticks']) is int
                                    and type(heartbeat['process_start_ticks']) is int
                                    and loaded['process_start_ticks'] > 0):
                                result['history_prefetch'] = history_prefetch_view(heartbeat['history_prefetch'])
                    except (OSError, ValueError, KeyError, TypeError, AttributeError):
                        pass
            except(OSError,ValueError,KeyError,sqlite3.Error):pass
        return result


    def worker_switch(self,value):
        if value.get('package_sha256'):
            path=self.root/'14_ledgers/research_live_consumer_v1'/value['package_sha256']/'control/owner_live_switch.json'
            atomic(path,{k:value[k]for k in('schema_version','enabled','source_commit','run_id','package_sha256')},mode=0o444)

    def publish_rules(self, expected_run, expected_previous, packages, *, activate_net=False,
                      validation_method=None):
        """Publish signed inputs to the verified existing writer through its own Root book."""
        from executor.account_native_client import check_entry_control
        from executor.live_account_v1 import LiveAccountRoot

        need(re.fullmatch('live-[0-9a-f]{32}', expected_run), 'rule_writer_identity')
        need(expected_previous is None or re.fullmatch('[0-9a-f]{64}', expected_previous),
             'rule_previous_identity')
        with self.lock(), selection_lock(self.root):
            selected = self.state()
            digest = selected['package_sha256']
            need(selected['enabled'] is True and selected['manage_existing'] is True
                 and selected['phase'] == 'ON' and selected['run_id'] == expected_run
                 and re.fullmatch('[0-9a-f]{64}', digest),
                 'rule_original_live_writer_required')
            runtime = read_fixed(self.cfg / 'native_live_runtime.json', 0, 50000)
            proof = runtime['preflight']
            need(runtime['selected_package_sha256'] == proof['package_sha256'] == digest
                 and proof['run_id'] == selected['run_id']
                 and proof['schema'] == 'native_current_LIVE_runtime_v1',
                 'rule_original_ordinary_runtime_required')
            ledger = self.root / '14_ledgers'
            live = ledger / 'research_live_consumer_v1'
            for database in (live / 'consumer.sqlite3', ledger / 'research_intake_v1/intake.sqlite3'):
                info = database.lstat()
                need(database.resolve() == database and stat.S_ISREG(info.st_mode)
                     and info.st_uid == 0 and info.st_nlink == 1 and not info.st_mode & 0o022,
                     'rule_original_database_required')
            fd = os.open(live / 'single_bot.lock', os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, 'rb') as lock:
                info = os.fstat(lock.fileno())
                need(stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_nlink == 1
                     and not info.st_mode & 0o022, 'rule_original_single_bot_lock')
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                consumer = Consumer(Intake(ledger / 'research_intake_v1'), live)
                with consumer.connect() as connection:
                    row = connection.execute('SELECT status,record FROM runs WHERE digest=? AND run_id=?',
                                             (digest, selected['run_id'])).fetchone()
                need(row is not None and row[0] == 'RUNNING', 'rule_original_live_writer_required')
                writer = consumer._authoritative(json.loads(row[1]))
                need(writer['account_gate_scope']['source_commit'] == selected['source_commit'],
                     'rule_original_source_changed')
                supervisor = NativeSupervisor(consumer,NativeLimits(**runtime['limits']),
                    net_worker=proof.get('live_net_worker_sha256'))
                plan = supervisor.plan(writer)
                supervisor._verify_unit(supervisor._inspect(plan['unit']), plan)
                base = live / digest
                loaded = read_fixed(base / 'state/loaded_runtime.json', supervisor.limits.uid, 50000)
                supervisor.check_loaded_process(writer, loaded)
                need(loaded.get('live_rule_input_reader_v1') is True, 'rule_live_worker_reader_unavailable')
                if activate_net or validation_method is not None:
                    need(loaded.get('live_rule_native_validation_v1') is True
                         and loaded.get('live_target_native_permit_v1') is True,
                         'rule_live_worker_net_consumer_unavailable')
                    scope = writer['account_gate_scope']
                    need(is_dynamic(scope) and scope.get('entry_sizing') == MINIMUM_ENTRY_SIZING
                         and writer.get('execution_commission_read') is None,
                         'rule_live_net_entry_policy_unavailable')

                def fresh_gate():
                    gate = read_fixed(base / 'control/entry_gate.json', 0, 50000)
                    check_entry_control(writer, gate, now=self.clock())
                    need(gate['reconciliation'] == 'PASS' and not any(gate.get(key) for key in
                         ('live_retirement', 'live_retirement_hold', 'live_retirement_error')),
                         'rule_signed_retirement_or_reconciliation')
                    return gate

                gate = fresh_gate()
                if validation_method is not None and not activate_net:
                    need(gate.get('live_rule_execution') == 'SIGNED_NET_TARGET_V1',
                         'rule_live_net_activation_required')
                adapter = LiveAccountRoot(consumer, writer, worker_uid=supervisor.limits.uid, clock=self.clock)
                revision = adapter.stage_rule_revision(packages, expected_previous=expected_previous,
                                                       validation_method=validation_method)
                supervisor.check_loaded_process(writer, loaded)
                adapter.publish_rule_inputs(fresh_gate(), revision)
                if activate_net:
                    from executor.freqtrade_supervisor import _atomic
                    gate = fresh_gate()
                    _atomic(base/'control/live_rule_net_activation.json',
                            dict(schema_version=1,run_id=writer['run_id'],package_sha256=writer['package_sha256'],
                                 source_commit=selected['source_commit']))
                    if gate.get('live_rule_execution') != 'SIGNED_NET_TARGET_V1':
                        gate.update(live_rule_execution='SIGNED_NET_TARGET_V1',new_entries_allowed=False)
                        _atomic(base/'control/entry_gate.json',gate)
                return {key:revision[key] for key in ('writer_run_id', 'writer_package_sha256',
                                                       'revision', 'revision_sha256')}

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
            reader.require_no_conditional_orders()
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
                    if 'entry_sizing' in saved:body['entry_sizing']=saved['entry_sizing']
                need(saved==body,'prepared_profile_changed')
            else:
                body.update(account_policy=dynamic_policy(),entry_sizing=MINIMUM_ENTRY_SIZING)
                atomic(profile,body)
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
            with selection_lock(self.root):
                live.check_live_selection(record['package_sha256'], now=self.clock())
                atomic(self.cfg/'native_live_runtime.json',runtime)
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


def renewal_command(controller, args, stream):
    from base64 import b64decode
    from producer.contract_v1 import AUTHORIZED_USDM_PAIRS, strict_json

    source, digest, original, previous_digest, previous_run, previous_record = args
    need(re.fullmatch('[0-9a-f]{40}', source) and all(re.fullmatch('[0-9a-f]{64}', value)
         for value in (digest, original, previous_digest, previous_record))
         and re.fullmatch('live-[0-9a-f]{32}', previous_run), 'renewal_receipt_identity')
    limit = len(AUTHORIZED_USDM_PAIRS) * 1_500_000
    document = strict_json(stream.read(limit + 1), limit=limit)
    need(type(document) is dict and set(document) == {'schema_version', 'source_pins', 'original_sha256', 'captures'}
         and type(document['schema_version']) is int and document['schema_version'] == 1
         and document['original_sha256'] == original, 'renewal_capture_document')
    # The transported source pins are descriptive. The protected store supplies
    # the actual policy when it recomputes the independently pinned digest.
    values = document['captures']
    need(type(values) is dict and values and values.keys() <= AUTHORIZED_USDM_PAIRS, 'renewal_capture_pairs')
    captures = {}
    for pair, parts in values.items():
        need(type(parts) is list and len(parts) == 2 and all(type(x) is str for x in parts), 'renewal_capture_bytes')
        captures[pair] = tuple(b64decode(part, validate=True) for part in parts)
    return controller.renewal_receipt(source, digest, original, (previous_digest, previous_run, previous_record), captures)


def main():
    import sys
    need(os.geteuid()==0,'root_required')
    args = sys.argv[1:]
    renewal = len(args) == 7 and args[0] == 'renewal-receipt'
    evaluated = len(args) == 4 and args[0] in ('holdout-receipt', 'development-receipt')
    registration = len(args) == 3 and args[0] in ('holdout-register', 'development-register')
    kind = DEVELOPMENT if (evaluated or registration) and args[0].startswith('development-') else HOLDOUT
    probe_register = len(args) == 3 and args[0] == 'probe-register'
    probe_receipt = len(args) == 4 and args[0] == 'probe-receipt'
    net_probe_data = len(args) == 6 and args[0] == 'probe-net-data'
    rule_publication = len(args) >= 4 and args[0] == 'publish-rules'
    need(args in (['on'], ['off'], ['status']) or renewal or evaluated or registration or probe_register or probe_receipt
         or rule_publication or net_probe_data,
         'fixed_command_only')
    c=Controller()
    try:
        if renewal:
            result = renewal_command(c, args[1:], sys.stdin.buffer)
        elif registration:
            result = c.register_holdout(*args[1:], kind=kind)
        elif evaluated:
            result = c.holdout_receipt(*args[1:], kind=kind)
        elif probe_register:
            result = c.cost_probe(args[1], args[2])
        elif probe_receipt:
            result = c.cost_probe(args[1], args[3], digest=args[2])
        elif net_probe_data:
            result = c.net_probe_data(*args[1:])
        elif rule_publication:
            from executor.live_net_targets import NET_VALIDATION_ENVELOPE

            activate_net = args[3:4] == ['--activate-net']
            selected = args[4:] if activate_net else args[3:]
            netted_minimum = selected[:1] == ['--netted-minimum']
            if netted_minimum:
                selected = selected[1:]
                need(selected and selected != ['--empty'], 'rule_netted_minimum_packages_required')
            need(not activate_net or selected and selected != ['--empty'],'rule_net_initial_packages_required')
            packages = [] if selected == ['--empty'] else selected
            result = c.publish_rules(args[1], None if args[2] == '-' else args[2], packages,
                                     activate_net=activate_net,
                                     validation_method=NET_VALIDATION_ENVELOPE if netted_minimum else None)
        else:
            result = getattr(c, args[0])()
    except Exception as error:
        # No raw vendor exception, signed URL, configuration or secret output.
        code=str(error)if isinstance(error,ValueError)and re.fullmatch('[A-Za-z0-9_]+',str(error))else type(error).__name__
        print(json.dumps({'state':'UNKNOWN_OR_BLOCKED','error':code}));raise SystemExit(1)from None
    print(json.dumps(result,sort_keys=True))


if __name__=='__main__':main()
