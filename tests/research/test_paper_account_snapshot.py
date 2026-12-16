"""Temporary SQLite + explicit fake profit callbacks; NOT native SDK evidence."""
from pathlib import Path
from types import SimpleNamespace
import json,sqlite3,sys,tempfile,unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from qf.research import paper_account_snapshot as M
from producer.paper_forward_comparison import ARMS, compare

AT="2026-11-12T00:15:00+00:00"
END="2026-11-12T01:15:00+00:00"
PAIR="ETH/USDT:USDT"


class AccountSnapshot(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup);self.root=Path(tmp.name).resolve()
        self.accounts={};self.paths=[]
        for i,name in enumerate(ARMS):
            path=self.root/f"arm{i}.sqlite";self.paths.append(path)
            with sqlite3.connect(path)as db:
                db.execute("PRAGMA journal_mode=WAL")
                db.execute("CREATE TABLE trades(id INTEGER PRIMARY KEY,pair TEXT,is_open INTEGER,open_date TEXT,close_date TEXT,close_profit_abs REAL,realized_profit REAL,fee_open REAL,fee_close REAL,fee_open_cost REAL,fee_close_cost REAL,funding_fees REAL)")
                db.execute("INSERT INTO trades VALUES(1,?,0,'2026-10-01 00:00:00','2026-10-01 01:00:00',20,0,.001,.001,1,1,0)",(PAIR,))
                db.execute("INSERT INTO trades VALUES(2,?,1,'2026-11-12 00:00:00',NULL,NULL,5,.001,.001,1,NULL,0)",(PAIR,))
            self.accounts[name]=dict(db_path=path,initial_wallet=653,source_ref=f"TEST_NATIVE/{name}",
                fee_source_ref="TEST_COMMISSION_AND_NATIVE_FEES",funding_source_ref="TEST_CURRENT_NATIVE_FUNDING")
        self.args=dict(prices={PAIR:100.},price_at=AT,as_of=AT,price_source_ref="TEST_COMMON_1M_PRICES",
            profit_for=lambda row,rate:SimpleNamespace(profit_abs=rate-100+7,total_profit=rate-100+7+row["realized_profit"]))

    def capture(self,**kw):return M.capture(self.accounts,**dict(self.args,**kw))
    def change(self,sql,args=()):
        with sqlite3.connect(self.paths[0])as db:db.execute(sql,args)

    def test_all_history_closed_and_native_open_partial_total_match_A_protocol_once(self):
        start=self.capture();first=start["arms"][ARMS[0]]
        self.assertEqual(first["closed_profit_abs"],20.)
        self.assertEqual(first["open_positions"][0]["native_total_profit_abs"],12.)
        self.assertEqual(first["open_positions"][0]["native_realized_profit_abs"],5.)
        self.assertEqual(first["open_positions"][0]["native_fee_close_cost"],"UNKNOWN")
        self.assertTrue(first["cost_source"]["complete"])
        end=self.capture(prices={PAIR:103.},price_at=END,as_of=END)
        result=compare(start,end)
        self.assertEqual(result["status"],"KNOWN")
        self.assertEqual(result["arms"][ARMS[0]]["start"]["net_equity"],685.)
        self.assertAlmostEqual(result["arms"][ARMS[0]]["relative_return"],3/685)
        self.assertEqual(result["relative_return_difference"],0.)

    def test_real_sqlite_readonly_transaction_and_connection_are_closed(self):
        original=sqlite3.connect;seen=[]
        def connect(*args,**kw):
            db=original(*args,**kw);seen.append((db,args,kw));return db
        def profit(row,rate):
            db=seen[-1][0];self.assertTrue(db.in_transaction)
            self.assertEqual(db.execute("PRAGMA query_only").fetchone()[0],1)
            with self.assertRaises(sqlite3.OperationalError):db.execute("UPDATE trades SET funding_fees=999")
            return SimpleNamespace(total_profit=12,profit_abs=7)
        with patch.object(M.sqlite3,'connect',side_effect=connect):result=self.capture(profit_for=profit)
        self.assertEqual(len(seen),2);self.assertTrue(all(x[2]['uri']for x in seen))
        self.assertTrue(all(x[1][0].endswith('?mode=ro')for x in seen))
        for db,_,_ in seen:
            with self.assertRaises(sqlite3.ProgrammingError):db.execute('SELECT 1')
        self.assertTrue(result['arms'][ARMS[0]]['cost_source']['complete'])

    def test_read_transaction_cannot_see_later_rows_or_funding_and_start_never_backfilled(self):
        fired=[]
        def profit(row,rate):
            if not fired:
                fired.append(True)
                self.change('UPDATE trades SET funding_fees=9 WHERE id=2')
                self.change("INSERT INTO trades VALUES(3,?,0,'2026-11-12 00:01:00','2026-11-12 00:02:00',50,0,.001,.001,1,1,0)",(PAIR,))
            return SimpleNamespace(total_profit=12+row['funding_fees'],profit_abs=7+row['funding_fees'])
        first=self.capture(profit_for=profit);prior=json.dumps(first,sort_keys=True)
        one=first['arms'][ARMS[0]];self.assertEqual(one['closed_profit_abs'],20)
        self.assertEqual(one['open_positions'][0]['native_funding_fees'],0)
        later=self.capture(as_of=END,price_at=END,profit_for=profit)['arms'][ARMS[0]]
        self.assertEqual(later['closed_profit_abs'],70)
        self.assertEqual(later['open_positions'][0]['native_funding_fees'],9)
        self.assertEqual(json.dumps(first,sort_keys=True),prior)

    def test_missing_native_fees_funding_or_closed_profit_are_unknown_not_zero(self):
        for column,trade in (('fee_open',1),('fee_close',2),('fee_open_cost',2),
                ('fee_close_cost',1),('funding_fees',1),('funding_fees',2),('close_profit_abs',1)):
            with self.subTest(column=column,trade=trade):
                with sqlite3.connect(self.paths[0])as db:
                    before=db.execute('SELECT '+column+' FROM trades WHERE id=?',(trade,)).fetchone()[0]
                self.change('UPDATE trades SET '+column+'=NULL WHERE id=?',(trade,))
                arm=self.capture()['arms'][ARMS[0]]
                self.assertFalse(arm['cost_source']['complete']);self.assertEqual(arm['closed_profit_abs'],'UNKNOWN')
                self.assertEqual(self.capture()['arms'][ARMS[1]]['closed_profit_abs'],20)
                self.change('UPDATE trades SET '+column+'=? WHERE id=?',(before,trade))

    def test_zero_empty_aggregate_is_known_but_missing_source_is_not(self):
        self.change('DELETE FROM trades');arm=self.capture()['arms'][ARMS[0]]
        self.assertEqual((arm['closed_profit_abs'],arm['open_positions']),(0,[]))
        self.assertTrue(arm['cost_source']['complete'])
        self.accounts[ARMS[0]]['funding_source_ref']='UNKNOWN'
        self.assertFalse(self.capture()['arms'][ARMS[0]]['cost_source']['complete'])

    def test_callback_or_mark_failure_is_unknown_and_error_text_is_not_copied(self):
        def bad(row,rate):raise RuntimeError('DO_NOT_COPY_PRIVATE_CALLBACK_TEXT')
        result=self.capture(profit_for=bad)
        self.assertNotIn('DO_NOT_COPY_PRIVATE_CALLBACK_TEXT',json.dumps(result))
        self.assertFalse(result['arms'][ARMS[0]]['cost_source']['complete'])
        for price in ({},{PAIR:float('nan')},{PAIR:0}):
            self.assertFalse(self.capture(prices=price)['arms'][ARMS[0]]['cost_source']['complete'])

    def test_missing_database_or_symlink_is_not_created_or_followed(self):
        missing=self.root/'missing.sqlite';self.accounts[ARMS[0]]['db_path']=missing
        self.assertFalse(self.capture()['arms'][ARMS[0]]['cost_source']['complete']);self.assertFalse(missing.exists())
        link=self.root/'link.sqlite';link.symlink_to(self.paths[0]);self.accounts[ARMS[0]]['db_path']=link
        self.assertFalse(self.capture()['arms'][ARMS[0]]['cost_source']['complete'])

    def test_later_database_cannot_be_labelled_an_old_boundary(self):
        self.change("UPDATE trades SET close_date='2026-11-12 02:00:00' WHERE id=1")
        self.assertFalse(self.capture()['arms'][ARMS[0]]['cost_source']['complete'])
        self.assertEqual(self.capture()['arms'][ARMS[0]]['closed_profit_abs'],'UNKNOWN')

    def test_finite_native_cost_signs_are_preserved_without_fee_policy(self):
        self.change('UPDATE trades SET funding_fees=-2,fee_open_cost=-.1 WHERE id=2')
        arm=self.capture()['arms'][ARMS[0]];position=arm['open_positions'][0]
        self.assertTrue(arm['cost_source']['complete'])
        self.assertEqual((position['native_funding_fees'],position['native_fee_open_cost']),(-2,-.1))


if __name__=='__main__':unittest.main()
