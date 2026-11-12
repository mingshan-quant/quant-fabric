"""Owner coordinator only. Existing exact Consumer.prepare; never called by Main.
"""
from pathlib import Path
import re
FIXED = {'release': '/opt/quant-fabric/06_services/research-executor-v1/releases/r55-frozen-checkpoint-renewal-20261112-r185', 'source': 'df6a8593828941eb58a8693c9ca04b83b562b893', 'manifest': 'd605213fcd490c8bda16886c0520d5cc8ab5a660ad163c8236df139134271803', 'profile': '0d0dae00db9b486dcccc00d3448e8d4efb1bee1282d23331237b234a7fc8be27'}

def prepare_exact_unselected(digest, candidate_work):
    assert re.fullmatch('[0-9a-f]{64}',digest), 'EXACT_SIGNED_RECEIPT_REQUIRED'
    assert Path(candidate_work) == Path('/var/lib/quant-fabric-r51-engineering/candidates/r187-owner-coordinated-df6a8593'), 'FIXED_WORK_REQUIRED'
    PINS = dict(FIXED, package=digest, work=candidate_work)
    from dataclasses import replace, asdict
    import sys, json, hashlib, sqlite3, os, datetime
    sys.dont_write_bytecode = True
    sys.path.insert(0, PINS['release'])
    os.environ['QF_EXECUTION_ENVIRONMENT'] = 'LIVE'
    from executor import freqtrade_native_supervisor as N, native_test_rotation as T
    from executor.freqtrade_consumer import Consumer, _ClosingConnection, _json
    from executor.intake_v1 import Intake
    root = Path('/opt/quant-fabric/14_ledgers/research_live_consumer_v1')
    cfgpath = Path('/opt/quant-fabric/09_configs/research_executor_v1/native_live_runtime.json')
    before = cfgpath.read_bytes()
    cfg = json.loads(before)
    manifest = Path(PINS['release']) / 'SOURCE_MANIFEST.json'
    assert hashlib.sha256(manifest.read_bytes()).hexdigest() == PINS['manifest']
    for (name, pin) in json.loads(manifest.read_bytes())['files'].items():
        assert hashlib.sha256((manifest.parent / name).read_bytes()).hexdigest() == pin
    profile = manifest.parent / 'live-profile.json'
    assert hashlib.sha256(profile.read_bytes()).hexdigest() == PINS['profile']
    class ReadOnlyIntake:
        db = Path('/opt/quant-fabric/14_ledgers/research_intake_v1/intake.sqlite3')
    
        def connect(self):
            return sqlite3.connect(self.db.as_uri() + '?mode=ro', uri=True, factory=_ClosingConnection)
        key = Intake.key
    intake = ReadOnlyIntake()
    with intake.connect() as c:
        row = c.execute('SELECT receipt,status,archive FROM packages WHERE digest=?', (PINS['package'],)).fetchone()
        assert row and row[1] == 'VERIFIED'
        receipt = row[0]
        archive_sha = hashlib.sha256(row[2]).hexdigest()
        assert c.execute('SELECT count(*)FROM packages WHERE digest=?', (PINS['package'],)).fetchone()[0] == 1
    consumer = Consumer.__new__(Consumer)
    consumer.directory = root
    consumer.db = root / 'consumer.sqlite3'
    consumer.intake = intake
    with consumer.connect() as c:
        old = c.execute('SELECT digest,run_id,status,record FROM runs WHERE digest=?', (cfg['selected_package_sha256'],)).fetchone()
        assert old and old[2] == 'RUNNING'
        assert c.execute('SELECT status FROM runs WHERE digest=?', (PINS['package'],)).fetchone() is None, 'UNKNOWN_PREPARATION_INSPECT'
    record = consumer.prepare(PINS['package'], native_profile=profile, execution_mode='LIVE')
    assert record['mode'] == 'LIVE' and record['leverage_max'] == 'EXCHANGE' and (record['pairs'] == ['ETH/USDT:USDT', 'SOL/USDT:USDT'])
    limits = replace(N.NativeLimits(**cfg['limits']), release_root=PINS['release'], collector_source_sha256=hashlib.sha256((manifest.parent / 'executor/freqtrade_supervisor.py').read_bytes()).hexdigest())
    supervisor = N.NativeSupervisor(consumer, limits)
    T._prepare_state(supervisor, record)
    plan = supervisor.plan(record)
    proof = T.runtime_configuration(record, plan, limits)
    limits = replace(limits, local_preflight_sha256=hashlib.sha256(_json(proof)).hexdigest())
    supervisor.limits = limits
    supervisor._preflight(record, plan, proof)
    runtime = {'selected_package_sha256': PINS['package'], 'limits': asdict(limits), 'preflight': proof}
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
    p = work / 'PREPARATION_RESULT.json'
    T.atomic(p, _json(result), mode=384)
    return result
