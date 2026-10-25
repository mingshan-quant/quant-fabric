"""Board's full bounded logical identity; no Hub/Windows/service operations."""
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests import test_r40_windows_board as old

board=old.board


class LogicalSource(unittest.TestCase):
    write=old.BuildTests.write

    def setUp(self):
        old.BuildTests.setUp(self)
        reader=patch.object(board,'_SOURCE_READER',None);reader.start();self.patchers.append(reader)

    def tearDown(self):old.BuildTests.tearDown(self)

    def cache(self,size=54414,*,encoding='gzip',at=None,wire_size=None):
        at=at or self.now
        doc={**old.native(at=at),'generated_at':at,'padding':''}
        encode=lambda value:json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()+b'\n'
        need=size-len(encode(doc));self.assertGreaterEqual(need,0)
        seed=hashlib.shake_256(b'SYNTHETIC bounded board status').hexdigest(4096)
        doc['padding']=(seed*((need+len(seed)-1)//len(seed)))[:need]
        logical=encode(doc);self.assertEqual(len(logical),size)
        wire=gzip.compress(logical,mtime=0) if encoding=='gzip' else logical
        if wire_size is not None:
            self.assertEqual(encoding,'gzip');self.assertGreater(wire_size,len(wire))
            wire=wire[:3]+bytes([wire[3]|8])+wire[4:10]+b'x'*(wire_size-len(wire)-1)+b'\x00'+wire[10:]
        wire_ref='inbox/hub_status.http_body.gz' if encoding=='gzip' else 'inbox/hub_status.json'
        (self.root/'inbox/hub_status.json').write_bytes(logical)
        (self.root/wire_ref).write_bytes(wire)
        meta={'state':'RECEIVED','collected_at':self.now,'source_generated_at':at,
            'source_sha256':hashlib.sha256(logical).hexdigest(),
            'source_representation':'HTTP_CONTENT_DECODED_JSON' if encoding=='gzip' else 'HTTP_BODY_AS_RECEIVED',
            'http_content_encoding':encoding,'http_wire_ref':wire_ref,'http_wire_bytes':len(wire),
            'http_wire_sha256':hashlib.sha256(wire).hexdigest(),'logical_bytes':len(logical),
            'logical_sha256':hashlib.sha256(logical).hexdigest()}
        self.write('state/hub_feedback.json',meta)
        return doc,logical,wire,meta

    def test_complete54414_logical_uses_logical_hash_not_gzip_or_prefix(self):
        doc,raw,wire,meta=self.cache()
        self.assertLess(len(wire),50000);self.assertLessEqual(len(raw),len(wire)*64)
        observed,feedback,digest=board.hub_source(str(self.root))
        self.assertEqual(observed,doc);self.assertEqual(feedback,meta)
        self.assertEqual(digest,hashlib.sha256(raw).hexdigest())
        self.assertNotEqual(digest,hashlib.sha256(wire).hexdigest())
        self.assertNotEqual(digest,hashlib.sha256(raw[:50001]).hexdigest())
        result=board.build();self.assertTrue(result['pairing']['registered'])
        self.assertEqual(result['current']['registration']['source_at'],doc['generated_at'])
        self.assertEqual(result['hub']['generated_at'],doc['generated_at'])

    def test_exact262144_logical_and_plus_one(self):
        for size,accepted in ((262144,True),(262145,False)):
            with self.subTest(size=size):
                doc,raw,wire,_=self.cache(size)
                self.assertLessEqual(len(wire),50000);self.assertLessEqual(len(raw),len(wire)*64)
                got,_,digest=board.hub_source(str(self.root))
                self.assertEqual(digest is not None,accepted)
                if accepted:self.assertEqual(got,doc)

    def test_exact50000_wire_plus_one_and_identity_old_ceiling(self):
        for size,accepted in ((50000,True),(50001,False)):
            with self.subTest(wire=size):
                self.cache(wire_size=size)
                self.assertEqual(board.hub_source(str(self.root))[2] is not None,accepted)
        for size,accepted in ((50000,True),(50001,False)):
            with self.subTest(identity=size):
                self.cache(size,encoding='identity')
                self.assertEqual(board.hub_source(str(self.root))[2] is not None,accepted)

    def test_old_plain_identity_keeps_original_bytes_and_source_time(self):
        doc=old.native(fault=True,at=self.now);raw=json.dumps(doc,indent=2).encode()+b'\r\n'
        (self.root/'inbox/hub_status.json').write_bytes(raw)
        meta={'state':'RECEIVED','collected_at':self.now,'source_generated_at':self.now,
              'source_sha256':hashlib.sha256(raw).hexdigest()}
        self.write('state/hub_feedback.json',meta)
        got,feedback,digest=board.hub_source(str(self.root))
        self.assertEqual(got,doc);self.assertEqual(digest,meta['source_sha256']);self.assertEqual(feedback,meta)
        result=board.build();self.assertTrue(result['pairing']['registered'])
        self.assertEqual(result['current']['execution']['color'],'red')

    def test_old_plain_no_metadata_stays_readable_without_asserting_registration(self):
        doc=old.native(at=self.now);raw=json.dumps(doc).encode()
        (self.root/'inbox/hub_status.json').write_bytes(raw)
        got,meta,digest=board.hub_source(str(self.root))
        self.assertEqual(got,doc);self.assertEqual(meta,{})
        self.assertEqual(digest,hashlib.sha256(raw).hexdigest())
        self.assertIsNone(board.build()['pairing']['registered'])

    def test_missing_wire_bad_crc_multi_member_trailing_and_hash_never_authenticate(self):
        for bad in ('missing','crc','members','trailing','ratio','wire_hash','logical_hash','path','partial_metadata'):
            with self.subTest(bad=bad):
                doc,raw,wire,meta=self.cache();wire_path=self.root/'inbox/hub_status.http_body.gz'
                if bad=='missing':wire_path.unlink()
                elif bad in ('crc','members','trailing'):
                    if bad=='crc':changed=bytearray(wire);changed[-8]^=1;changed=bytes(changed)
                    elif bad=='members':changed=wire+gzip.compress(b'{}',mtime=0)
                    else:changed=wire+b'\x00'
                    wire_path.write_bytes(changed);meta.update(http_wire_bytes=len(changed),http_wire_sha256=hashlib.sha256(changed).hexdigest())
                elif bad=='ratio':
                    doc['padding']='A'*len(doc['padding'])
                    logical=json.dumps(doc,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()+b'\n'
                    compressed=gzip.compress(logical,mtime=0);self.assertGreater(len(logical),len(compressed)*64)
                    (self.root/'inbox/hub_status.json').write_bytes(logical);wire_path.write_bytes(compressed)
                    meta.update(source_sha256=hashlib.sha256(logical).hexdigest(),logical_sha256=hashlib.sha256(logical).hexdigest(),
                                logical_bytes=len(logical),http_wire_bytes=len(compressed),http_wire_sha256=hashlib.sha256(compressed).hexdigest())
                elif bad=='wire_hash':meta['http_wire_sha256']='0'*64
                elif bad=='logical_hash':meta['logical_sha256']='0'*64
                elif bad=='path':meta['http_wire_ref']='inbox/other.gz'
                else:meta.pop('http_wire_ref')
                self.write('state/hub_feedback.json',meta)
                self.assertIsNone(board.hub_source(str(self.root))[2])
                self.assertIsNot(board.build()['pairing']['registered'],True)

    def test_torn_wire_logical_metadata_generations_never_use_partial_json(self):
        original=self.cache()
        saved={p:(self.root/p).read_bytes() for p in ('inbox/hub_status.json','inbox/hub_status.http_body.gz','state/hub_feedback.json')}
        for change in saved:
            with self.subTest(changed=change):
                self.cache(at=(datetime.now(timezone.utc)-timedelta(seconds=5)).isoformat().replace('+00:00','Z'))
                updated={p:(self.root/p).read_bytes() for p in saved}
                for p,raw in saved.items():(self.root/p).write_bytes(raw)
                (self.root/change).write_bytes(updated[change])
                self.assertIsNone(board.hub_source(str(self.root))[2])

    def test_401_and403_fault_stay_red_until_newer_source_not_new_collection(self):
        source=(datetime.now(timezone.utc)-timedelta(seconds=30)).isoformat().replace('+00:00','Z')
        failure=(datetime.now(timezone.utc)-timedelta(seconds=10)).isoformat().replace('+00:00','Z')
        self.cache(at=source);self.assertTrue(board.build()['pairing']['registered'])
        for code in (401,403):
            self.write('state/hub_feedback.json',{'state':'UNKNOWN','http_status':code,'collected_at':failure})
            self.assertEqual(board.build()['current']['registration']['color'],'red')
            doc,raw,wire,meta=self.cache(at=source)
            result=board.build();self.assertEqual(result['current']['registration']['color'],'red')
            self.assertEqual(result['current']['registration']['source_at'],failure)

    def test_helper_code_origin_is_fixed_not_data_root_or_sys_path_and_read_creates_no_state(self):
        self.cache();(self.root/'producer/feedback_state.py').write_text('raise RuntimeError("UNTRUSTED DATA ROOT CODE")\n')
        before={str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertIsNotNone(board.hub_source(str(self.root))[2])
        after={str(p.relative_to(self.root)):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        self.assertEqual(before,after)
        self.assertNotEqual(Path(board._SOURCE_READER.__globals__['__file__']).resolve(),
                            (self.root/'producer/feedback_state.py').resolve())

    def test_missing_explicit_helper_fails_modern_cache_without_implicit_import(self):
        self.cache()
        with patch.object(board,'_SOURCE_HELPER',str(self.root/'missing-fixed-helper.py')):
            self.assertIsNone(board.hub_source(str(self.root))[2])
        self.assertIsNone(board._SOURCE_READER)

    def test_metadata_changed_after_validation_cannot_clear_fault(self):
        self.cache();board.hub_source(str(self.root));original=board._SOURCE_READER
        def changed(root):
            result=original(root)
            self.write('state/hub_feedback.json',{'state':'UNKNOWN','http_status':401,'collected_at':self.now})
            return result
        with patch.object(board,'_SOURCE_READER',changed):
            doc,meta,digest=board.hub_source(str(self.root))
            self.assertIsNone(digest);self.assertEqual(meta['http_status'],401)
            self.assertEqual(old.view.current_registration(meta,digest,datetime.now(timezone.utc))['color'],'red')

    def test_duplicate_json_and_non_json_or_partial_logical_no_authentication(self):
        for raw in (b'{"simulation":{},"simulation":{}}\n',b'not-json',b'{"simulation":'):
            with self.subTest(raw=raw):
                self.cache();(self.root/'inbox/hub_status.json').write_bytes(raw)
                self.assertIsNone(board.hub_source(str(self.root))[2])


if __name__=='__main__':unittest.main(verbosity=2)
