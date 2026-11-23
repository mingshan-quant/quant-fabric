"""ARM64 TEST installation with real Root and worker credentials."""

from contextlib import closing
from datetime import datetime, timedelta, timezone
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
                elif op == 'gate':
                    result = bot._qf_guard.allow()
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
        from executor.account_native_client import atomic
        from executor.account_native_root import NativeAccountRoot
        from executor.daily_probe_ctl import stamp
        from producer import nr_paper_outcome
        from producer.nr_paper_outcome import read_retained_round
        from producer.nr_paper_runtime import confirm_native_load, observe_native, prepare_native

        case = fixtures.PaperProcess()
        self.addCleanup(case.doCleanups)
        case.setUp()
        case.state_root.parent.chmod(0o755)
        share = case.state_root.parent/'shared_paper'
        share.mkdir(mode=0o755)
        case.state_root = share/case.digest
        case.state_root.mkdir(mode=0o700)
        self.enterContext(patch.object(nr_paper_outcome, 'PAPER_SHARED_STATE', share))
        receipt = case.stage()
        params = dict(account_policy=case.position_policy(), simulation_wallet=500, source_commit='5'*40,
                      worker_uid=1000, worker_gid=1000)
        unrelated = Path(receipt['input_dir'])/'not-published.json'
        unrelated.write_text('{}')
        unrelated.chmod(0o600)
        with self.assertRaisesRegex(ValueError, 'runtime_input_members'):
            prepare_native(receipt, **params)
        self.assertEqual((unrelated.stat().st_mode&0o777, unrelated.stat().st_gid), (0o600,os.getegid()))
        unrelated.unlink()
        consumer, binding = prepare_native(receipt, **params)
        _, same = prepare_native(receipt, **params)
        self.assertEqual(same, binding)
        self.assertEqual((consumer.db.stat().st_uid, consumer.db.stat().st_gid, consumer.db.stat().st_mode&0o777),
                         (0,1000,0o640))
        with self.assertRaisesRegex(ValueError, 'runtime_registry_conflict'):
            prepare_native(receipt, **dict(params, source_commit='6'*40))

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

        def poll(first_pair_price=100., capture_plan=None, at=None):
            def quotes(pairs):
                now = at or datetime.now(timezone.utc)
                return {p:dict(mark=str(first_pair_price if i==0 else 100.), observed_at=stamp(now))
                        for i,p in enumerate(pairs)}
            from executor import freqtrade_supervisor as supervisor
            risk = supervisor.risk_control
            now = lambda: at or datetime.now(timezone.utc)
            with (patch.object(supervisor, 'risk_control', side_effect=lambda *args:risk(*args, now=at)),
                  patch.object(root, 'clock', side_effect=now),
                  patch.object(root.gate, 'clock', side_effect=now)):
                return observe_native(consumer, binding, root, pid=worker.pid, quote_source=quotes,
                                      capture_plan=capture_plan)

        selected = work/'control/worker_selected.json'
        identity = json.loads(selected.read_bytes())
        atomic(selected, dict(identity, start_ticks=identity['start_ticks']+1), mode=0o440)
        with self.assertRaisesRegex(ValueError, 'observer_unselected_worker'):
            poll()
        self.assertFalse(control.exists())
        atomic(selected, identity, mode=0o440)
        poll()
        previous = json.loads(control.read_bytes())
        previous['paper_process']['start_ticks'] += 1
        atomic(control, previous, mode=0o444)
        self.assertEqual(order('gate'), [False, 'paper_process_unobserved'])
        poll()
        self.assertFalse(order('enter'))
        self.assertEqual(poll()[0]['permit_state'], 'AUTHORIZED')
        self.assertTrue(order('enter'))
        poll()
        self.assertFalse(order('enter'))
        self.assertTrue(order('close'))
        plan, = (work/'state/paper_entry_plans').glob('*.json')
        context = json.loads(json.loads(plan.read_bytes())['opportunities'][case.pairs[0]])
        slot = datetime.fromisoformat(context['candle_closed_at'])
        cutoff = slot+timedelta(seconds=params['account_policy']['signal_ttl_seconds'])
        archive = work/'paper_closed_rounds'/(plan.stem+'.json')
        early_wait = datetime.now(timezone.utc) < cutoff
        if early_wait:
            _, pending = poll(103., capture_plan=plan.stem)
            self.assertIsNone(pending)
            saved_archive = archive.read_bytes()
            self.assertFalse((archive.parent/'slots').exists())
        observed = max(datetime.now(timezone.utc), cutoff)+timedelta(seconds=1)
        with patch.object(nr_paper_outcome, 'read_closed_round', wraps=nr_paper_outcome.read_closed_round) as capture:
            _, loc = poll(103., capture_plan=plan.stem, at=observed)
        self.assertEqual(capture.call_count, 0 if early_wait else 1)
        if early_wait:
            self.assertEqual(saved_archive, archive.read_bytes())
        control_pin = fixtures.P.S.file_hash(control)
        poll(103., at=observed+timedelta(seconds=1))
        self.assertNotEqual(fixtures.P.S.file_hash(control), control_pin)
        closed = read_retained_round(case.state_root, **loc)
        self.assertEqual((closed['state'],closed['round_execution']['net_profit']), ('CLOSED','1.2371936'))
        locator, = (archive.parent/'slots').glob('*/*.json')
        query = ("import hashlib,json,os,pathlib,sys\n"
                 "from producer.paper_forward_comparison import read_retained_paper_slot\n"
                 "archive, locator, root = map(pathlib.Path, sys.argv[1:4])\n"
                 "assert not any(os.access(p, os.W_OK) for p in (archive, locator, locator.parent))\n"
                 "assert hashlib.sha256(archive.read_bytes()).hexdigest() == json.loads(locator.read_bytes())['archive_sha256']\n"
                 "result = read_retained_paper_slot(root, **json.loads(sys.argv[4]), owner=0)\n"
                 "assert result['state'] == 'CLOSED' and result['event']['reconcile'] == 'PASS'\n")
        slot_query = dict(run_id=receipt['run_id'], package_sha256=case.digest,
                          public_config_sha256=receipt['public_config_sha256'], pair=case.pairs[0],
                          signal_at=context['candle_closed_at'])
        subprocess.run([sys.executable, '-B', '-c', query, str(archive), str(locator),
                        str(case.state_root), json.dumps(slot_query)], check=True,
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
        _, reopened = prepare_native(receipt, **params)
        self.assertEqual(reopened, binding)
        self.assertEqual(consumer.db.stat().st_mode&0o777, 0o640)
        self.assertEqual(consumer.db.read_bytes(), original_db)
        self.assertEqual(read_retained_round(case.state_root, **loc), closed)
        print('NR_PAPER_SPLIT_ROUND '+json.dumps(dict(
            root_uid=os.geteuid(), worker_uid=1000, worker_pid=worker.pid, package=case.digest,
            plan=plan.stem, event=closed['event']['event_id'], source=closed['source_sha256'],
            archive=loc['archive_sha256'], reconcile=closed['event']['reconcile'],
            net_profit=closed['round_execution']['net_profit'],
            registry_mode=oct(consumer.db.stat().st_mode&0o777), image=loaded['engine_image'],
            early_wait_verified=early_wait,
            scope='KEYLESS_ISOLATED_TEST_WITH_FIXTURE_MARKET')),flush=True)


if __name__ == '__main__':
    if sys.argv[1:] == ['child']:
        _child()
    else:
        unittest.main()
