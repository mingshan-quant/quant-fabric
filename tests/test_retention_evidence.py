"""Metrics stay numeric and signed original bytes stay authoritative."""
import copy
import io
import json
from pathlib import Path
import unittest
import zipfile
from unittest.mock import patch
from test_superseded_retention import Superseded
from executor import rejected_retention_v1 as R
from producer.contract_v1 import ContractError,canonical,identity_hash,sha256,sign,strict_json
from executor.intake_v1 import unpack

class EvidenceParser(unittest.TestCase):
    def test_actual_original_evidence_bytes_metrics_and_exact_two_key_difference(self):
        root=Path(__file__).resolve().parent/'fixtures'/'retention_evidence'
        old=(root/'evidence-old.json').read_bytes();new=(root/'evidence-new.json').read_bytes()
        self.assertEqual((len(old),sha256(old)),(1231,'8d550923e998e4a46749cdeb2e63738e568f0a4d2b1e7cb7499a07b9b59b3b24'))
        self.assertEqual((len(new),sha256(new)),(1077,'8c859b6b934761df70e26616d0d0f5fb7a37ffe173a5b80a846ec1d00c46f3b5'))
        for raw in (old,new):
            with self.assertRaisesRegex(ContractError,'float_or_constant'):strict_json(raw)
        oe,ne=R._evidence_data(old),R._evidence_data(new)
        self.assertEqual(set(oe),set(ne));self.assertEqual({k for k in oe if oe[k]!=ne[k]},{'data_sha256','funding_basis'})
        self.assertIs(type(oe['profit']),float);self.assertEqual(oe['profit'],-75.258)
        self.assertEqual(oe['max_drawdown'],86.571);self.assertEqual(ne['double_cost']['profit'],-97.6)
        self.assertEqual((root/'evidence-old.json').read_bytes(),old)
        self.assertEqual((root/'evidence-new.json').read_bytes(),new)
    def test_old_signature_parser_fails_valid_metric_new_parser_preserves_numbers(self):
        raw=b'{"profit":-0.031772,"max_drawdown":0.00125,"walk_forward":[{"pvalue":0.049}]}';before=bytes(raw)
        with self.assertRaisesRegex(ContractError,'float_or_constant'):strict_json(raw)
        v=R._evidence_data(raw)
        self.assertIs(type(v['profit']),float);self.assertEqual(v['profit'],-0.031772)
        self.assertEqual(v['walk_forward'][0]['pvalue'],0.049);self.assertEqual(raw,before)
    def test_duplicate_root_and_nested_refused(self):
        for raw in (b'{"profit":1,"profit":2}',b'{"walk_forward":[{"p":1,"p":2}]}'):
            with self.subTest(raw=raw),self.assertRaisesRegex(ContractError,'duplicate_data_key'):R._evidence_data(raw)
    def test_nonfinite_and_overflow_refused(self):
        for number in (b'NaN',b'Infinity',b'-Infinity',b'1e999',b'-1e999'):
            with self.subTest(number=number),self.assertRaisesRegex(ContractError,'nonfinite_data_number'):
                R._evidence_data(b'{"profit":'+number+b'}')
    def test_bad_utf8_surrogate_noncharacter_in_keys_values_and_arrays_refused(self):
        for raw in (b'{"x":"\xff"}',b'{"x":"\\ud800"}',b'{"\\udfff":1}',
                    b'{"x":["\\ufdd0"]}',b'{"x":{"k":"\\ufffe"}}'):
            with self.subTest(raw=raw),self.assertRaises(ContractError):R._evidence_data(raw)
    def test_valid_unicode_and_numeric_metrics_are_not_manifest_subset(self):
        raw=json.dumps({'指标':'研究','profit':-0.125,'trade_count':90,'walk_forward':[None,True,0.01]},ensure_ascii=False).encode()
        v=R._evidence_data(raw);self.assertEqual(v['指标'],'研究');self.assertIs(type(v['profit']),float)
        with self.assertRaises(ContractError):strict_json(raw)

