"""ARM64 TEST installation with real Root and worker credentials."""

from contextlib import closing
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import errno
import json
import os
from pathlib import Path
import platform
import selectors
import sqlite3
import subprocess
import sys
import unittest
from unittest.mock import patch

from tests import test_nr_paper_process as fixtures


def _child():
    from freqtrade.enums import ExitCheckTuple, ExitType
    from freqtrade.persistence import Trade
    from producer.nr_paper_runtime import native_worker

    receipt = json.loads(sys.stdin.readline())
    case = fixtures.PaperProcess()
    case.now = datetime.fromisoformat(receipt['generated_at'])
    case.pairs, case.run_id, case.digest = receipt['pairs'], receipt['run_id'], receipt['package_sha256']
    inputs = Path(receipt['input_dir'])
    case.state_root = inputs.parent.parent
    case.files = {'strategy.py': (inputs/'strategies/strategy.py').read_bytes()}

    def publish(value):
        print(json.dumps(value), flush=True)

    try:
        case.enterContext(patch('socket.socket.connect', side_effect=AssertionError('NETWORK_FORBIDDEN')))
        with native_worker(receipt):
            db = case.state_root/'consumer.sqlite3'
            with closing(sqlite3.connect(db.as_uri()+'?mode=ro', uri=True)) as read:
                status, = read.execute('SELECT status FROM runs').fetchone()
            for path in (inputs/'config.json', inputs.parent/'control', db):
                if os.access(path, os.W_OK):
                    raise AssertionError('protected_paper_path_writable')
            bot = case.make_bot(receipt)
            frames = case.analyze(bot)
            pair = case.pairs[0]
            tag = frames[pair].iloc[-1]['enter_tag']
            publish(dict(stage=status, uid=os.geteuid(), gid=os.getegid(), pid=os.getpid()))
            op = None
            for line in sys.stdin:
                op = line.strip()
                if op in ('stop','release'):
                    break
                if op == 'enter':
                    result = bot.execute_entry(pair, 20., 100., enter_tag=tag)
                elif op == 'enter_changed_minimum':
                    from freqtrade.exceptions import DependencyException
                    filters = bot.exchange.markets[pair]['info']['filters']
                    floor = next(row for row in filters if row['filterType'] == 'MIN_NOTIONAL')
                    with patch.dict(floor, notional='15'), case.assertRaisesRegex(
                            DependencyException, '^dynamic_minimum_entry_quantity_changed$'):
                        bot.execute_entry(pair, 20., 100., enter_tag=tag)
                    with closing(sqlite3.connect(bot._qf_guard.db)) as db:
                        result = db.execute('SELECT phase,order_id FROM account_native_requests').fetchall()
                    case.assertEqual(Trade.get_open_trades(), [])
                elif op == 'gate':
                    result = bot._qf_guard.allow()
                elif op == 'gate_at_expiry':
                    result = bot._qf_guard.allow(now=datetime.fromisoformat(receipt['expires_at']))
                elif op == 'close':
                    trade, = Trade.get_open_trades()
                    case.rates[pair] = 103.
                    reason = bot.strategy.custom_exit(pair, trade, trade.open_date_utc+timedelta(hours=1), 103., 0.)
                    assert reason == 'freqai_horizon_due'
                    result = bot.execute_trade_exit(trade, 103., ExitCheckTuple(ExitType.CUSTOM_EXIT, reason))
                else:
                    raise AssertionError(op)
                Trade.commit()
                publish(dict(op=op, result=result))
        if op == 'release':
            publish(dict(op=op, result=True))
            sys.stdin.readline()
    finally:
        case.doCleanups()


@unittest.skipUnless(platform.machine() == 'aarch64' and os.geteuid() == 0,
                     'ARM64 fixture with isolated SETUID/SETGID and CHOWN')
