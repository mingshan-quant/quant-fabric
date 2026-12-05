"""Formal backup alert routing with a synthetic read and send interface."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from producer import macos_backup_v1 as B


class FormalBackupAlerts(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()

    @patch.dict(os.environ, {"QF_BACKUP_ALERT_REPOSITORY":"quant-fabric-labs/quant-fabric"})
    def test_alarm_accepts_formal_header_and_preserves_frozen_legacy_target(self):
     for header,stored in (('quant-fabric-labs/quant-fabric',None),
                           ('aba415319ming/quant-fabric',dict(repository='aba415319ming/quant-fabric',issue_number=228))):
      with self.subTest(header=header,stored=stored):
       directory=B.private_dir(self.root/header.split('/')[0]);B.record_failure(directory,'DATA_BOUND')
       path=directory/'LAST_FAILURE.json';before=B.decode(path.read_bytes())
       if stored:
        before['alarm_target']=stored;path.write_bytes(B.wire(before))
       issue=stored['issue_number'] if stored else 949
       calls=[]
       def sent(argv,**kw):
        calls.append(argv)
        self.assertEqual(argv[1:],['api','--method','POST',
          f'repos/quant-fabric-labs/quant-fabric/issues/{issue}/comments','--input','-'])
        url=f'https://github.com/quant-fabric-labs/quant-fabric/issues/{issue}#issuecomment-7'
        return subprocess.CompletedProcess(argv,0,B.wire(dict(id=7,html_url=url)),b'')
       def runner(argv, **kw):
        if not stored and argv[1:] == ['api','repos/quant-fabric-labs/quant-fabric/issues/233']:
         body=f'现役互督入口：https://github.com/{header}/issues/949'
         return subprocess.CompletedProcess(argv,0,B.wire(dict(body=body)),b'')
        return sent(argv, **kw)
       B.notify_failure(directory,Path('/existing/gh'),runner)
       B.notify_failure(directory,Path('/existing/gh'),runner)
       after=B.decode(path.read_bytes());self.assertEqual(len(calls),1)
       self.assertEqual(after['alarm_delivery'],'DELIVERED')
       self.assertEqual(after['alarm_target'],stored or dict(repository="quant-fabric-labs/quant-fabric",issue_number=issue))
       self.assertEqual(after['last_verified'],before['last_verified'])
       self.assertEqual(after['first_failure_at_epoch'],before['first_failure_at_epoch'])

    @patch.dict(os.environ, {"QF_BACKUP_ALERT_REPOSITORY":"quant-fabric-labs/quant-fabric"})
    def test_alert_queue_requires_one_first_line_target_for_this_repository(self):
     valid='现役互督入口：https://github.com/quant-fabric-labs/quant-fabric/issues/949'
     other=valid.replace('quant-fabric-labs/','unrelated-owner/')
     for index,body in enumerate((other,valid+'｜'+valid,'Main232\n'+valid)):
      with self.subTest(body=body):
       directory=B.private_dir(self.root/str(index));B.record_failure(directory,'DATA_BOUND');calls=[]
       def run(argv,**kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv,0,B.wire(dict(body=body)),b'')
       B.notify_failure(directory,Path('/existing/gh'),run)
       self.assertEqual(calls,[['/existing/gh','api','repos/quant-fabric-labs/quant-fabric/issues/233']])
       after=B.decode((directory/'LAST_FAILURE.json').read_bytes())
       self.assertEqual(after['alarm_delivery'],'PENDING_DELIVERY');self.assertNotIn('alarm_target',after)

