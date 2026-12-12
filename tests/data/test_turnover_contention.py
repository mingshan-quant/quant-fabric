"""Real SQLite busy/priority tests, synthetic keys only; no Root or services."""
import sqlite3
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parent)]
import test_r41_capacity as F
from producer.contract_v1 import ContractError
from executor import rejected_retention_v1 as R


class Contention(unittest.TestCase):
    setUp=F.Capacity.setUp
    tearDown=F.Capacity.tearDown
    configure=F.Capacity.configure
    fill=F.Capacity.fill
    make=F.Capacity.make
    rows=F.Capacity.rows

    def observer_can_write(self):
        with sqlite3.connect(self.consumer.db,timeout=.25,isolation_level=None)as c:
            c.execute('BEGIN IMMEDIATE');c.rollback()

    def test_free_slot_has_no_consumer_lock_even_when_consumer_busy(self):
        self.configure()
        with sqlite3.connect(self.consumer.db,timeout=0,isolation_level=None)as observer:
            observer.execute('BEGIN IMMEDIATE')
            with patch.object(R,'turnover_consumer_lock',side_effect=AssertionError('unneeded lock')):
                self.assertEqual(self.store.package(self.make('free-slot'))['status'],'VERIFIED')
            observer.rollback()

    def test_free_slot_intake_busy_backpressures_without_blocking_025_observer(self):
        self.configure();before=self.rows()
        with sqlite3.connect(self.store.db,timeout=0,isolation_level=None)as writer:
            writer.execute('BEGIN IMMEDIATE')
            with patch.object(R,'turnover_consumer_lock',side_effect=AssertionError('unneeded lock')):
                with self.assertRaisesRegex(ContractError,'intake_admission_busy_retry'):
                    self.store.package(self.make('intake-busy'))
            self.observer_can_write()  # competing intake remains held here
            writer.rollback()
        self.assertEqual(self.rows(),before)

    def test_second_lock_busy_releases_consumer_without_waiting_for_intake(self):
        self.configure();self.fill();before=self.rows();blockers=[]
        receive=self.store._receive_package
        def busy(*args,**kw):
            if kw.get('turnover')is not None:
                self.assertIs(kw['nonblocking'],True)
                connection=sqlite3.connect(self.store.db,timeout=0,isolation_level=None)
                connection.execute('BEGIN IMMEDIATE');blockers.append(connection)
            return receive(*args,**kw)
        try:
            with patch.object(self.store,'_receive_package',busy):
                with self.assertRaisesRegex(ContractError,'intake_turnover_busy_retry'):
                    self.store.package(self.make('second-lock-busy'))
            self.assertEqual(len(blockers),1)
            self.observer_can_write()  # second lock still held, consumer released
            self.assertEqual(self.rows(),before)
        finally:
            for connection in blockers:connection.rollback();connection.close()

    def test_existing_background_consumer_writer_wins_and_no_retirement(self):
        self.configure();self.fill();before=self.rows()
        with sqlite3.connect(self.consumer.db,timeout=0,isolation_level=None)as observer:
            observer.execute('BEGIN IMMEDIATE')
            with self.assertRaisesRegex(ContractError,'retention_consumer_busy_retry'):
                self.store.package(self.make('observer-priority'))
            observer.rollback()
        self.assertEqual(self.rows(),before)

    def test_commit_busy_rolls_back_ledger_and_releases_consumer_after_recovery_copy(self):
        self.configure();self.fill();before=self.rows();readers=[]
        receive=self.store._receive_package
        def busy_commit(*args,**kw):
            if kw.get('turnover')is not None:
                reader=sqlite3.connect(self.store.db,timeout=0,isolation_level=None)
                reader.execute('BEGIN')
                reader.execute('SELECT digest FROM packages LIMIT 1').fetchone()
                readers.append(reader)
            return receive(*args,**kw)
        try:
            with patch.object(self.store,'_receive_package',busy_commit):
                with self.assertRaisesRegex(ContractError,'intake_turnover_busy_retry'):
                    self.store.package(self.make('commit-busy'))
            self.observer_can_write()
            self.assertEqual(self.rows(),before)
            recovery=self.store.directory/R.RECOVERY_DIR/(self.digest+'.zip')
            self.assertEqual(recovery.read_bytes(),self.raw)
        finally:
            for reader in readers:reader.rollback();reader.close()
        self.assertEqual(self.store.package(self.make('commit-retry'))['status'],'VERIFIED')

    def test_duplicate_still_precedes_both_capacity_and_consumer_locks(self):
        self.configure();self.fill();before=self.rows()
        with sqlite3.connect(self.consumer.db,timeout=0,isolation_level=None)as observer, \
             sqlite3.connect(self.store.db,timeout=0,isolation_level=None)as writer:
            observer.execute('BEGIN IMMEDIATE');writer.execute('BEGIN IMMEDIATE')
            reply=self.store.package(self.raw)
            self.assertTrue(reply['duplicate']);self.assertEqual(reply['receipt_id'],'package-'+self.digest)
            writer.rollback();observer.rollback()
        self.assertEqual(self.rows(),before)

    def test_real_lock_order_closes_probe_before_consumer_then_nonblocking_intake(self):
        self.configure();self.fill();connect=sqlite3.connect;trace=[];timeouts=[]
        def observed(database,*args,**kw):
            connection=connect(database,*args,**kw)
            db_name=str(database).split('?',1)[0]
            name='consumer'if db_name in (str(self.consumer.db),self.consumer.db.as_uri())else'intake'
            timeouts.append((name,kw.get('timeout')))
            def statement(sql):
                clean=' '.join(sql.upper().split())
                if clean in ('BEGIN IMMEDIATE','COMMIT','ROLLBACK'):trace.append((name,clean))
            connection.set_trace_callback(statement);return connection
        with patch.object(sqlite3,'connect',observed):
            self.assertEqual(self.store.package(self.make('lock-order'))['status'],'VERIFIED')
        self.assertEqual(trace,[('intake','BEGIN IMMEDIATE'),('intake','ROLLBACK'),
            ('consumer','BEGIN IMMEDIATE'),('intake','BEGIN IMMEDIATE'),
            ('intake','COMMIT'),('consumer','ROLLBACK')])
        self.assertIn(('consumer',0),timeouts)

    def test_bad_payload_is_rejected_before_retirement_without_consumer_lock(self):
        self.configure();self.fill();before=self.rows()
        with patch('executor.intake_v1.validate_contents',side_effect=ContractError('fixture_invalid')), \
             patch.object(R,'turnover_consumer_lock',side_effect=AssertionError('invalid retirement')):
            with self.assertRaisesRegex(ContractError,'fixture_invalid'):
                self.store.package(self.make('invalid'))
        self.assertEqual(self.rows(),before)

    def test_unrelated_sqlite_error_is_not_misclassified_as_busy(self):
        self.configure();exc=sqlite3.OperationalError('fixture corrupt');exc.sqlite_errorcode=sqlite3.SQLITE_CORRUPT
        with patch.object(self.store,'_receive_transaction',side_effect=exc):
            with self.assertRaises(sqlite3.OperationalError):self.store.package(self.make('corrupt'))


