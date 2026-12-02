"""Fixed coordinator preparation; no selection, engine start or order action."""
from pathlib import Path
import re
FIXED={'release': '/opt/quant-fabric/06_services/research-executor-v1/releases/r55-frozen-checkpoint-renewal-20261112-r185', 'source': 'df6a8593828941eb58a8693c9ca04b83b562b893', 'manifest': 'd605213fcd490c8bda16886c0520d5cc8ab5a660ad163c8236df139134271803', 'profile': 'de3fb5e07eae5ba5243e74a21a3800e9aeeb36c46d598689cbddc5b1c5058b3b'}

def prepare_registered_probe(consumer,digest,profile,*,original_pin,signed_files,required_pairs,
                             expected_old,config_path,config_bytes,profile_pin,now):
    """Caller holds the existing selection lock; no selected configuration or engine is changed."""
    import json
    from producer.contract_v1 import sha256
    from executor.intake_v1 import _json_data
    from executor.position_policy import MINIMUM_ENTRY_SIZING, RULE_PROBE, policy_for, validate_policy
    from executor.live_first_entry_v1 import PROBE

    from executor.native_prepare_profile import protected

    raw=protected(profile,owner=consumer.db.stat().st_uid,maximum=16384)
    if sha256(raw)!=profile_pin:
        raise RuntimeError('EXACT_REGISTERED_RULE_PROBE_PROFILE_CHANGED')
    cfg=json.loads(raw)
    policy=validate_policy(policy_for(cfg))
    version=_json_data(signed_files['evidence.json']).get('freqtrade_version')
    if (version!='2026.11' or cfg.get('entry_sizing')!=MINIMUM_ENTRY_SIZING
            or cfg.get('environment')!='LIVE' or policy['algorithm']!=RULE_PROBE
            or policy['rule_probe']!={'strategy_sha256':sha256(signed_files['strategy.py']),'plan_sha256':original_pin}):
        raise RuntimeError('EXACT_REGISTERED_RULE_PROBE_BINDING')
    # Recheck the same predecessor after acquiring the selection lock and before publishing a receipt.
    with consumer.connect() as conn:
        old=conn.execute('SELECT digest,run_id,status,record FROM runs WHERE digest=?',(expected_old[0],)).fetchone()
        existing=conn.execute('SELECT 1 FROM runs WHERE digest=?',(digest,)).fetchone()
    if (old!=expected_old or existing or config_path.read_bytes()!=config_bytes):
        raise RuntimeError('EXACT_REGISTERED_RULE_PROBE_PREDECESSOR_CHANGED')
    plan,_,_=consumer._probe_originals(original_pin,now)
    if (plan['schema']!='qf.live.cost-probe-plan.v2' or plan['engine']!=version or plan['pairs']!=required_pairs
            or plan['purpose']!=PROBE or plan['entry_sizing']!=MINIMUM_ENTRY_SIZING):
        raise RuntimeError('EXACT_REGISTERED_RULE_PROBE_PLAN')
    receipt=consumer.publish_live_probe(digest,profile,now=now,plan_sha256=original_pin)
    record=consumer.prepare(digest,now=now,native_profile=profile,execution_mode='LIVE')
    admission=record['live_entry_admission']
    if (record.get('native_profile_sha256')!=profile_pin or admission['kind']!=PROBE
            or admission['receipt_sha256']!=receipt or admission.get('original_sha256')!=original_pin):
        raise RuntimeError('EXACT_REGISTERED_RULE_PROBE_RECEIPT_CHANGED')
    return receipt,record


