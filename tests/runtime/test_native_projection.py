import json
import hashlib
from pathlib import Path
import sqlite3
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_read_projection_v1 import Fixtures, NOW, DIGEST, encoded, Ed25519PrivateKey

@unittest.skipIf(Ed25519PrivateKey is None, 'cryptography unavailable')
class NativeProjection(Fixtures, unittest.TestCase):
    def setUp(self):
        self.setup_fixture(); self.add_package(); self.add_consumer()
        with sqlite3.connect(self.consumer) as c:
            c.execute("UPDATE runs SET status='RUNNING'")
        self.control=self.root/DIGEST/'control/entry_gate.json'
        self.control.parent.mkdir(parents=True)
        self.gate={'schema_version':1,'package_sha256':DIGEST,'run_id':'SYNTHETIC-run',
            'observed_at':'2026-10-23T11:59:55Z','valid_until':'2026-10-23T12:00:10Z',
            'reconciliation':'PASS','new_entries_allowed':True,'snapshot_sha256':'c'*64,
            'market_sha256':'d'*64,'private_key':'SYNTHETIC-SECRET-MUST-NOT-LEAK'}
        self.write()
    def tearDown(self): self.tmp.cleanup()
    def write(self): self.control.write_bytes(encoded(self.gate)); self.control.chmod(0o600)
    def read(self): return self.projection.snapshot(self.envelope())
    def test_running_native_no_intake_dryrun_is_observed_not_completed(self):
        r=self.read()
        self.assertEqual(r['simulation']['state'],'RUNNING_OBSERVED')
        self.assertEqual(r['reconcile']['state'],'PASS')
        self.assertEqual(r['reconcile']['scope'],'RUN_LOCAL_ACCOUNTING_NOT_LIVE_ACCOUNT')
        self.assertEqual(r['simulation']['source_at'],self.gate['observed_at'])
        self.assertFalse(r['simulation']['historical_dryrun_event_recorded'])
        self.assertNotIn('completed_rounds',r['simulation'])
        self.assertNotIn(b'SECRET-MUST-NOT-LEAK',encoded(r))
    def test_old_active_run_not_hidden_by_receipt_pagination(self):
        for i in range(40):self.add_package(f'{i+1:064x}')
        r=self.read()
        self.assertNotIn(DIGEST,{x['package_sha256'] for x in r['intake']['packages']})
        self.assertEqual(r['simulation']['prepared_runs'][0]['package_sha256'],DIGEST)
        self.assertEqual(r['simulation']['state'],'RUNNING_OBSERVED')
    def test_unreadable_second_active_run_never_claims_a_unique_runtime(self):
        other = 'b' * 64
        self.add_package(other)
        with sqlite3.connect(self.consumer) as db:
            template = json.loads(db.execute('SELECT record FROM runs WHERE digest=?', (DIGEST,)).fetchone()[0])
            template.update(package_sha256=other, run_id='second-run', mode='LIVE', extension='')
            db.execute('INSERT INTO runs VALUES(?,?,?,?,?)',
                       (other, 'second-run', 'RUNNING', self.gate['observed_at'], encoded(template)))
        limit = 50000
        # Both SQLite BLOB and TEXT occur in retained ledgers. The bound is in UTF-8 bytes.
        boundary = encoded(dict(template, extension='x' * (limit - len(encoded(template)))))
        wide = encoded(dict(template, extension='界' * 17000)).decode()
        for label, raw, expected in [('at_limit', boundary, 'AVAILABLE'),
                                     ('over_blob', boundary + b' ', 'UNKNOWN'),
                                     ('over_text', wide, 'UNKNOWN')]:
            with self.subTest(label=label), sqlite3.connect(self.consumer) as db:
                db.execute('UPDATE runs SET record=? WHERE digest=?', (raw, other))
                db.commit()
                response = self.read()
                self.assertEqual(response['simulation']['consumer_source'], expected)
                if expected == 'UNKNOWN':
                    self.assertEqual(response['simulation']['prepared_runs'], [])
                    self.assertEqual(response['reconcile']['state'], 'UNKNOWN')
        with sqlite3.connect(self.consumer) as db:
            db.execute("UPDATE runs SET status='STOPPED' WHERE digest=?", (other,))
        self.assertEqual(self.read()['simulation']['state'], 'RUNNING_OBSERVED')

    def test_active_page_limit_applies_after_authorized_receipt_scope(self):
        from executor.read_projection_v1 import MAX_ROWS
        with sqlite3.connect(self.consumer) as c:
            template = json.loads(c.execute('SELECT record FROM runs WHERE digest=?', (DIGEST,)).fetchone()[0])
            for index in range(MAX_ROWS):
                digest = f'{index:064x}'
                rid = f'run-{index}'
                self.add_package(digest)
                record = dict(template, package_sha256=digest, run_id=rid)
                c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',
                          (digest, rid, 'STARTING', self.gate['observed_at'], encoded(record)))
        prepared, _, state = self.projection._consumer({})
        self.assertEqual((state, prepared), ('UNKNOWN', []))
        with sqlite3.connect(self.db) as c:
            c.execute('UPDATE packages SET producer=? WHERE digest=?', ('other', '0'*64))
        prepared, _, state = self.projection._consumer({})
        self.assertEqual(state, 'AVAILABLE')
        self.assertEqual(len(prepared), MAX_ROWS)
        self.assertIn(DIGEST, {r['package_sha256'] for r in prepared})
        self.assertNotIn('0'*64, {r['package_sha256'] for r in prepared})
    def test_stale_pass_not_refreshed_by_collection(self):
        self.gate.update(observed_at='2026-10-23T11:58:00Z',valid_until='2026-10-23T11:58:15Z');self.write()
        r=self.read(); self.assertEqual(r['simulation']['state'],'STALE')
        self.assertEqual(r['simulation']['source_at'],'2026-10-23T11:58:00Z')
        self.assertEqual(r['reconcile']['state'],'STALE')
    def test_stale_confirmed_failure_stays_fault(self):
        self.gate.update(observed_at='2026-10-23T11:58:00Z',valid_until='2026-10-23T11:58:15Z',reconciliation='UNKNOWN_OR_FAILED',new_entries_allowed=False)
        self.write();r=self.read()
        self.assertEqual(r['simulation']['state'],'FAULT_RECORDED');self.assertFalse(r['simulation']['native_observations'][0]['fresh'])
    def test_closed_entry_risk_gate_does_not_claim_bot_dead(self):
        self.gate.update(new_entries_allowed=False,day_halt=True);self.write()
        r=self.read();self.assertEqual(r['simulation']['state'],'RUNNING_OBSERVED')
        self.assertFalse(r['simulation']['native_observations'][0]['new_entries_allowed'])
    def test_wrong_run_future_oversized_ttl_or_loose_mode_unknown(self):
        original=dict(self.gate)
        for changes in ({'run_id':'other'},{'observed_at':'2026-10-23T12:00:01Z'},
                        {'valid_until':'2026-10-24T12:00:00Z'},{'new_entries_allowed':1}):
            self.gate={**original,**changes};self.write()
            self.assertEqual(self.read()['simulation']['state'],'UNKNOWN')
    def test_missing_control_does_not_reveal_old_green_receipt(self):
        with sqlite3.connect(self.db) as c:
            c.execute('INSERT INTO events(receipt,status,at,evidence) VALUES(?,?,?,?)',('package-'+DIGEST,'DRYRUN','2026-10-23T11:59:00Z','historical'))
        self.control.unlink();r=self.read()
        self.assertTrue(r['simulation']['historical_dryrun_event_recorded'])
        self.assertEqual(r['simulation']['state'],'UNKNOWN');self.assertIsNone(r['simulation']['source_at'])
    def test_unverified_sql_remains_fault_even_when_optional_control_missing(self):
        with sqlite3.connect(self.consumer) as c:c.execute("UPDATE runs SET status='UNVERIFIED'")
        self.control.unlink();r=self.read();self.assertEqual(r['simulation']['state'],'FAULT_RECORDED')
        self.assertIsNone(r['simulation']['source_at'])
    def test_symlink_and_world_writable_control_unknown(self):
        self.control.chmod(0o666);self.assertEqual(self.read()['simulation']['state'],'UNKNOWN')
        self.control.unlink();other=self.root/'other.json';other.write_bytes(encoded(self.gate));self.control.symlink_to(other)
        self.assertEqual(self.read()['simulation']['state'],'UNKNOWN')
    def test_no_writes_to_original_sources(self):
        before={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.read();after={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before,after)
    def test_other_producer_never_visible(self):
        with sqlite3.connect(self.db) as c:c.execute("UPDATE packages SET producer='other'")
        r=self.read();self.assertEqual(r['simulation']['prepared_runs'],[]);self.assertEqual(r['simulation']['state'],'UNKNOWN')
    def test_stopped_run_not_current_running(self):
        with sqlite3.connect(self.consumer) as c:c.execute("UPDATE runs SET status='STOPPED'")
        r=self.read();self.assertEqual(r['simulation']['state'],'UNKNOWN')
        self.assertEqual(r['simulation']['native_observations'][0]['runtime_state'],'NOT_RUNNING')
    def test_revoked_package_not_hidden_by_previous_verified_runtime(self):
        with sqlite3.connect(self.db) as c:c.execute("UPDATE packages SET status='REJECTED'")
        r=self.read();self.assertEqual(r['simulation']['state'],'FAULT_RECORDED')
    def test_multiple_active_runs_are_not_a_green_single_bot(self):
        other='b'*64;self.add_package(other)
        with sqlite3.connect(self.consumer) as c:
            raw=json.loads(c.execute('SELECT record FROM runs').fetchone()[0])
            raw.update(package_sha256=other,run_id='second-run')
            c.execute('INSERT INTO runs VALUES(?,?,?,?,?)',(other,'second-run','RUNNING','2026-10-23T11:04:00Z',encoded(raw)))
        other_gate=self.root/other/'control/entry_gate.json';other_gate.parent.mkdir(parents=True)
        other_gate.write_bytes(encoded({**self.gate,'package_sha256':other,'run_id':'second-run'}));other_gate.chmod(0o600)
        self.assertEqual(self.read()['simulation']['state'],'FAULT_MULTIPLE_ACTIVE_RUNS')

@unittest.skipIf(Ed25519PrivateKey is None, 'cryptography unavailable')
class NativeRoundResults(Fixtures, unittest.TestCase):
    write = NativeProjection.write
    read = NativeProjection.read
    def setUp(self):
        NativeProjection.setUp(self)
        self.native = self.root / DIGEST / 'state/trades.dryrun.sqlite'
        self.native.parent.mkdir()
        with sqlite3.connect(self.native) as c:
            c.executescript('''CREATE TABLE trades(id INTEGER, strategy TEXT, pair TEXT,
                is_open INTEGER, is_short INTEGER, close_date TEXT);
                CREATE TABLE orders(ft_trade_id INTEGER, ft_pair TEXT, order_id TEXT,
                ft_order_side TEXT, filled REAL, status TEXT, ft_is_open INTEGER, order_date TEXT);''')
            c.execute('INSERT INTO trades VALUES(?,?,?,?,?,?)',
                (1, 'SYNTHETICDiagnosticStrategy', 'ETH/USDT:USDT', 1, 0, None))
            c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?)',
                (1, 'ETH/USDT:USDT', 'dry_run_SYNTHETIC_entry', 'buy', .008, 'closed', 0, '2026-10-23 11:40:00'))
        self.pin()
    def tearDown(self): self.tmp.cleanup()
    def pin(self):
        with sqlite3.connect(self.native) as c:
            c.row_factory=sqlite3.Row
            source={name:[dict(row) for row in c.execute('SELECT * FROM '+name)] for name in ('trades','orders')}
        raw=json.dumps(source,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
        self.gate['snapshot_sha256']=hashlib.sha256(raw).hexdigest();self.write()
    def close(self, amount=.008):
        with sqlite3.connect(self.native) as c:
            c.execute("UPDATE trades SET is_open=0,close_date='2026-10-23 11:42:00'")
            c.execute('INSERT INTO orders VALUES(?,?,?,?,?,?,?,?)',
                (1, 'ETH/USDT:USDT', 'dry_run_SYNTHETIC_exit', 'sell', amount, 'closed', 0, '2026-10-23 11:42:00'))
        self.pin()
    def events(self):return self.read()['simulation']['result_events']
    def test_filled_entry_is_not_a_completed_round(self):
        self.assertEqual(self.events(), [])
        self.assertEqual(self.read()['simulation']['result_sources'][0]['state'], 'OBSERVED')
    def test_balanced_closed_trade_has_complete_stable_identity(self):
        self.close();a=self.events();self.assertEqual(len(a),1)
        self.assertEqual(a[0]['result_type'],'ROUND_CLOSED');self.assertEqual(a[0]['reconcile'],'PASS')
        self.assertEqual(a[0]['entry_order_id'],'dry_run_SYNTHETIC_entry')
        self.assertEqual(a[0]['exit_order_id'],'dry_run_SYNTHETIC_exit')
        self.assertEqual(a[0]['closed_at'],'2026-10-23T11:42:00Z')
        self.gate['observed_at']='2026-10-23T11:59:56Z';self.write()
        self.assertEqual(self.events()[0]['event_id'],a[0]['event_id'])
        self.assertEqual(self.events()[0]['sequence'],1)
    def test_changed_sqlite_cannot_borrow_old_root_reconcile(self):
        self.close()
        with sqlite3.connect(self.native) as c:c.execute("UPDATE orders SET order_id='dry_run_ALTERED' WHERE ft_order_side='sell'")
        self.assertEqual(self.events(),[])
        self.assertEqual(self.read()['simulation']['result_sources'][0]['state'],'UNKNOWN')
    def test_unbalanced_close_unknown_not_result(self):
        self.close(.004);self.assertEqual(self.events(),[])
    def test_wrong_snapshot_hash_type_is_unknown_not_projection_failure(self):
        self.close()
        for bad in (1, True, None, [], {}):
            with self.subTest(snapshot_sha256=bad):
                self.gate['snapshot_sha256']=bad;self.write()
                result=self.read()
                self.assertEqual(result['simulation']['result_events'],[])
                self.assertEqual(result['simulation']['result_sources'][0]['state'],'UNKNOWN')
    def test_unresolved_order_unknown_not_result(self):
        self.close()
        with sqlite3.connect(self.native) as c:c.execute("UPDATE orders SET ft_is_open=1 WHERE ft_order_side='sell'")
        self.pin();self.assertEqual(self.events(),[])
    def test_fault_or_revoked_package_cannot_produce_result(self):
        self.close();self.gate['reconciliation']='UNKNOWN_OR_FAILED';self.write();self.assertEqual(self.events(),[])
        self.gate['reconciliation']='PASS';self.write()
        with sqlite3.connect(self.db) as c:c.execute("UPDATE packages SET status='REJECTED'")
        self.assertEqual(self.events(),[])
    def test_stale_historical_result_retains_original_time_current_stays_stale(self):
        self.close();self.gate.update(observed_at='2026-10-23T11:50:00Z',valid_until='2026-10-23T11:50:15Z');self.write()
        r=self.read();self.assertEqual(r['simulation']['state'],'STALE')
        self.assertEqual(r['simulation']['result_events'][0]['observed_at'],'2026-10-23T11:50:00Z')
    def test_future_close_wrong_strategy_and_symlink_rejected(self):
        self.close()
        with sqlite3.connect(self.native) as c:c.execute("UPDATE trades SET close_date='2026-10-23 12:00:20'")
        self.pin();self.assertEqual(self.events(),[])
        with sqlite3.connect(self.native) as c:c.execute("UPDATE trades SET close_date='2026-10-23 11:42:00',strategy='Other'")
        self.pin();self.assertEqual(self.events(),[])
        other=self.native.with_name('moved.sqlite');self.native.rename(other);self.native.symlink_to(other)
        self.assertEqual(self.events(),[])

    def terminal(self):
        with sqlite3.connect(self.consumer) as c:c.execute("UPDATE runs SET status='STOPPED'")
        self.gate.update(new_entries_allowed=False, observed_at='2026-10-23T11:50:00Z',
                         valid_until='2026-10-23T11:50:00Z')
        self.write()

    def test_terminal_zero_ttl_retains_feedback_not_runtime_permission(self):
        self.close(); original=self.events()[0]; self.terminal()
        before={str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        result=self.read(); event=result['simulation']['result_events'][0]
        self.assertEqual(event['event_id'],original['event_id'])
        self.assertEqual(event['observed_at'],'2026-10-23T11:50:00Z')
        observation=result['simulation']['native_observations'][0]
        self.assertFalse(observation['fresh']); self.assertFalse(observation['new_entries_allowed'])
        self.assertEqual(observation['runtime_state'],'NOT_RUNNING')
        self.assertEqual(result['simulation']['state'],'UNKNOWN')
        self.assertEqual(result['reconcile']['state'],'UNKNOWN')
        self.assertEqual(before,{str(p):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})

    def test_zero_ttl_is_not_accepted_for_active_or_unverified_run(self):
        self.close();self.terminal()
        for state in ('RUNNING','STARTING','UNVERIFIED'):
            with self.subTest(state=state):
                with sqlite3.connect(self.consumer) as c:c.execute('UPDATE runs SET status=?',(state,))
                self.assertEqual(self.events(),[])

    def test_terminal_zero_ttl_requires_closed_permission_and_pass(self):
        self.close();self.terminal();original=dict(self.gate)
        for changes in ({'new_entries_allowed':True},{'reconciliation':'UNKNOWN_OR_FAILED'},
                        {'observed_at':'2026-10-23T12:00:01Z','valid_until':'2026-10-23T12:00:01Z'},
                        {'valid_until':'2026-10-23T11:49:59Z'}):
            with self.subTest(changes=changes):
                self.gate={**original,**changes};self.write();self.assertEqual(self.events(),[])

    def test_terminal_zero_ttl_rechecks_exact_native_snapshot(self):
        self.close();self.terminal()
        with sqlite3.connect(self.native) as c:c.execute("UPDATE orders SET order_id='dry_run_CHANGED' WHERE ft_order_side='sell'")
        self.assertEqual(self.events(),[])
        self.assertEqual(self.read()['simulation']['result_sources'][0]['state'],'UNKNOWN')

    def test_terminal_zero_ttl_cannot_hide_open_position(self):
        self.close()
        with sqlite3.connect(self.native) as c:c.execute("INSERT INTO trades VALUES(2,'SYNTHETICDiagnosticStrategy','ETH/USDT:USDT',1,0,NULL)")
        self.pin();self.terminal();self.assertEqual(self.events(),[])
        self.assertEqual(self.read()['simulation']['result_sources'][0]['state'],'UNKNOWN')

    def test_terminal_zero_ttl_does_not_override_revocation(self):
        self.close();self.terminal()
        with sqlite3.connect(self.db) as c:c.execute("UPDATE packages SET status='REJECTED'")
        self.assertEqual(self.events(),[])
        self.assertEqual(self.read()['simulation']['native_observations'][0]['runtime_state'],'FAULT_RECORDED')

if __name__=='__main__':unittest.main()