try:
    from fastapi import FastAPI
    from executor.api_v1 import router
    from test_research_api_v1 import request
    import asyncio
except ImportError:FastAPI=None


@unittest.skipIf(FastAPI is None,'existing FastAPI unavailable locally; HTTP remains CI gate')
class BusyHTTP(unittest.TestCase):
    setUp=F.Capacity.setUp
    tearDown=F.Capacity.tearDown
    make=F.Capacity.make

    def test_busy_is_transient_503_but_invalid_stays_422(self):
        app=FastAPI();app.include_router(router(self.store))
        headers=[]
        async def observed(scope,receive,send):
            async def capture(message):
                if message['type']=='http.response.start':headers.extend(message.get('headers',[]))
                await send(message)
            await app(scope,receive,capture)
        for code in ('intake_admission_busy_retry','intake_turnover_busy_retry','retention_consumer_busy_retry'):
            headers.clear()
            with patch.object(self.store,'package',side_effect=ContractError(code)):
                status,doc=asyncio.run(request(observed,'/api/research/package',b'fixture',content_type='application/zip'))
                self.assertEqual(status,503);self.assertEqual(doc['detail'],code)
                self.assertIn((b'retry-after',b'5'),headers)
        headers.clear()
        with patch.object(self.store,'package',side_effect=ContractError('fixture_invalid')):
            self.assertEqual(asyncio.run(request(observed,'/api/research/package',b'fixture',content_type='application/zip'))[0],422)
            self.assertNotIn((b'retry-after',b'5'),headers)


if __name__=='__main__':unittest.main(verbosity=2)
