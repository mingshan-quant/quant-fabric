"""Real in-memory ASGI; existing dependencies only, no listener or Worker token."""
import asyncio
import os
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_r41_capacity as fixture
from test_research_api_v1 import request
from producer.contract_v1 import canonical

try:
    from fastapi import FastAPI
    from executor.api_v1 import router
except ImportError:
    FastAPI=None
if FastAPI is None and os.environ.get('QF_REQUIRE_ASGI') == '1':
    raise RuntimeError('required real ASGI runtime unavailable')


@unittest.skipIf(FastAPI is None,'existing FastAPI missing; HTTP UNVERIFIED locally')
class ResultHTTP(unittest.TestCase):
    make=fixture.Capacity.make
    result=fixture.Capacity.result
    tearDown=fixture.Capacity.tearDown

    def setUp(self):
        fixture.Capacity.setUp(self)
        self.app=FastAPI();self.app.include_router(router(self.store))

    def call(self,raw,**kw):
        return asyncio.run(request(self.app,'/api/research/result',raw,
                                  content_type=kw.pop('content_type','application/json'),**kw))

    def test_signed_result_and_exact_replay_have_one_unique_receipt(self):
        raw=canonical(self.result());code,first=self.call(raw)
        self.assertEqual(code,200);self.assertFalse(first['duplicate'])
        code,second=self.call(raw)
        self.assertEqual(code,200);self.assertTrue(second['duplicate'])
        self.assertEqual(first['receipt_id'],second['receipt_id'])
        self.assertEqual(first['purpose'],'RESEARCH_RESULT_ONLY')
        with self.store.connect() as c:
            self.assertEqual(c.execute('SELECT COUNT(*) FROM research_results_v1').fetchone()[0],1)
            self.assertEqual(c.execute('SELECT COUNT(*) FROM packages').fetchone()[0],1)

    def test_https_type_byte_and_schema_boundaries(self):
        raw=canonical(self.result())
        for payload,options,expected in ((raw,{'scheme':'http'},400),
                (raw,{'content_type':'text/plain'},415),(b'x'*12001,{},413),(b'{}',{},422)):
            self.assertEqual(self.call(payload,**options)[0],expected)


if __name__=='__main__':unittest.main(verbosity=2)
