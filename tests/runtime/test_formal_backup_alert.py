"""Formal backup alert routing with a synthetic read and send interface."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from qf.runtime.mini import backup_v1 as B

QUERY=['api','repos/quant-fabric-labs/quant-fabric/issues?labels=loop-status&state=open&per_page=100',
       '--paginate','--slurp']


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
        if not stored and argv[1:] == QUERY:
         return subprocess.CompletedProcess(argv,0,B.wire([[dict(number=949)]]),b'')
        return sent(argv, **kw)
       B.notify_failure(directory,Path('/existing/gh'),runner)
       B.notify_failure(directory,Path('/existing/gh'),runner)
       after=B.decode(path.read_bytes());self.assertEqual(len(calls),1)
       self.assertEqual(after['alarm_delivery'],'DELIVERED')
       self.assertEqual(after['alarm_target'],stored or dict(repository="quant-fabric-labs/quant-fabric",issue_number=issue))
       self.assertEqual(after['last_verified'],before['last_verified'])
       self.assertEqual(after['first_failure_at_epoch'],before['first_failure_at_epoch'])

    @patch.dict(os.environ, {"QF_BACKUP_ALERT_REPOSITORY":"quant-fabric-labs/quant-fabric"})
    def test_alert_queue_requires_exactly_one_open_loop_status_issue(self):
     pull=dict(number=950,pull_request=dict(url='https://api.github.com/repos/quant-fabric-labs/quant-fabric/pulls/950'))
     cases=(('none',[[]],'ALERT_QUEUE_ENTRY_MISSING'),
            ('pull request only',[[pull]],'ALERT_QUEUE_ENTRY_MISSING'),
            ('two issues',[[dict(number=949),dict(number=951)]],'ALERT_QUEUE_ENTRY_AMBIGUOUS'),
            ('two issues across pages',[[dict(number=949)],[dict(number=951)]],'ALERT_QUEUE_ENTRY_AMBIGUOUS'),
            ('number not an integer',[[dict(number='949')]],'ALERT_QUEUE_ENTRY_AMBIGUOUS'),
            ('page not a list',[dict(number=949)],'ALERT_QUEUE_BODY'),
            ('body not pages',dict(number=949),'ALERT_QUEUE_BODY'))
     for index,(name,pages,error) in enumerate(cases):
      with self.subTest(name):
       directory=B.private_dir(self.root/str(index));B.record_failure(directory,'DATA_BOUND');calls=[]
       def run(argv,**kw):
        calls.append(argv)
        return subprocess.CompletedProcess(argv,0,B.wire(pages),b'')
       B.notify_failure(directory,Path('/existing/gh'),run)
       self.assertEqual(calls,[['/existing/gh',*QUERY]])
       after=B.decode((directory/'LAST_FAILURE.json').read_bytes())
       self.assertEqual(after['alarm_delivery'],'PENDING_DELIVERY');self.assertNotIn('alarm_target',after)
       self.assertEqual(after['alarm_error'],error)

    @patch.dict(os.environ, {"QF_BACKUP_ALERT_REPOSITORY":"quant-fabric-labs/quant-fabric"})
    def test_alert_queue_skips_labelled_pull_requests(self):
     directory=B.private_dir(self.root/'skip');B.record_failure(directory,'DATA_BOUND');calls=[]
     pull=dict(number=950,pull_request=dict(url='https://api.github.com/repos/quant-fabric-labs/quant-fabric/pulls/950'))
     def run(argv,**kw):
      calls.append(argv)
      if argv[1:]==QUERY:return subprocess.CompletedProcess(argv,0,B.wire([[pull],[dict(number=949)]]),b'')
      url='https://github.com/quant-fabric-labs/quant-fabric/issues/949#issuecomment-8'
      return subprocess.CompletedProcess(argv,0,B.wire(dict(id=8,html_url=url)),b'')
     B.notify_failure(directory,Path('/existing/gh'),run)
     after=B.decode((directory/'LAST_FAILURE.json').read_bytes())
     self.assertEqual(after['alarm_delivery'],'DELIVERED')
     self.assertEqual(after['alarm_target'],dict(repository='quant-fabric-labs/quant-fabric',issue_number=949))
     self.assertEqual(calls[1][1:4],['api','--method','POST'])