def prepare_exact_unselected(digest, candidate_work, *, target=None, predecessor=None, current=None,
                             commission_source=None, expected_renewal_original_sha256=None,
                             required_execution_commission_pairs=None, expected_archive_sha256=None,
                             expected_probe_plan_sha256=None, development_evaluation_sha256=None):
    assert re.fullmatch('[0-9a-f]{64}',digest), 'EXACT_SIGNED_RECEIPT_REQUIRED'
    if target is None:
        assert predecessor is None and current is None and Path(candidate_work) == Path('/var/lib/quant-fabric-r51-engineering/candidates/r187-owner-coordinated-df6a8593'), 'FIXED_WORK_REQUIRED'
    else:
        assert type(target)is dict and set(target)==set(FIXED), 'FIXED_TARGET_REQUIRED'
        assert (predecessor is None)!=(current is None), 'EXACT_PREDECESSOR_REQUIRED'
        bound=predecessor if predecessor is not None else current
        assert type(bound)is dict and set(bound)=={'old_package_sha256','old_run_id','old_record_sha256'}, 'EXACT_PREDECESSOR_REQUIRED'
        assert re.fullmatch('[0-9a-f]{64}',bound['old_package_sha256']) and re.fullmatch('live-[0-9a-f]{32}',bound['old_run_id']) and re.fullmatch('[0-9a-f]{64}',bound['old_record_sha256']), 'EXACT_PREDECESSOR_IDENTITY'
        assert Path(candidate_work)==Path(__file__).resolve().parent and Path(candidate_work).parent==Path('/var/lib/quant-fabric-r51-engineering/candidates'), 'FIXED_WORK_REQUIRED'
    PINS = dict(FIXED if target is None else target, package=digest, work=candidate_work)
    from dataclasses import replace, asdict
    import sys, json, hashlib, sqlite3, os, datetime
    sys.dont_write_bytecode = True
    manifest = Path(PINS['release']) / 'SOURCE_MANIFEST.json'
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == PINS['manifest']
    assert json.loads(manifest.read_bytes())['source_commit']==PINS['source'], 'TARGET_MANIFEST_SOURCE_CHANGED'
    for (name, pin) in json.loads(manifest.read_bytes())['files'].items():
        assert hashlib.sha256((manifest.parent / name).read_bytes()).hexdigest() == pin
    profile = manifest.parent / 'live-profile.json'
    assert hashlib.sha256(profile.read_bytes()).hexdigest() == PINS['profile']
    assert json.loads(profile.read_bytes())['source_commit']==PINS['source'], 'TARGET_PROFILE_SOURCE_CHANGED'
    sys.path.insert(0, PINS['release'])
    os.environ['QF_EXECUTION_ENVIRONMENT'] = 'LIVE'
    from executor import freqtrade_native_supervisor as N, native_test_rotation as T
    from executor.freqtrade_consumer import Consumer, _ClosingConnection, _json
    from executor.intake_v1 import Intake, unpack, validate_contents
    from producer.contract_v1 import canonical, identity_hash, validate_manifest, verify
    root = Path('/opt/quant-fabric/14_ledgers/research_live_consumer_v1')
    cfgpath = Path('/opt/quant-fabric/09_configs/research_executor_v1/native_live_runtime.json')
    before = cfgpath.read_bytes()
    cfg = json.loads(before)
    if commission_source is not None:
        from executor.live_account_v1 import commission_policy
        commission_source=commission_policy(commission_source)
        assert commission_source['reader_source_commit']==PINS['source'],'CURRENT_FEE_READER_SOURCE_CHANGED'
    class ReadOnlyIntake:
        db = Path('/opt/quant-fabric/14_ledgers/research_intake_v1/intake.sqlite3')
        directory = db.parent
    
        def connect(self):
            return sqlite3.connect(self.db.as_uri() + '?mode=ro', uri=True, factory=_ClosingConnection)
        key = Intake.key
    intake = ReadOnlyIntake()
    with intake.connect() as c:
        row = c.execute('SELECT receipt,status,archive,manifest FROM packages WHERE digest=?', (PINS['package'],)).fetchone()
        assert row and row[1] == 'VERIFIED' and row[2], 'ACTIVE_VERIFIED_PACKAGE_REQUIRED'
        receipt = row[0]
        archive_sha = hashlib.sha256(row[2]).hexdigest()
        assert c.execute('SELECT count(*)FROM packages WHERE digest=?', (PINS['package'],)).fetchone()[0] == 1
    assert receipt == 'package-'+digest, 'EXACT_PREPARE_RECEIPT_CHANGED'
    assert expected_archive_sha256 is None or archive_sha == expected_archive_sha256, 'EXACT_PREPARE_ARCHIVE_CHANGED'
    signed_manifest, signed_files = unpack(row[2])
    validate_manifest(signed_manifest, now=datetime.datetime.now(datetime.timezone.utc))
    assert canonical(signed_manifest) == row[3] and identity_hash(signed_manifest) == digest, 'EXACT_PREPARE_MANIFEST_CHANGED'
    verify(signed_manifest, intake.key(signed_manifest['producer_id']))
    validate_contents(signed_manifest, signed_files)
    signed_pairs = json.loads(signed_files['config_fragment.json'])['pairs']
    consumer = Consumer.__new__(Consumer)
    consumer.directory = root
    consumer.db = root / 'consumer.sqlite3'
    consumer.intake = intake
    with consumer.connect() as c:
        old = c.execute('SELECT digest,run_id,status,record FROM runs WHERE digest=?', (cfg['selected_package_sha256'],)).fetchone()
        assert old and old[2] == ('UNVERIFIED' if predecessor else 'RUNNING')
        expected=predecessor if predecessor is not None else current
        if expected is not None:
            original=old[3].encode() if isinstance(old[3],str) else old[3]
            assert old[:2]==(expected['old_package_sha256'],expected['old_run_id'])and hashlib.sha256(original).hexdigest()==expected['old_record_sha256'],'EXACT_PREDECESSOR_CHANGED'
        existing=c.execute('SELECT status FROM runs WHERE digest=?', (PINS['package'],)).fetchone()
        assert existing is None or predecessor and existing==('PREPARED',), 'UNKNOWN_PREPARATION_INSPECT'
    required = required_execution_commission_pairs
    if development_evaluation_sha256 is not None:
        assert (type(development_evaluation_sha256) is str and re.fullmatch('[0-9a-f]{64}',development_evaluation_sha256)
                and target is not None and current is not None and existing is None
                and expected_archive_sha256 is not None and required is None
                and expected_probe_plan_sha256 is None and expected_renewal_original_sha256 is None), 'EXACT_DEVELOPMENT_RECIPE_REQUIRED'
        assert len(set(signed_pairs)) == len(signed_pairs) >= 2, 'MULTICOIN_SUCCESSOR_REQUIRED'
        assert commission_source is not None and set(signed_pairs) <= set(commission_source['coverage']['pairs']), \
            'EXACT_DEVELOPMENT_COMMISSION_SCOPE'
    elif required is not None:
        assert target is not None and commission_source is not None and type(required) is list \
            and all(type(pair) is str for pair in required) \
            and len(required) >= (1 if predecessor is not None else 2) \
            and len(required) == len(set(required)) \
            and set(required) <= set(commission_source['coverage']['pairs']), 'EXACT_PREPARE_PAIR_SCOPE'
        assert set(signed_pairs) == set(required), 'EXACT_PREPARE_PAIRS_CHANGED'
    elif predecessor is None:
        assert signed_pairs == ['ETH/USDT:USDT', 'SOL/USDT:USDT'], 'EXACT_PREPARE_PAIRS_CHANGED'
    renewal_receipt_sha256 = None
    probe_receipt_sha256 = None
    development_receipt_sha256 = None
    if development_evaluation_sha256 is not None:
        from executor.live_ctl import Controller
        from executor.live_first_entry_v1 import DEVELOPMENT
        from executor.live_selection_v1 import selection_lock
        from executor.position_policy import MINIMUM_ENTRY_SIZING, dynamic_policy, policy_for

        destination = json.loads(profile.read_bytes())
        original_scope = json.loads(old[3])['account_gate_scope']
        policy = policy_for(original_scope)
        new_policy = dynamic_policy(policy['drawdown_fraction'])
        new_policy['signal_ttl_seconds'] = policy['signal_ttl_seconds']
        assert (destination.get('environment') == 'LIVE' and destination.get('entry_sizing') == MINIMUM_ENTRY_SIZING
                and destination.get('daily_diagnostic') is False and policy_for(destination) == new_policy
                and all(destination[key] == original_scope[key] for key in
                    ('environment','exchange','account_id','credentials_file','credentials_identity','live_switch_file'))), 'EXACT_DEVELOPMENT_ACCOUNT_POLICY'
        home = Path('/opt/quant-fabric')
        with selection_lock(home):
            Controller(root=home).holdout_custody_ready(consumer.directory/'live_entry_receipts')
            with consumer.connect() as conn:
                checked = conn.execute('SELECT digest,run_id,status,record FROM runs WHERE digest=?',(old[0],)).fetchone()
            assert checked == old and cfgpath.read_bytes() == before, 'EXACT_DEVELOPMENT_PREDECESSOR_CHANGED'
            assert hashlib.sha256(profile.read_bytes()).hexdigest() == PINS['profile'], 'EXACT_DEVELOPMENT_PROFILE_CHANGED'
            now = datetime.datetime.now(datetime.timezone.utc)
            development_receipt_sha256 = consumer.publish_live_holdout(PINS['package'], profile, now=now,
                evaluation_sha256=development_evaluation_sha256, kind=DEVELOPMENT)
            record = consumer.prepare(PINS['package'], now=now, native_profile=profile, execution_mode='LIVE')
            admission = record['live_entry_admission']
            assert (admission['kind'] == DEVELOPMENT and admission['original_sha256'] == development_evaluation_sha256
                    and admission['receipt_sha256'] == development_receipt_sha256), 'EXACT_DEVELOPMENT_RECEIPT_CHANGED'
    elif expected_probe_plan_sha256 is not None:
        # This pin is bound by the fixed predecessor plan, never supplied by the archive.
        from executor.live_selection_v1 import selection_lock
        if (not isinstance(expected_probe_plan_sha256,str) or not re.fullmatch('[0-9a-f]{64}',expected_probe_plan_sha256)
                or expected_renewal_original_sha256 is not None or current is None or existing is not None
                or target is None or required is None):
            raise RuntimeError('EXACT_REGISTERED_RULE_PROBE_REQUIRED')
        with selection_lock(Path('/opt/quant-fabric')):
            probe_receipt_sha256,record=prepare_registered_probe(consumer,PINS['package'],profile,
                original_pin=expected_probe_plan_sha256,signed_files=signed_files,required_pairs=required,
                expected_old=old,config_path=cfgpath,config_bytes=before,profile_pin=PINS['profile'],
                now=datetime.datetime.now(datetime.timezone.utc))
    elif expected_renewal_original_sha256 is not None:
        # Only the fixed Main caller may supply the separately captured original
        # digest. Never derive this argument from the incoming signed package.
        from executor.live_selection_v1 import selection_lock
        assert target is not None and current is not None and existing is None, 'LIVE_RENEWAL_CURRENT_PREDECESSOR_REQUIRED'
        with selection_lock(Path('/opt/quant-fabric')):
            now = datetime.datetime.now(datetime.timezone.utc)
            renewal_receipt_sha256 = consumer.publish_live_renewal(
                PINS['package'], profile, now=now,
                expected_original_sha256=expected_renewal_original_sha256,
                expected_predecessor=(current['old_package_sha256'], current['old_run_id'], current['old_record_sha256']))
            record = consumer.prepare(PINS['package'], now=now, native_profile=profile, execution_mode='LIVE')
    else:
        record = consumer.prepare(PINS['package'], native_profile=profile, execution_mode='LIVE')
    assert record['mode'] == 'LIVE' and record['leverage_max'] == 'EXCHANGE'
    assert record['pairs'] == signed_pairs, 'EXACT_PREPARED_PAIRS_CHANGED'
    assert datetime.datetime.now(datetime.timezone.utc)<datetime.datetime.fromisoformat(record['expires_at'].replace('Z','+00:00')),'CANDIDATE_EXPIRED'
    engine_profile = record['execution_profile']
    limits = replace(N.NativeLimits(**cfg['limits']), release_root=PINS['release'],
        collector_source_sha256=hashlib.sha256((manifest.parent / 'executor/freqtrade_supervisor.py').read_bytes()).hexdigest(),
        execution_profile=engine_profile, python_entry=engine_profile['engine']['python_entry'],
        readonly_runtime_mounts=tuple(tuple(mount) for mount in engine_profile['readonly_runtime_mounts']))
    supervisor = N.NativeSupervisor(consumer, limits)
    T._prepare_state(supervisor, record)
    plan = supervisor.plan(record)
    proof = T.runtime_configuration(record, plan, limits)
    limits = replace(limits, local_preflight_sha256=hashlib.sha256(_json(proof)).hexdigest())
    supervisor.limits = limits
    supervisor._preflight(record, plan, proof)
    runtime = {'selected_package_sha256': PINS['package'], 'limits': asdict(limits), 'preflight': proof}
    if commission_source is not None:runtime['commission_source']=commission_source
    work = Path(PINS['work'])
    assert work.is_dir() and not (work / 'PREPARED_NATIVE_LIVE_RUNTIME.json').exists(), 'UNKNOWN_PREPARATION_INSPECT'
    p = work / 'PREPARED_NATIVE_LIVE_RUNTIME.json'
    raw = _json(runtime)
    T.atomic(p, raw, mode=384)
    base = root / PINS['package']
    st = (base / 'state.ext4').stat()
    with consumer.connect() as c:
        (prepared_at, record_raw, status) = c.execute('SELECT prepared_at,record,status FROM runs WHERE digest=?', (PINS['package'],)).fetchone()
        assert status == 'PREPARED'
        assert c.execute('SELECT digest,run_id,status,record FROM runs WHERE digest=?', (old[0],)).fetchone() == old
    assert cfgpath.read_bytes() == before and (not supervisor._inspect('qf-native-' + record['run_id'] + '.service'))
    result = {'at': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'state': 'UNSELECTED_LIVE_RECORD_PREPARED_NOT_STARTED', 'source_commit': PINS['source'], 'work': str(work), 'package_sha256': PINS['package'], 'receipt_id': receipt, 'archive_sha256': archive_sha, 'producer_id': record['producer_id'], 'run_id': record['run_id'], 'record_sha256': hashlib.sha256(record_raw).hexdigest(), 'new_prepared_at': prepared_at, 'new_runtime_sha256': hashlib.sha256(raw).hexdigest(), 'new_state_image': {'bytes': st.st_size, 'dev': st.st_dev, 'inode': st.st_ino}, 'pairs': record['pairs'], 'profile_sha256': PINS['profile'], 'binding_source_commit': record['account_gate_scope']['source_commit'], 'selected_configuration_unchanged': True, 'old_run_unchanged': True, 'policy_adoption': False, 'record': record}
    if probe_receipt_sha256 is not None:
        result['probe_receipt_sha256']=probe_receipt_sha256
    if renewal_receipt_sha256 is not None:
        result['renewal_receipt_sha256'] = renewal_receipt_sha256
    if development_receipt_sha256 is not None:
        result['development_receipt_sha256'] = development_receipt_sha256
    p = work / 'PREPARATION_RESULT.json'
    T.atomic(p, _json(result), mode=384)
    return result
