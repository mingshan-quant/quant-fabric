"""Offline encoding/measurement comparisons; original exporter stays unchanged."""
from contextlib import closing
import importlib.util,json,math,os,random,sqlite3,struct,tempfile,unittest
from pathlib import Path
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
def load(name,path):
    sp=importlib.util.spec_from_file_location(name,path);v=importlib.util.module_from_spec(sp);sp.loader.exec_module(v);return v
t=load('original_codec_r5_tests',HERE.parent.parent/'r44-hermes-stream-recovery-candidate/typed_stream.py')
f=load('bounded_fast_r5_tests',HERE/'fast_codec.py')
m=load('fast_measure_r5_tests',HERE/'measured_envelope_fast.py');m.FAST_LENGTH_CLASS=f.FastLength

class Encoding(unittest.TestCase):
    def setUp(self):self.fast=f.FastLength(t)
    def test_scalar_types_match_original(self):
        values=[None,0,-1,2**63-1,-2**63,0.0,-0.0,1.25,float('inf'),float('-inf'),float('nan'),
                b'',b'\x00\xff"\\', '', 'ascii', '\x00\b\t\n\r\x1f\x7f', '中文😀e\u0301',
                'a'*16383+'😀'+'b'*16385]
        for value in values:
            with self.subTest(kind=type(value).__name__):
                self.assertEqual(self.fast.scalar_length(value),len(t.canonical(t.scalar(value))))
                self.assertEqual(self.fast.scalar_length(value),t.scalar_length(value))
    def test_schema_key_and_rows_match_original_bytes(self):
        columns=['quote"','汉字','control\n']
        rows=[(1,b'\0\xff','hello'),(None,-0.0,'😀'),(1,b'\0\xff','hello')]
        fixed=self.fast.columns_fixed_bytes(columns)
        for row in rows:self.assertEqual(self.fast.row_length(fixed,row),len(b''.join(t.row_chunks(columns,row))))
        self.assertEqual(sum(self.fast.row_length(fixed,row) for row in rows),
                         sum(len(b''.join(t.row_chunks(columns,row))) for row in rows))
    def test_unicode_edges_and_surrogates(self):
        chars=['\x00','\x1f','\x7f','\u0080','\ud7ff','\ue000','\uffff','\U00010000','\U0010ffff']
        for value in chars:self.assertEqual(self.fast.string_length(value),t.string_length(value))
        for value in ['\ud800','\udfff','a'*16383+'\ud800','\ud800\udc00']:
            with self.assertRaisesRegex(ValueError,'UNICODE'):self.fast.scalar_length(value)
            with self.assertRaisesRegex(ValueError,'UNICODE'):t.scalar(value)
    def test_random_small_rows(self):
        r=random.Random(20261027);alphabet=['a','"','\\','\x00','\n','中','😀','\u007f','\u2028']
        columns=['x','y','z'];fixed=self.fast.columns_fixed_bytes(columns)
        for _ in range(200):
            row=(r.randrange(-2**63,2**63),bytes(r.randrange(256)for _ in range(r.randrange(32))),
                 ''.join(r.choice(alphabet)for _ in range(r.randrange(256))))
            self.assertEqual(self.fast.row_length(fixed,row),len(b''.join(t.row_chunks(columns,row))))
    def test_piece_bound_and_early_encoded_rejection(self):
        seen=[];original=t.canonical
        class Codec:
            scalar=staticmethod(t.scalar)
            @staticmethod
            def canonical(value):
                if type(value)is str:seen.append(len(value))
                result=original(value)
                if type(value)is str:self.assertLessEqual(len(result),f.MAX_JSON_PIECE)
                return result
        fast=f.FastLength(Codec)
        with self.assertRaisesRegex(ValueError,'ENCODED_ROW'):fast.scalar_length('\x01'*(f.MAX_ROW-1024))
        self.assertTrue(seen);self.assertLessEqual(max(seen),16384)
        for value in [True,bytearray(b'x'),['x']]:
            with self.assertRaises(ValueError):fast.scalar_length(value)
    def test_integrated_measurement_matches_original_and_duplicates(self):
        with tempfile.TemporaryDirectory(prefix='r5-fixture-',dir=HERE) as temp:
            path=Path(temp)/'small.db'
            with closing(sqlite3.connect(path)) as c:
                c.execute('CREATE TABLE t(k, x, z)')
                rows=[(1,b'\x00\xff','text😀'),(1,b'\x00\xff','text😀'),(None,3.25,'\x00')]
                c.executemany('INSERT INTO t VALUES (?,?,?)',rows);c.commit();c.execute('PRAGMA query_only=ON')
                original=load('old_measure_for_comparison',HERE.parent/'typed-r4-candidate/measured_envelope.py')
                with patch.object(m,'PRIVATE_INPUTS',(path,path,path)),patch.object(original,'PRIVATE_INPUTS',(path,path,path)):
                    a=original.measure_connection(c,t,0,30);b=m.measure_connection(c,t,0,30)
                self.assertEqual(a,b);self.assertEqual(b['tables']['t']['rows'],3)
    def test_sql_limit_precedes_large_row_fetch(self):
        with tempfile.TemporaryDirectory(prefix='r5-limit-',dir=HERE) as temp:
            path=Path(temp)/'small.db'
            with closing(sqlite3.connect(path)) as c:
                c.execute('CREATE TABLE t(x BLOB)');c.execute('INSERT INTO t VALUES (?)',(b'x'*1024,));c.commit()
                c.execute('PRAGMA query_only=ON')
                with patch.object(m,'PRIVATE_INPUTS',(path,path,path)),patch.object(m,'MAX_ROW',128):
                    with self.assertRaises(sqlite3.DataError):m.measure_connection(c,t,0,30)

if __name__=='__main__':unittest.main(verbosity=2)
