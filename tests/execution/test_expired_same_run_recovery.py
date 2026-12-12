"""Expiry recovery call-path regression; synthetic DB, mocked host actuators only.

Uses actual Consumer prepare/resume, NativeSupervisor plan, recover_same_run,
_start_reserved, ordinary_slot and runtime preflight. No actual boot/engine claim.
The shared deterministic intake fixture explicitly mocks signature verification.
"""
from contextlib import ExitStack
from dataclasses import asdict, replace
from datetime import timedelta
import json
import os
from pathlib import Path
import sqlite3
import sys
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'tests')]
from executor import native_recovery_v1 as R, freqtrade_native_supervisor as N
from producer.contract_v1 import sha256
from test_freqtrade_consumer import NOW
from test_native_supervisor import limits


class ExpiredRecovery(unittest.TestCase):
    def test_expired_prepared_run_restarts_same_open_ledger_without_reopening_entries(self):
        from test_r55_ft10_execution import Preparation
        case=Preparation('test_new10_prepare_and_resume_bound_to_protected_profile')
        case.setUp();self.addCleanup(case.tearDown)
        digest=case.add('2026.10');profile=case.make_profile()
        first=case.c.prepare(digest,now=NOW,native_profile=profile)
        resumed=case.c.prepare(digest,now=NOW+timedelta(hours=2))
        self.assertTrue(resumed['resumed']);self.assertFalse(resumed['new_entries_allowed'])
        self.assertEqual(resumed['expires_at'],first['expires_at'])
        record=case.c._authoritative(resumed)
        base=case.c.directory/digest;control=base/'control';control.mkdir()
        bootstrap=(ROOT/'executor/freqtrade_bootstrap.py').read_bytes()
        (base/'input/qf_runtime_bootstrap.py').write_bytes(bootstrap)
        (base/'input/qf_runtime_bootstrap.py').chmod(0o644)
        original=N._json(dict(reason='CURRENT_TEST_PACKAGE',run_id=record['run_id'],package_sha256=digest))
        (control/'native_current_start_attempt.json').write_bytes(original)
        lock=case.c.directory/'single_bot.lock';lock.touch(mode=0o600)
        state=base/'state';trades=state/'trades.dryrun.sqlite'
        with sqlite3.connect(trades)as db:
            db.execute('CREATE TABLE trades(id INTEGER PRIMARY KEY,is_open INTEGER,pair TEXT,amount TEXT)')
            db.execute('INSERT INTO trades VALUES(1,1,?,?)',(record['pairs'][0],'0.01'))
        trades.chmod(0o600)
        with case.c.connect()as db:
            db.execute("UPDATE runs SET status='UNVERIFIED'")
            db.execute('CREATE TABLE held(id TEXT,state TEXT)')
            db.execute("INSERT INTO held VALUES('existing','UNKNOWN')")
        boot='aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee'
        policy=dict(selected_package_sha256=digest,run_id=record['run_id'],record_sha256=sha256(R.encoded(record)),
            original_boot_id='bbbbbbbb-bbbb-cccc-dddd-eeeeeeeeeeee',original_start_attempt=R.pin(original))
        lim=replace(limits(),release_root=str(ROOT),execution_profile=record['execution_profile'],
            python_entry=record['execution_profile']['engine']['python_entry'],
            readonly_runtime_mounts=tuple(tuple(v)for v in record['execution_profile']['readonly_runtime_mounts']))
        cfgpath=case.root/'runtime.json'
        cfg=dict(selected_package_sha256=digest,limits=asdict(lim),
            preflight={'schema':'native_current_TEST_runtime_v1'},recovery_policy=policy)
        cfgpath.write_bytes(N._json(cfg))
        supervisor=N.NativeSupervisor(case.c,lim)
        supervisor._network_files=Mock();supervisor._firewall=Mock()
        supervisor._inspect=Mock(return_value={'ActiveState':'active'})
        supervisor._verify_unit=Mock(return_value={'unit':'same-original-run'})
        supervisor._command=Mock(return_value=NS(returncode=0,stdout=b'',stderr=b''))
        original_stat=Path.stat;original_fstat=os.fstat;original_text=Path.read_text
        def fake_stat(path,*args,**kwargs):
            row=original_stat(path,*args,**kwargs)
            if path==state:
                values=list(row);values[4]=lim.uid;return os.stat_result(values)
            return row
        lock_inode=lock.stat().st_ino
        def fake_fstat(fd):
            row=original_fstat(fd)
            if row.st_ino==lock_inode:
                values=list(row);values[4]=0;return os.stat_result(values)
            return row
        def read_text(path,*args,**kwargs):
            return boot if str(path)=='/proc/sys/kernel/random/boot_id'else original_text(path,*args,**kwargs)
        def snapshot(*args):
            with case.c.connect()as db:held=db.execute('SELECT * FROM held').fetchall()
            return dict(trades=R._logical_database(trades,os.getuid()),held=held)
        before=snapshot()
        with ExitStack()as stack:
            stack.enter_context(patch.object(N,'CONFIG',cfgpath))
            stack.enter_context(patch.object(N,'_read',side_effect=lambda p,*a,**k:Path(p).read_bytes()))
            stack.enter_context(patch.object(N,'_physical',side_effect=lambda p,**k:Path(p)))
            stack.enter_context(patch.object(N.NativeLimits,'validate'))
            stack.enter_context(patch.object(Path,'stat',fake_stat))
            stack.enter_context(patch.object(Path,'read_text',read_text))
            stack.enter_context(patch.object(os,'fstat',fake_fstat))
            stack.enter_context(patch.object(R,'configuration_policy',return_value=policy))
            for name in('_quiet','_retire_dead_definition','verify_restored_mounts','restore_firewall','_retry_reads','_gate_closed'):
                stack.enter_context(patch.object(R,name,return_value=None))
            stack.enter_context(patch.object(R,'state_snapshot',side_effect=snapshot))
            result=R.recover_same_run(supervisor,record)
        self.assertEqual(result,{'unit':'same-original-run'})
        supervisor._command.assert_called_once()
        self.assertEqual(snapshot(),before)
        self.assertEqual((control/'native_current_start_attempt.json').read_bytes(),original)
        with case.c.connect()as db:
            self.assertEqual(db.execute('SELECT run_id,status FROM runs').fetchall(),[(record['run_id'],'STARTING')])
        result_file=next((control/'native_boot_recovery').iterdir())/'RESULT.json'
        proof=json.loads(result_file.read_bytes())
        self.assertFalse(proof['new_entries_allowed']);self.assertEqual(proof['run_id'],record['run_id'])
        self.assertEqual(case.c.prepare(digest,now=NOW+timedelta(hours=2))['expires_at'],first['expires_at'])
        # The same binding's final entry guard still permits only reductions.
        from executor.freqtrade_bootstrap import EntryGuard
        at=NOW+timedelta(hours=2);pair=record['pairs'][0]
        gate=dict(package_sha256=digest,run_id=record['run_id'],observed_at=at.isoformat().replace('+00:00','Z'),
            valid_until=(at+timedelta(seconds=20)).isoformat().replace('+00:00','Z'),
            reconciliation='PASS',new_entries_allowed=True,equity='500',day_start_equity='500',peak_equity='500')
        gatepath=control/'entry_gate.json';gatepath.write_bytes(N._json(gate))
        guard=EntryGuard(record,gatepath,state)
        self.assertEqual(guard.allow(now=at),(False,'entry_control_closed'))
        exchange=object()
        order=NS(ft_trade_id=1,ft_pair=pair,ft_is_open=False,status='closed',filled=.01,ft_order_side='buy')
        trade=NS(id=1,pair=pair,strategy=record['strategy_class'],is_open=True,amount=.01,leverage=1,
            entry_side='buy',exit_side='sell',orders=[order])
        guard.context.set(dict(kind='EXIT',exchange=exchange,trade_id=1,pair=pair,trade=trade))
        self.assertEqual(guard.validate_order(dict(reduceOnly=True,initial_order=False,pair=pair,side='sell',
            amount=.01,rate=2000,leverage=1),now=at,exchange=exchange),(True,'REDUCING_ORDER'))


if __name__=='__main__':unittest.main()