class NativePaperRuntime(unittest.TestCase):
    def test_split_process_install_reopen_and_real_sdk_round(self):
        self._run_round(dynamic_fees=False)

    @unittest.skipUnless(os.environ.get('QF_TEST_PAPER_WRITE') and os.environ.get('QF_TEST_FEE_READONLY'),
                         'requires isolated named paper and fee volumes')
    def test_real_fee_original_and_signer_mount(self):
        self._run_round(dynamic_fees=True)

    def test_same_engine_TEST_minimum_quantity(self):
        self._run_round(dynamic_fees=False, minimum=True)

    def test_permitted_quantity_no_longer_matches_exchange_floor(self):
        self._run_round(dynamic_fees=False, minimum=True, change_minimum=True)

    @unittest.skipUnless(os.environ.get('QF_TEST_PAPER_WRITE') and os.environ.get('QF_TEST_FEE_READONLY'),
                         'requires isolated named paper and fee volumes')
    def test_real_fee_original_at_minimum_quantity(self):
        self._run_round(dynamic_fees=True, minimum=True)

    @unittest.skipUnless(os.environ.get('QF_TEST_FT11_PROSPECTIVE'),
                         'requires isolated real read-only /paper-trials mount')
    def test_ft11_prospective_writer_reader_and_test_publication(self):
        from freqtrade import __version__
        self.assertEqual(__version__, '2026.11')
        self._run_round(dynamic_fees=False, prospective=True)

    def _run_round(self, *, dynamic_fees, minimum=False, change_minimum=False, prospective=False):
        from executor.account_native_client import atomic, h, native_paper_engine
        from executor.account_native_root import NativeAccountRoot
        from executor.daily_probe_ctl import stamp
        from executor.freqtrade_bootstrap import verify_engine_runtime
        from freqtrade import __version__ as engine_version
        from producer import nr_paper_outcome
        from producer import nr_paper_custody
        from producer.nr_paper_custody import custody_tick, paper_location
        from producer.nr_paper_outcome import read_retained_round
        from producer import nr_paper_process, nr_paper_runtime
        from producer.nr_paper_runtime import confirm_native_load, observe_native, prepare_native

        case = fixtures.PaperProcess('test_reference_fee_native_eth') if dynamic_fees else fixtures.PaperProcess()
        self.addCleanup(case.doCleanups)
        if prospective:
            case.forward_engine = '2026.11'
        case.setUp()
        case.state_root.parent.chmod(0o755)
        mount = Path(os.environ['QF_TEST_PAPER_WRITE']) if dynamic_fees else case.state_root.parent
        shared, experiments = mount/'native_frozen_rounds', mount/'native_ft11_trials'
        if prospective:
            from tests.test_nr_selected_shadow import IO, P, S
            from tests.test_frozen_package_publication import CountedKey
            from producer import native_paper_host

            writer = Path(os.environ['QF_TEST_FT11_PROSPECTIVE'])
            experiments = writer/'native_frozen_rounds'
            self.assertTrue(os.statvfs('/paper-trials').f_flag & os.ST_RDONLY)
            self.assertTrue(writer.samefile('/paper-trials'))
            key = CountedKey()
            core_root = case.f.root
            public_key = IO.C.public_key_hex(key.public_key())
            S.atomic(core_root/'handoff/HANDOFF.json', dict(producer_id='research-01', public_key=public_key))
            forward = core_root/'config/forward_prepare.json'
            S.atomic(forward, dict(case.forward_config, paper_shadow={'selection_id':'a'*64}))
            waiting = IO.native_prepare_forward_paper(core_root, signer=key)
            self.assertEqual(waiting['state'], 'FORWARD_PACKAGE_WAIT_SHADOW', waiting)
            self.assertEqual(key.calls, 0)
            view = native_paper_host.selection_view(core_root, S.file_hash(forward))
            self.assertEqual(view['paper_engine'], engine_version)
            self.assertEqual(view['prepared_sha256'], S.file_hash(case.prepared))
            request = core_root/'freeze/forward_signing'/(view['package_id']+'.json')
            pending = S.load(request)
            self.assertIsNone(pending['shadow_arm'])
            case.unsigned = S.canonical(pending['unsigned_manifest'])
            case.digest = view['package_sha256']
            self.assertEqual(S.digest(case.unsigned), case.digest)
        for module in (nr_paper_custody, nr_paper_outcome):
            self.enterContext(patch.object(module, 'PAPER_SHARED_STATE', shared))
            self.enterContext(patch.object(module, 'PAPER_EXPERIMENT_STATE', experiments))
        case.state_root, case.run_id = paper_location(case.digest, engine_version)
        share = case.state_root.parent
        share.mkdir(mode=0o755)
        case.state_root.mkdir(mode=0o700)
        from executor.position_policy import MINIMUM_ENTRY_SIZING
        opening = dict(entry_sizing=MINIMUM_ENTRY_SIZING, simulation_wallet=500) if minimum else {}
        other_version = '2026.11' if engine_version == '2026.10' else '2026.10'
        other_root, other_id = paper_location(case.digest, other_version)
        self.assertEqual(case.state_root.name, other_root.name)
        self.assertNotEqual(case.run_id, other_id)
        other_root.mkdir(mode=0o700, parents=True)
        existing = other_root/'consumer.sqlite3'
        existing.write_bytes(b'other engine original')
        with self.assertRaisesRegex(ValueError, 'nr_paper_engine'):
            case.stage(paper_engine=other_version, **opening)
        self.assertFalse(list(case.state_root.iterdir()))
        receipt = case.stage(paper_engine=engine_version, **opening)
        params = dict(account_policy=case.position_policy(), simulation_wallet=500, source_commit='5'*40,
                      worker_uid=1000, worker_gid=1000)
        if minimum:
            params['entry_sizing'] = MINIMUM_ENTRY_SIZING
            public_path = Path(receipt['input_dir'])/'public_config.json'
            public_raw = public_path.read_bytes()
            public = json.loads(public_raw)
            with self.assertRaisesRegex(ValueError, 'exclusive_output_conflict:public_config.json'):
                case.stage(entry_sizing=MINIMUM_ENTRY_SIZING, simulation_wallet=501, paper_engine=engine_version)
            self.assertEqual(public_path.read_bytes(), public_raw)
            self.assertEqual(public['simulation_wallet'], '500')
            self.assertEqual(public['entry_sizing'], MINIMUM_ENTRY_SIZING)
            for candidate, reason in (
                (dict(params, entry_sizing='INVALID'), 'paper_entry_sizing'),
                (dict(params, entry_sizing=None), 'paper_opening_config_changed'),
                (dict(params, simulation_wallet=501), 'paper_opening_config_changed'),
            ):
                with self.assertRaisesRegex(ValueError, reason):
                    prepare_native(receipt, **candidate)
            self.assertFalse((case.state_root/'consumer.sqlite3').exists())
        if dynamic_fees:
            case.fee_publish.chmod(0o755)
            params['paper_commission'] = case.fee_spec
        unrelated = Path(receipt['input_dir'])/'not-published.json'
        unrelated.write_text('{}')
        unrelated.chmod(0o600)
        with self.assertRaisesRegex(ValueError, 'runtime_input_members'):
            prepare_native(receipt, **params)
        self.assertEqual((unrelated.stat().st_mode&0o777, unrelated.stat().st_gid), (0o600,os.getegid()))
        unrelated.unlink()
        consumer, binding = prepare_native(receipt, **params)
        engine = native_paper_engine(binding)
        self.assertEqual(engine['freqtrade_version'], engine_version)
        self.assertEqual(engine['image'], receipt['registered_image'])
        if engine_version == '2026.11':
            with self.assertRaisesRegex(RuntimeError, 'freqtrade_bound_version_required'):
                verify_engine_runtime(binding)
            for changes in ({'mode': 'LIVE'}, {'account_execution_role': 'OWNER_DAILY_DIAGNOSTIC'}):
                with self.assertRaisesRegex(ValueError, 'account_fixed_engine_profile_required'):
                    native_paper_engine(dict(binding, **changes))
            for field, wrong in (('platform', 'linux/amd64'), ('image', 'unbound'),
                                 ('sdk_sha256', dict(engine['sdk_sha256'], wallets='0'*64))):
                altered = deepcopy(binding)
                profile = altered['execution_profile']
                profile['engine'][field] = wrong
                altered['execution_profile_sha256'] = h(profile)
                altered['account_gate_scope']['execution_profile_sha256'] = h(profile)
                with self.assertRaisesRegex(ValueError, 'account_fixed_engine_profile_required'):
                    native_paper_engine(altered)
        _, same = prepare_native(receipt, **params)
        self.assertEqual(same, binding)
        self.assertEqual((consumer.db.stat().st_uid, consumer.db.stat().st_gid, consumer.db.stat().st_mode&0o777),
                         (0,1000,0o640))
        with self.assertRaisesRegex(ValueError, 'runtime_registry_conflict'):
            prepare_native(receipt, **dict(params, source_commit='6'*40))
        pins = {k:receipt[k] for k in ('run_id','package_sha256','prepared_sha256','public_config_sha256')}
        expired_at = datetime.fromisoformat(receipt['expires_at']) + timedelta(seconds=1)

        def expired_stage():
            with (patch.object(nr_paper_process,'datetime',wraps=datetime) as environment,
                  patch.object(nr_paper_runtime,'datetime',wraps=datetime) as runtime):
                environment.now.return_value = runtime.now.return_value = expired_at
                with self.assertRaisesRegex(ValueError,'expired_or_future'):
                    nr_paper_process.read_stage(case.state_root,**pins)
                return nr_paper_runtime.read_native_stage(case.state_root,**pins)

        with self.assertRaisesRegex(ValueError,'expired_registered_book'):
            expired_stage()

        work = case.state_root/case.digest
        log = self.enterContext((case.state_root.parent/'worker.stderr').open('w+'))
        worker = subprocess.Popen([sys.executable, '-B', '-m', 'tests.test_nr_paper_runtime', 'child'], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=log, text=True, user=1000, group=1000, extra_groups=[])
        def cleanup():
            worker.stdin.close()
            try:
                worker.wait(timeout=10)
            except subprocess.TimeoutExpired:
                worker.kill()
                worker.wait(timeout=5)
            worker.stdout.close()
        self.addCleanup(cleanup)
        selector = self.enterContext(selectors.DefaultSelector())
        selector.register(worker.stdout, selectors.EVENT_READ)

        def output():
            if not selector.select(20):
                self.fail('paper worker did not report')
            line = worker.stdout.readline()
            if not line:
                log.seek(0)
                self.fail(log.read()[-5000:])
            return json.loads(line)

        def send(line):
            worker.stdin.write(line+'\n')
            worker.stdin.flush()

        def order(op):
            send(op)
            value = output()
            self.assertEqual(value['op'], op)
            return value['result']

        send(json.dumps(receipt))
        self.assertEqual(output(), dict(stage='PREPARED', uid=1000, gid=1000, pid=worker.pid))
        self.assertFalse(order('enter'))
        with self.assertRaises(BlockingIOError):
            prepare_native(receipt, **params)
        self.assertEqual(consumer.db.stat().st_mode&0o777, 0o640)
        loaded = confirm_native_load(consumer, binding, pid=worker.pid)
        self.assertFalse(loaded['exchange_credentials_present'])

        control = work/'control/entry_gate.json'
        root = NativeAccountRoot(consumer, binding, worker_uid=1000)
        exported = set()

        def poll(first_pair_price=100., *, custody=False, at=None):
            def quotes(pairs):
                now = at or datetime.now(timezone.utc)
                return {p:dict(mark=Decimal(str(first_pair_price if i==0 else 100.)), observed_at=stamp(now))
                        for i,p in enumerate(pairs)}
            from executor import freqtrade_supervisor as supervisor
            risk = supervisor.risk_control
            now = lambda: at or datetime.now(timezone.utc)
            with (patch.object(supervisor, 'risk_control', side_effect=lambda *args:risk(*args, now=at)),
                  patch.object(root, 'clock', side_effect=now),
                  patch.object(root.gate, 'clock', side_effect=now)):
                if custody:
                    readback, notices = custody_tick(consumer,binding,root,pid=worker.pid,exported=exported,
                        quote_source=quotes)
                    return readback['account_gate'], notices
                return observe_native(consumer, binding, root, pid=worker.pid, quote_source=quotes,
                                      capture_plan=None)

        selected = work/'control/worker_selected.json'
        identity = json.loads(selected.read_bytes())
        atomic(selected, dict(identity, start_ticks=identity['start_ticks']+1), mode=0o440)
        with self.assertRaisesRegex(ValueError, 'observer_unselected_worker'):
            poll(custody=True)
        self.assertFalse(control.exists())
        ready = control.with_name('shadow_ready.json')
        self.assertFalse(ready.exists())
        atomic(selected, identity, mode=0o440)
        if dynamic_fees:
            case.publish_fees(('-.0001','.00035'),('.00022','.00047'))
            poll(custody=True)
            self.assertFalse(ready.exists())
            self.assertEqual(case.publish_fees(('.00015','.00035'),('.00022','.00047')),case.entry_fee_sha)
            current = case.fee_publish/'CURRENT.json'
            current.chmod(0o600)
            poll(custody=True)
            self.assertFalse(ready.exists())
            current.chmod(0o644)
        _, pending = poll(custody=True)
        self.assertEqual(pending, [])
        proof = None
        if engine_version == '2026.10' or prospective:
            proof = json.loads(ready.read_bytes())
            self.assertEqual(proof['state'], 'RUNNING_KEYLESS_TEST')
            self.assertEqual(proof['control_sha256'], fixtures.P.S.file_hash(control))
            self.assertFalse(proof['exchange_credentials_present'])
            self.assertEqual((proof['package_sha256'],proof['prepared_sha256']),
                             (receipt['package_sha256'],receipt['prepared_sha256']))
            self.assertEqual((ready.stat().st_uid,ready.stat().st_mode&0o777), (0,0o444))
        else:
            self.assertFalse(ready.exists())
        if prospective:
            query = ("import json,os,sys\n"
                     "from tests.test_nr_selected_shadow import IO\n"
                     "assert os.getuid() == os.getgid() == 1000\n"
                     "reading = IO._native_shadow_ready(sys.argv[1].encode(),sys.argv[2],sys.argv[3],paper_engine='2026.11')\n"
                     "assert reading == json.loads(sys.argv[4]), reading\n")
            arm = {k:proof[k] for k in ('run_id','public_config_sha256')}
            subprocess.run([sys.executable,'-B','-c',query,case.unsigned.decode(),case.digest,
                            receipt['prepared_sha256'],json.dumps(arm)],
                           user=1000,group=1000,extra_groups=[],check=True,timeout=10)
            for field, value in (('engine','2026.10'),('run_id','paper-'+case.digest[:32]),
                                 ('prepared_sha256','b'*64),('exchange_credentials_present',True)):
                atomic(ready, dict(proof, **{field:value}), mode=0o444)
                refused = IO.native_prepare_forward_paper(core_root, signer=key)
                self.assertEqual(refused['state'],'FORWARD_PACKAGE_WAIT_SHADOW',refused)
                self.assertEqual(key.calls,0)
            atomic(ready, proof, mode=0o444)
            publication = IO.native_prepare_forward_paper(core_root, signer=key)
            self.assertEqual(publication['state'],'FORWARD_PACKAGE_QUEUED',publication)
            self.assertEqual(key.calls,1)
            self.assertEqual(S.load(request)['shadow_arm'],arm)
            self.assertEqual(publication['replay_registration']['status'],'REGISTERED')
            from executor.intake_v1 import Intake
            [(_, _, package_zip, manifest)] = IO._native_package_rows(core_root)
            self.assertTrue(manifest['test'])
            vault = Intake(case.f.f.root/'isolated_ft11_intake')
            vault.register('research-01',public_key,manifest,trusted_receipt_sha256='1'*64,receiver='Main')
            result = vault.package(package_zip.read_bytes())
            self.assertEqual((result['status'],result['manifest_sha256']),('VERIFIED',case.digest))
            self.assertFalse(result['checks']['profitability_accepted'])
            duplicate = dict(result,duplicate=True)
            self.assertEqual(vault.package(package_zip.read_bytes()),duplicate)
            from tests.test_r55_feedback_native_mini import Hub, Response
            receipt_path = '/api/research/package_receipt/research-01/'+case.digest
            verification = Hub(key)

            class LocalReceipt:
                def open(_, http_request, timeout):
                    self.assertEqual(http_request.get_method(),'GET')
                    self.assertEqual(http_request.full_url,IO.HUB+receipt_path)
                    envelope = next(v for k,v in http_request.header_items() if k.lower() == 'x-qf-read-envelope')
                    signed = verification.verify(json.loads(envelope))
                    self.assertEqual((signed['method'],signed['path'],signed['producer_id']),
                                     ('GET',receipt_path,'research-01'))
                    return Response(S.canonical(duplicate))

            self.assertEqual(json.loads(IO.native_signed_get(receipt_path, signer=key,
                opener_factory=LocalReceipt)),duplicate)
        if dynamic_fees:
            query = ("import json,os,sys\n"
                     "from tests.test_nr_selected_shadow import IO\n"
                     "assert os.statvfs('/papers').f_flag & os.ST_RDONLY\n"
                     "reading = IO._native_shadow_ready(sys.argv[1].encode(),sys.argv[2],sys.argv[3])\n"
                     "assert reading == json.loads(sys.argv[4]), reading\n")
            expected = {k:proof[k] for k in ('run_id','public_config_sha256')} if proof else None
            subprocess.run([sys.executable,'-B','-c',query,case.unsigned.decode(),case.digest,
                            receipt['prepared_sha256'],json.dumps(expected)],
                           user=1000,group=1000,extra_groups=[],check=True,timeout=10)
        previous = json.loads(control.read_bytes())
        previous['paper_process']['start_ticks'] += 1
        atomic(control, previous, mode=0o444)
        self.assertEqual(order('gate'), [False, 'paper_process_unobserved'])
        poll()
        self.assertFalse(order('enter'))
        self.assertEqual(poll()[0]['permit_state'], 'AUTHORIZED')
        if change_minimum:
            self.assertEqual(order('enter_changed_minimum'), [['ABORTED_BEFORE_CREATE', None]])
            self.assertFalse(order('enter'))
            return
        self.assertTrue(order('enter'))
        before_fill = json.loads(control.read_bytes())
        poll()
        after_fill = json.loads(control.read_bytes())
        self.assertEqual(after_fill['reconciliation'], 'PASS')
        self.assertNotEqual(after_fill['snapshot_sha256'], before_fill['snapshot_sha256'])
        self.assertEqual(expired_stage(),receipt)
        self.assertEqual(order('gate_at_expiry'),[False,'entry_control_closed'])
        self.assertFalse(order('enter'))
        if dynamic_fees:
            exit_fee_sha = case.publish_fees(('.00017','.00033'),('.00024','.00043'))
        self.assertTrue(order('close'))
        plan, = (work/'state/paper_entry_plans').glob('*.json')
        original = json.loads(plan.read_bytes())
        if minimum:
            self.assertEqual(binding['account_gate_scope']['entry_sizing'], MINIMUM_ENTRY_SIZING)
            position = original['position_plan']
            self.assertEqual(position['entry_sizing'],MINIMUM_ENTRY_SIZING)
            self.assertGreater(Decimal(position['original_allocation_notional']),Decimal(position['notional']))
            self.assertEqual(Decimal(original['order_plan']['amount']),Decimal(position['amount']))
            print(json.dumps(dict(scope='OFFICIAL_ARM64_TEST_WITHOUT_VENUE',engine=engine_version,
                source_amount=position['amount'],notional=position['notional'],
                uncapped_signal_allocation=position['original_allocation_notional'],
                selected_sizing=position['entry_sizing'],fills_reconciled=after_fill['reconciliation'],
                no_real_order=True),sort_keys=True),flush=True)
        context = json.loads(original['opportunities'][case.pairs[0]])
        slot = datetime.fromisoformat(context['candle_closed_at'])
        cutoff = slot+timedelta(seconds=params['account_policy']['signal_ttl_seconds'])
        archive = work/'paper_closed_rounds'/(plan.stem+'.json')
        if dynamic_fees:
            failure = OSError(errno.EIO,'isolated temporary read failure')
            with patch.object(nr_paper_outcome,'_paper_fee_originals',side_effect=failure):
                _, retry = poll(103.,custody=True)
            self.assertEqual([(x['state'],x['plan_sha256']) for x in retry],[('INCOMPLETE',plan.stem)])
            self.assertFalse(archive.exists())
        early_wait = datetime.now(timezone.utc) < cutoff
        if early_wait:
            _, pending = poll(103., custody=True)
            self.assertEqual(pending,[dict(plan_sha256=plan.stem,state='WAIT_ORIGINAL_SIGNAL_WINDOW')])
            saved_archive = archive.read_bytes()
            self.assertFalse((archive.parent/'slots').exists())
        observed = max(datetime.now(timezone.utc), cutoff)+timedelta(seconds=1)
        with patch.object(nr_paper_outcome, 'read_closed_round', wraps=nr_paper_outcome.read_closed_round) as capture:
            _, sealed = poll(103., custody=True, at=observed)
        loc, = sealed
        self.assertEqual(loc.pop('state'),'RETAINED')
        self.assertEqual(exported,{plan.stem})
        self.assertEqual(capture.call_count, 0 if early_wait else 1)
        if early_wait:
            self.assertEqual(saved_archive, archive.read_bytes())
        control_pin = fixtures.P.S.file_hash(control)
        self.assertEqual(poll(103., custody=True, at=observed+timedelta(seconds=1))[1],[])
        self.assertNotEqual(fixtures.P.S.file_hash(control), control_pin)
        closed = read_retained_round(case.state_root, **loc)
        if engine_version == '2026.11':
            self.assertEqual(loc['engine_version'], engine_version)
            legacy = {key:value for key,value in loc.items() if key != 'engine_version'}
            with self.assertRaisesRegex(ValueError, 'nr_paper_outcome_archive_engine'):
                read_retained_round(case.state_root, **legacy)
        else:
            self.assertNotIn('engine_version', loc)
        execution = closed['round_execution']
        self.assertEqual(closed['state'],'CLOSED')
        charges = tuple(Decimal(execution['fees'][leg]['amount']) for leg in ('open','close'))
        quantity = Decimal(execution['fills'][0]['quantity'])
        net = quantity*3-sum(charges)+Decimal(execution['funding_fees'])
        self.assertEqual(Decimal(execution['net_profit']),net.quantize(Decimal('.00000001')))
        if dynamic_fees:
            import ast
            from tests.test_nr_selected_shadow import nr

            parsed = ast.parse(case.files['strategy.py'])
            names = {'EXECUTION_COMMISSION_READ','COMMISSION_OBSERVATIONS'}
            frozen = {node.targets[0].id:ast.literal_eval(node.value) for node in parsed.body
                      if isinstance(node,ast.Assign) and isinstance(node.targets[0],ast.Name)
                      and node.targets[0].id in names}
            request, = closed['round_execution']['entry_request_evidence']['requests']
            body = json.loads(request['body'])
            _, quotes, ref = nr.F._nr_paper_reference(closed,request,body,frozen)
            self.assertEqual(ref['request_sha256'], request['body_sha256'])
            self.assertNotIn('commission_quote',body)
            self.assertEqual(quotes[case.pairs[0]]['fee_rate'],'0.00035')
            self.assertEqual(quotes[case.pairs[1]]['fee_rate'],'0.00047')
            fee_originals = json.loads(closed['originals']['reference_fees'])
            self.assertEqual(fee_originals['fills']['EXIT']['source_sha256'],exit_fee_sha)
            self.assertEqual(fee_originals['fills']['EXIT']['order']['fee']['rate'],.00033)
            fee_expectation = ((Decimal('.002625'), Decimal('.00254925')) if minimum else
                               (Decimal('.01526'), Decimal('.01481964')))
            if minimum:
                self.assertEqual(quantity, Decimal('0.075'))
            self.assertEqual(tuple(n.quantize(Decimal('.00000001')) for n in charges), fee_expectation)
            revisions = dict(fee_originals['sources'],**{exit_fee_sha:'{}'})
            changed = dict(closed, originals=dict(closed['originals'],
                reference_fees=json.dumps(dict(fee_originals,sources=revisions))))
            with self.assertRaisesRegex(ValueError,'NR_PAPER_REFERENCE_FEE_ORIGINAL'):
                nr.F._nr_paper_reference(changed,request,body,frozen)
            exit_fill = dict(fee_originals['fills']['EXIT'],role='maker')
            wrong_role = dict(fee_originals['fills'],EXIT=exit_fill)
            changed['originals']['reference_fees'] = json.dumps(dict(fee_originals,fills=wrong_role))
            with self.assertRaisesRegex(ValueError,'NR_PAPER_REFERENCE_FEE_ORIGINAL'):
                nr.F._nr_paper_reference(changed,request,body,frozen)
        elif minimum:
            quantity = Decimal(position['amount'])
            open_rate, close_rate = Decimal('100'), Decimal('103')
            fixture_fee = Decimal('0.0008')
            self.assertEqual(quantity, Decimal('0.075'))
            expected_net = quantity * ((close_rate - open_rate) - (open_rate + close_rate) * fixture_fee)
            self.assertEqual(Decimal(execution['net_profit']), expected_net)
        else:
            self.assertEqual(execution['net_profit'],'1.2371936')
        locator, = (archive.parent/'slots').glob('*/*.json')
        query = ("import hashlib,json,os,pathlib,sys\n"
                 "from producer.paper_forward_comparison import read_retained_paper_slot\n"
                 "archive, locator, root = map(pathlib.Path, sys.argv[1:4])\n"
                 "assert not any(os.access(p, os.W_OK) for p in (archive, locator, locator.parent))\n"
                 "assert hashlib.sha256(archive.read_bytes()).hexdigest() == json.loads(locator.read_bytes())['archive_sha256']\n"
                 "try:\n"
                 " result = read_retained_paper_slot(root, **json.loads(sys.argv[4]), owner=0)\n"
                 "except ValueError as error:\n"
                 " assert sys.argv[5] == '2026.11' and str(error) == 'nr_paper_slot_locator'\n"
                 "else:\n"
                 " assert sys.argv[5] == '2026.10' and result['state'] == 'CLOSED' and result['event']['reconcile'] == 'PASS'\n"
                 "result = read_retained_paper_slot(root, **json.loads(sys.argv[4]), owner=0, engine_version=sys.argv[5])\n"
                 "assert result['state'] == 'CLOSED' and result['event']['reconcile'] == 'PASS'\n"
                 "try:\n"
                 " read_retained_paper_slot(root, **json.loads(sys.argv[4]), owner=0, engine_version='2027.1')\n"
                 "except ValueError as error:\n"
                 " assert str(error) == 'nr_paper_slot_locator'\n"
                 "else:\n"
                 " raise AssertionError('mismatched engine returned an archive')\n")
        slot_query = dict(run_id=receipt['run_id'], package_sha256=case.digest,
                          public_config_sha256=receipt['public_config_sha256'], pair=case.pairs[0],
                          signal_at=context['candle_closed_at'])
        read_root, read_archive, read_locator = case.state_root, archive, locator
        if dynamic_fees:
            read_root = Path('/papers')/read_root.relative_to(share.parent)
            read_archive = read_root/archive.relative_to(case.state_root)
            read_locator = read_root/locator.relative_to(case.state_root)
        subprocess.run([sys.executable, '-B', '-c', query, str(read_archive), str(read_locator),
                        str(read_root), json.dumps(slot_query), engine_version], check=True,
            user=1000, group=1000, extra_groups=[], text=True, timeout=10)
        for original in (archive, locator):
            self.assertEqual((original.stat().st_uid,original.stat().st_gid,original.stat().st_mode&0o777), (0,1000,0o440))
        self.assertTrue(order('release'))
        self.assertIsNone(worker.poll())
        with self.assertRaisesRegex(ValueError, 'load_process_binding'):
            poll(103.)
        send('stop')
        self.assertEqual(worker.wait(timeout=20), 0)
        with self.assertRaises(FileNotFoundError):
            confirm_native_load(consumer, binding, pid=worker.pid)
        original_db = consumer.db.read_bytes()
        aborted = subprocess.run([sys.executable, '-B', '-c',
                                  "import os,sqlite3,sys\n"
                                  "db=sqlite3.connect(sys.argv[1])\n"
                                  "db.execute('PRAGMA cache_size=1')\n"
                                  "db.execute('BEGIN IMMEDIATE')\n"
                                  "db.execute('UPDATE runs SET record=?,status=?',(b'broken'*90000,'TEST_UNCOMMITTED'))\n"
                                  "os._exit(23)", str(consumer.db)], check=False, timeout=10)
        self.assertEqual(aborted.returncode, 23)
        self.assertTrue(consumer.db.with_name('consumer.sqlite3-journal').is_file())
        self.assertNotEqual(consumer.db.read_bytes(), original_db)
        with self.assertRaises(sqlite3.OperationalError):
            expired_stage()
        with self.assertRaisesRegex(ValueError,'expired_book_recovery_identity'):
            nr_paper_runtime.expired_native_binding(receipt,restore_as=dict(binding,run_id='different'))
        self.assertEqual(nr_paper_runtime.expired_native_binding(receipt,restore_as=binding),binding)
        self.assertEqual(expired_stage(),receipt)
        _, reopened = prepare_native(receipt, **params)
        self.assertEqual(reopened, binding)
        self.assertEqual(consumer.db.stat().st_mode&0o777, 0o640)
        self.assertEqual(consumer.db.read_bytes(), original_db)
        self.assertEqual(read_retained_round(case.state_root, **loc), closed)
        self.assertEqual(existing.read_bytes(), b'other engine original')
        if engine_version == '2026.11' and not prospective:
            self.assertFalse(ready.exists())
        if prospective:
            with patch.object(IO,'datetime',wraps=datetime) as reader_clock:
                reader_clock.now.return_value = expired_at
                self.assertIsNone(IO._native_shadow_ready(case.unsigned,case.digest,
                    receipt['prepared_sha256'],paper_engine='2026.11'))
        print('NR_PAPER_SPLIT_ROUND '+json.dumps(dict(
            root_uid=os.geteuid(), worker_uid=1000, worker_pid=worker.pid, package=case.digest,
            plan=plan.stem, event=closed['event']['event_id'], source=closed['source_sha256'],
            archive=loc['archive_sha256'], reconcile=closed['event']['reconcile'],
            net_profit=closed['round_execution']['net_profit'],
            registry_mode=oct(consumer.db.stat().st_mode&0o777), image=loaded['engine_image'],
            early_wait_verified=early_wait,
            custody_auto_capture=True, signer_readonly_mount=dynamic_fees or prospective,
            reference_fee_archive_verified=dynamic_fees,
            readiness_sha256=fixtures.P.S.file_hash(ready) if proof else None,
            scope='KEYLESS_ISOLATED_TEST_WITH_FIXTURE_MARKET')),flush=True)


