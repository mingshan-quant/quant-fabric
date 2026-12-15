"""Check only public backup message fields against synthetic receipts."""
from pathlib import Path as P
from unittest.mock import patch
import hashlib, itertools, os, subprocess as sp, tempfile, unittest
# Both locations are selected by the base commit's layout map.
if (P(__file__).resolve().parents[2] / "qf/runtime/mini/backup_v1.py").is_file():
    from qf.runtime.mini import backup_v1 as B
else:
    from producer import macos_backup_v1 as B

def sha(data):
 return hashlib.sha256(data).hexdigest()

def exercise(hub,kind,reply):
 with tempfile.TemporaryDirectory(prefix='PRIVATE_PATH_')as where:
  root=P(where).resolve();folder=root/'hub'if hub else root
  folder.mkdir(mode=0o700, exist_ok=True)
  fake=P('/fixture/never-launch');t=90000;source='Hub'if hub else'Mini'
  kind_busy=kind=='busy'
  path=folder/('WAIT_BUSY_ALERT.json'if kind_busy else'LAST_FAILURE.json')
  if kind_busy:
   point=dict(archive='PRIVATE_RAW',source_at_epoch=79200,at_epoch=79200)
   (folder/'LATEST_VERIFIED.json').write_bytes(B.wire(point if hub else dict(schema=B.SCHEMA,history=[point])))
   ref=dict(last_verified=point)
   path.write_bytes(B.wire(dict(source='PRIVATE_SLOT',reference=ref,reference_sha256=B.sha(B.wire(ref)),alarm_delivery='PENDING_DELIVERY')))
   expected='WAIT_BUSY'
  else:
   expected=('HUB_CAPTURE_FAILED'if hub else'DATA_BOUND')if kind=='known'else'UNKNOWN'
   code=expected if kind=='known'else('PRIVATE_REASON\n@external /private/PII'if kind=='injected'else'UNKNOWN_DERIVED_TOKEN')
   B.record_failure(root,code,'d'*32,hub=hub)
   row=B.decode(path.read_bytes());row.update(diagnostic=dict(state='PRESERVED',path='PRIVATE_DIAGNOSTIC'),last_verified=dict(at_epoch='PRIVATE_CLOCK'))
   path.write_bytes(B.wire(row))
  before=B.decode(path.read_bytes());sent=[];calls=[]
  def run(args,**kw):
   calls.append(args)
   if '--method'not in args:
    assert args[0]==str(fake)and 'loop-status'in args[2]
    return sp.CompletedProcess(args,0,B.wire([[dict(number=919)]]),b'')
   assert args[2:4]==['--method','POST']and args[4].endswith('/issues/919/comments')
   body=B.decode(kw['input'])['body'];saved=B.decode(path.read_bytes())
   assert saved['alarm_delivery']=='UNKNOWN'and saved['alarm_body_sha256']==sha(body.encode())
   sent.append(body)
   if reply=='timeout':raise sp.TimeoutExpired(args,30)
   u='https://github.com/'+B.ALERT_FORMAL_REPOSITORY+'/issues/919#issuecomment-717'
   if reply=='mismatch':u+='0'
   return sp.CompletedProcess(args,0,B.wire(dict(id=717,html_url=u)),b'')
  with patch.object(B.time,'time',return_value=t):
   for _ in range(2):
    if kind_busy:B.notify_stale_busy(root,fake,10800,hub=hub,runner=run)
    else:B.notify_failure(root,fake,runner=run,hub=hub)
  assert len(calls)==2 and len(sent)==1
  body=sent[0];after=B.decode(path.read_bytes())
  assert after['alarm_body_sha256']==sha(body.encode())
  assert after['alarm_delivery']==('DELIVERED'if reply=='valid'else'UNKNOWN')
  assert ('alarm_receipt' in after)==(reply=='valid')
  assert all(after[k]==v for k,v in before.items()if k!='alarm_delivery')
  leaks=(str(root)in body or 'PRIVATE_'in body or '@external'in body or 'UNKNOWN_DERIVED_TOKEN'in body)
  assert not leaks
  text=' WAIT_BUSY。已连续 10800 秒无新验证备份，阈值 10800 秒。跟进见 #1228。'if kind_busy else' 本轮未通过验证。原因码 '+expected+'。跟进见 #1228。'
  assert body=='【备份告警】'+source+text

class PublicBackupBody(unittest.TestCase):
 @patch.dict(os.environ, {"QF_BACKUP_ALERT_REPOSITORY": B.ALERT_FORMAL_REPOSITORY})
 def scenarios(self, kind):
  for hub,reply in itertools.product((False,True),("valid","timeout","mismatch")):
   with self.subTest(hub=hub,reply=reply):
    exercise(hub,kind,reply)

 def test_failure_preserves_only_the_fixed_code(self):
  self.scenarios("known")

 def test_failure_cannot_embed_user_content(self):
  self.scenarios("injected")

 def test_unknown_code_is_not_echoed(self):
  self.scenarios("unknown")

 def test_busy_ignores_prior_source_string(self):
  self.scenarios("busy")