class FloatPair(Superseded):
    def make(self,latest,changes=None):
        raw=super().make(latest)
        m,f=unpack(raw);e=json.loads(f['evidence.json'])
        # Actual contract fields, explicitly synthetic numbers. The separate
        # original fixture above is never resigned as a production artifact.
        e.update(profit=-0.031772,max_drawdown=0.00125,
                 walk_forward=[{'fold':1,'profit':-0.005,'pvalue':0.049}],
                 double_cost={'profit':-0.06})
        f['evidence.json']=json.dumps(e,ensure_ascii=False,separators=(',',':')).encode()
        if changes:f.update(changes)
        m['files']={n:{'bytes':len(v),'sha256':sha256(v)} for n,v in f.items()};m=sign(m,self.key)
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
            for n,v in f.items():z.writestr(n,v)
            z.writestr('manifest.json',canonical(m))
        return out.getvalue()
    def test_real_signed_float_pair_preserves_receipt_source_bytes_and_two_keys(self):
        old_bytes=bytes(self.old);before=self.rows();v=self.retire();after=self.rows()
        self.assertEqual(Path(v['recovery_path']).read_bytes(),old_bytes)
        self.assertEqual(before[1],after[1]);self.assertEqual(v['relation']['changed_evidence_fields'],['data_sha256','funding_basis'])
        self.assertEqual(len(after[2]),1);self.assertEqual(self.store.package(self.old)['receipt_id'],'package-'+self.od)
        self.assertEqual(self.store.package(self.old)['status'],'VERIFIED')
    def test_third_metric_change_refused_even_with_resigned_fixture(self):
        _,f=unpack(self.new);e=json.loads(f['evidence.json']);e['profit']=-0.99
        raw=self.make(True,{'evidence.json':json.dumps(e).encode()});m,_=unpack(raw);nd=identity_hash(m);self.store.package(raw)
        self.pins[self.od].update(replacement=nd,new_archive_sha256=sha256(raw));before=self.rows()
        with self.assertRaisesRegex(ContractError,'evidence_delta'):self.retire()
        self.assertEqual(self.rows(),before)
    def test_archive_tamper_refused_before_semantic_compare(self):
        with self.store.connect() as c:c.execute('UPDATE packages SET archive=? WHERE digest=?',(self.old+b'changed',self.od))
        before=self.rows()
        with self.assertRaisesRegex(ContractError,'original_hash_or_state'):self.retire()
        self.assertEqual(self.rows(),before)
    def test_inner_evidence_tamper_refused_even_when_outer_archive_pin_matches(self):
        m,f=unpack(self.old);f['evidence.json']=f['evidence.json'].replace(b'-0.031772',b'-0.031773')
        out=io.BytesIO()
        with zipfile.ZipFile(out,'w') as z:
            for n,v in f.items():z.writestr(n,v)
            z.writestr('manifest.json',canonical(m))
        raw=out.getvalue();self.pins[self.od]['old_archive_sha256']=sha256(raw)
        with self.store.connect() as c:c.execute('UPDATE packages SET archive=? WHERE digest=?',(raw,self.od))
        before=self.rows()
        with self.assertRaisesRegex(ContractError,'file_bytes_or_hash'):self.retire()
        self.assertEqual(self.rows(),before)

def load_tests(loader,tests,pattern):
    suite=loader.loadTestsFromTestCase(EvidenceParser)
    for name in ('test_real_signed_float_pair_preserves_receipt_source_bytes_and_two_keys',
                 'test_third_metric_change_refused_even_with_resigned_fixture',
                 'test_archive_tamper_refused_before_semantic_compare',
                 'test_inner_evidence_tamper_refused_even_when_outer_archive_pin_matches'):
        suite.addTest(FloatPair(name))
    return suite