class PortfolioPendingEntryCash(unittest.TestCase):
    def test_only_unfilled_cash_counts_for_an_observed_original_limit(self):
        from executor.account_native_root import _pending_paper_entry_cash
        from producer.contract_v1 import ContractError

        intent = dict(leverage='2', order_plan=dict(amount='10', price='5', fee_rate='0.001', ordertype='limit'))
        row = dict(amount=10.0, filled=0.0, price=5.0)
        for filled, expected in ((0.0,'25.05'), (4.0,'15.03'), (10.0,'0')):
            with self.subTest(filled=filled):
                self.assertEqual(_pending_paper_entry_cash(dict(row, filled=filled), intent), Decimal(expected))
        for changed in (dict(price=5.1), dict(filled=11.0), dict(amount=9.0)):
            with self.subTest(changed=changed):
                with self.assertRaisesRegex(ContractError, 'paper_pending_entry_bound_to_original_limit'):
                    _pending_paper_entry_cash(dict(row, **changed), intent)


class PaperTerminalSelection(unittest.TestCase):
    def test_original_zero_fill_cancel_is_not_a_closed_round(self):
        from executor.freqtrade_supervisor import collect_native
        from producer.nr_paper_custody import _settled_plans, _terminal_without_fill

        with patch.object(sys,'path',[str(Path(__file__).resolve().parent),*sys.path]):
            from test_r40_cancel_terminal import Cancel

        case = Cancel('test_cancel_durable_before_delete_settles_and_repeat_preserves_receipt')
        self.addCleanup(case.doCleanups)
        case.setUp()
        # The borrowed fixture stubs freqtrade in sys.modules and patches the
        # bootstrap in setUp and undoes it only in tearDown; without this every
        # later test in the same process inherits the stubs.
        self.addCleanup(case.tearDown)
        oid, before = case.cancel_delete()
        case.now += timedelta(seconds=1)
        case.poll()
        self.assertEqual(case.roots(),[('SETTLED',oid)])
        snapshot = collect_native(case.state,case.record)
        with closing(sqlite3.connect(case.consumer.db)) as db:
            body, receipt = map(json.loads,db.execute('SELECT body,receipt FROM account_gate_intents').fetchone())

        def selection():
            return _settled_plans(case.consumer,case.peer,case.base,set(),snapshot_sha256=snapshot['snapshot_sha256'])

        self.assertEqual(selection(),[])
        with patch.object(case.peer,'terminal_cancel',return_value=None):
            with self.assertRaisesRegex(ValueError,'custody_settled_plan_missing'):
                selection()
        item = dict(state_path=case.state,record=case.record)
        order = dict(order_id=oid,ft_pair=body['pair'],status='canceled',ft_is_open=0,
                     ft_trade_id=1,amount=before['amount'],remaining=before['amount'],filled=0)
        retained = dict(orders=[order],trades=[dict(id=1,is_open=0)])
        self.assertTrue(_terminal_without_fill(case.peer,item,body,receipt,retained))
        retained['orders'][0] = dict(order,filled='.001')
        self.assertFalse(_terminal_without_fill(case.peer,item,body,receipt,retained))


class BorrowedFixtureLeavesNoState(unittest.TestCase):
    def test_paper_terminal_selection_restores_modules_and_patches(self):
        from unittest import mock
        before_modules = {k: v for k, v in sys.modules.items() if k.split('.')[0] == 'freqtrade'}
        before_patches = list(mock._patch._active_patches)
        result = unittest.TestResult()
        PaperTerminalSelection('test_original_zero_fill_cancel_is_not_a_closed_round').run(result)
        self.assertEqual(result.errors + result.failures, [])
        self.assertEqual({k: v for k, v in sys.modules.items() if k.split('.')[0] == 'freqtrade'}, before_modules)
        self.assertEqual(mock._patch._active_patches, before_patches)


if __name__ == '__main__':
    if sys.argv[1:] == ['child']:
        _child()
    else:
        unittest.main()
