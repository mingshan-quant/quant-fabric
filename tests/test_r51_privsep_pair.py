"""Exact observed privsep pair; no broad root/[priv]/uid74 exception.

Synthetic proc trees exercise unsafe shapes on every platform. The final Linux
root case uses real fork/setresuid74, proc identities and all-thread children;
only exe/master constants point to the local fixture Python, never Hub sshd.
"""
import copy
import io
import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import test_r51_root_preclaim as base

G=base.G
C=base.C


class ExactPrivsepPair(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory(dir=str(Path.home()));self.addCleanup(self.temp.cleanup)
  self.proc=Path(self.temp.name)/'proc';self.proc.mkdir(mode=0o700)
  p=patch.object(G,'SSH_PROC',self.proc);p.start();self.addCleanup(p.stop)
  self.group=G.ROOT_IDENTITIES[974]['cgroup'];self.parent_pid=3757614;self.child_pid=3757615
  self.role(974,1,0,'SYNTHETIC_MASTER',793,[self.parent_pid])
  self.role(self.parent_pid,974,0,'sshd: root [priv]',190426115,[self.child_pid])
  self.role(self.child_pid,self.parent_pid,74,'sshd: root [net]',190426116,[])
  self.master=G.ssh_live_identity(C,974);self.parent=G.ssh_live_identity(C,self.parent_pid)
 def role(self,pid,ppid,uid,title,birth,children,exe='/usr/sbin/sshd',comm='sshd'):
  p=self.proc/str(pid);p.mkdir(exist_ok=True);fields=['S']+['0']*50;fields[1]=str(ppid);fields[19]=str(birth)
  (p/'stat').write_text(str(pid)+' ('+comm+') '+' '.join(fields)+'\n')
  (p/'status').write_text('Name:\t'+comm+'\nUid:\t'+'\t'.join([str(uid)]*4)+'\nGid:\t'+'\t'.join([str(uid)]*4)+'\n')
  (p/'cmdline').write_bytes(title.encode()+b'\0'*8);(p/'cgroup').write_text(self.group+'\n')
  link=p/'exe'
  if link.is_symlink():link.unlink()
  link.symlink_to(exe);task=p/'task'/str(pid);task.mkdir(parents=True,exist_ok=True)
  (task/'children').write_text(' '.join(str(x)for x in children))
 def pair(self):return G.exact_root_privsep_pair(C,self.parent,self.master)
 def reset_child(self,uid=74,title='sshd: root [net]',ppid=None,exe='/usr/sbin/sshd',birth=190426116):
  self.role(self.child_pid,self.parent_pid if ppid is None else ppid,uid,title,birth,[],exe)
 def test_exact_observed_pair_keeps_full_before_after_nonroot_evidence(self):
  r=self.pair();self.assertEqual(r['before'],r['after'])
  self.assertEqual(r['classification'],'EXACT_ROOT_UNAUTHENTICATED_PRIVSEP_PAIR')
  self.assertEqual(r['before']['net_child']['uid_fields'],[74]*4)
  self.assertEqual(r['before']['parent_children']['all_children'],[self.child_pid])
  self.assertEqual(r['before']['net_child_children']['all_children'],[])
  self.assertEqual(r['before']['net_child']['ppid'],self.parent_pid)
 def test_root_priv_title_alone_with_no_net_child_is_unknown(self):
  (self.proc/str(self.parent_pid)/'task'/str(self.parent_pid)/'children').write_bytes(b'')
  with self.assertRaises(C.Denied):self.pair()
 def test_authenticated_uid0_or_other_uid_or_mixed_saved_uid_child_is_unknown(self):
  for uid in (0,73,75,1000):
   with self.subTest(uid=uid):
    self.reset_child(uid=uid)
    with self.assertRaises(C.Denied):self.pair()
  self.reset_child();p=self.proc/str(self.child_pid)/'status'
  p.write_text('Uid:\t74\t74\t0\t74\nGid:\t74\t74\t74\t74\n')
  with self.assertRaises(C.Denied):self.pair()
 def test_wrong_child_parent_exe_cgroup_username_title_or_birth_is_unknown(self):
  for kw in ({'ppid':1},{'exe':'/tmp/fake-sshd'},{'title':'sshd: other [net]'},
             {'title':'sshd: root@pts/1'},{'title':'sshd: root [net] extra'},
             {'title':'sshd: root [net]\0extra'},{'birth':190426114}):
   with self.subTest(change=kw):
    self.reset_child(**kw)
    with self.assertRaises(C.Denied):self.pair()
  self.reset_child();(self.proc/str(self.child_pid)/'cgroup').write_text('unrelated_cgroup\n')
  with self.assertRaises(C.Denied):self.pair()
 def test_parent_not_direct_master_or_wrong_live_snapshot_identity_is_unknown(self):
  for key,value in (('ppid',1),('birth',190426114),('uid',1000),('exe','/tmp/fake'),('argv_sha256','0'*64)):
   with self.subTest(key=key):
    row=dict(self.parent);row[key]=value
    with self.assertRaises(C.Denied):G.exact_root_privsep_pair(C,row,self.master)
  (self.proc/str(self.parent_pid)/'cmdline').write_bytes(b'sshd: other [priv]\0')
  row=G.ssh_live_identity(C,self.parent_pid)
  with self.assertRaises(C.Denied):G.exact_root_privsep_pair(C,row,self.master)
 def test_extra_child_in_another_thread_or_net_grandchild_is_unknown(self):
  extra=self.proc/str(self.parent_pid)/'task'/'999991';extra.mkdir();(extra/'children').write_bytes(b'999992')
  with self.assertRaises(C.Denied):self.pair()
  (extra/'children').write_bytes(b'')
  (self.proc/str(self.child_pid)/'task'/str(self.child_pid)/'children').write_bytes(b'999993')
  with self.assertRaises(C.Denied):self.pair()
 def test_master_parent_or_child_full_identity_change_between_reads_is_unknown(self):
  original=G.ssh_live_identity
  for pid,key,value in ((974,'argv_sha256','0'*64),(self.parent_pid,'birth',190426119),
       (self.parent_pid,'sshd_title','sshd: root@pts/1'),(self.child_pid,'uid_fields',[0]*4),
       (self.child_pid,'exe','/tmp/fake'),(self.child_pid,'gid_fields',[0]*4)):
   with self.subTest(pid=pid,key=key):
    counts={}
    def changed(c,which):
     row=original(c,which);counts[which]=counts.get(which,0)+1
     if which==pid and counts[which]>1:row[key]=value
     return row
    with patch.object(G,'ssh_live_identity',side_effect=changed):
     with self.assertRaises(C.Denied):self.pair()
 def test_children_inventory_change_or_disappearance_is_unknown(self):
  original=G.ssh_all_children;counts={}
  def changed(c,pid):
   r=original(c,pid);counts[pid]=counts.get(pid,0)+1
   if pid==self.parent_pid and counts[pid]>1:r['all_children'].append(999999)
   return r
  with patch.object(G,'ssh_all_children',side_effect=changed):
   with self.assertRaises(C.Denied):self.pair()
  original_identity=G.ssh_live_identity
  def gone(c,pid):
   r=original_identity(c,pid)
   if pid==self.child_pid:(self.proc/str(pid)/'status').unlink()
   return r
  with patch.object(G,'ssh_live_identity',side_effect=gone):
   with self.assertRaisesRegex(C.Denied,'UNKNOWN'):self.pair()
 def test_missing_malformed_or_oversized_proc_data_is_unknown(self):
  p=self.proc/str(self.child_pid)/'status';raw=p.read_bytes()
  for bad in (b'Uid: 74\n',b'Uid: 74 74 74 74\nUid: 74 74 74 74\n',b'x'*16385):
   with self.subTest(length=len(bad)):
    p.write_bytes(bad)
    with self.assertRaises(C.Denied):self.pair()
  p.write_bytes(raw);(self.proc/str(self.child_pid)/'task'/str(self.child_pid)/'children').write_bytes(b'x')
  with self.assertRaises(C.Denied):self.pair()
 def full_check(self):
  policy=copy.deepcopy(G.ROOT_IDENTITIES);policy[974]=dict(self.master);rows=copy.deepcopy(policy)
  rows[self.parent_pid]=dict(self.parent);me=os.getpid()
  rows[me]={'pid':me,'uid':0,'ppid':3705031,'birth':123,'comm':'platform-python',
   'exe':G.OBSERVER_EXE,'cgroup':rows[3705031]['cgroup'],'argv_sha256':C.sha(b'SYNTHETIC_observer')}
  original=open
  def opening(path,*args,**kw):
   if str(path)=='/proc/'+str(self.parent_pid)+'/cmdline':return io.BytesIO((self.proc/str(self.parent_pid)/'cmdline').read_bytes())
   return original(path,*args,**kw)
  with patch.object(G,'ROOT_IDENTITIES',policy),patch('builtins.open',side_effect=opening):return G.check_processes(C,{'rows':rows})
 def test_each_complete_check_retains_pair_and_second_sample_rechecks_uid0_transition(self):
  first=self.full_check();second=self.full_check()
  self.assertEqual(len(first['exact_ssh_privsep_pairs']),1);self.assertEqual(first,second)
  self.assertEqual(first['exact_ssh_privsep_pairs'][0]['before']['net_child']['uid'],74)
  self.reset_child(uid=0)
  with self.assertRaises(C.Denied):self.full_check()


@unittest.skipUnless(sys.platform.startswith('linux')and os.geteuid()==0,'real Linux root/uid74 fixture; synthetic contract runs everywhere')
class RealPrivsepProcesses(unittest.TestCase):
 def test_real_uid74_pair_uid0_denial_proc_identity_children_and_release_race(self):
  import ctypes
  libc=ctypes.CDLL(None);old_comm=Path('/proc/self/comm').read_text().strip()
  self.assertEqual(libc.prctl(15,b'sshd',0,0,0),0)
  script=r'''import ctypes,json,os,sys
libc=ctypes.CDLL(None)
def title(value):
 libc.prctl(15,b'sshd',0,0,0)
 raw=open('/proc/self/stat').read();fields=raw[raw.rfind(')')+1:].split()
 start,end=int(fields[45]),int(fields[46]);data=value.encode()
 if end-start<=len(data):raise ValueError('fixture argv bound')
 ctypes.memset(start,0,end-start);ctypes.memmove(start,data,len(data))
ready_r,ready_w=os.pipe();release_r,release_w=os.pipe()
pid=os.fork()
if pid==0:
 os.close(ready_r);os.close(release_w)
 os.setresgid(74,74,74);os.setresuid(74,74,74)
 title('sshd: root [net]');os.write(ready_w,b'R');os.close(ready_w)
 os.read(release_r,1);os.close(release_r);os._exit(0)
os.close(ready_w);os.close(release_r);title('sshd: root [priv]')
if os.read(ready_r,1)!=b'R':raise ValueError('fixture child not ready')
os.close(ready_r);print(json.dumps({'parent':os.getpid(),'child':pid}),flush=True)
sys.stdin.buffer.read(1);os.write(release_w,b'Q');os.close(release_w);os.waitpid(pid,0)
'''
  proc=None
  try:
   proc=subprocess.Popen([sys.executable,'-I','-B','-S','-c',script,'PAD'*100],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
   self.assertTrue(select.select([proc.stdout],[],[],5)[0],'real privsep fixture failed to become ready')
   line=proc.stdout.readline()
   if not line:self.fail('fixture stderr: '+proc.stderr.read(4096).decode())
   ids=json.loads(line.decode());master=G.ssh_live_identity(C,os.getpid());parent=G.ssh_live_identity(C,ids['parent'])
   with patch.object(G,'SSH_PRIVSEP_EXE',os.readlink('/proc/self/exe')),patch.object(G,'SSH_PRIVSEP_MASTERS',(os.getpid(),)):
    result=G.exact_root_privsep_pair(C,parent,master)
    self.assertEqual(result['before'],result['after'])
    self.assertEqual(result['before']['net_child']['uid_fields'],[74]*4)
    self.assertEqual(result['before']['parent_children']['all_children'],[ids['child']])
    proc.stdin.write(b'Q');proc.stdin.flush();proc.stdin.close();self.assertEqual(proc.wait(timeout=5),0)
    with self.assertRaises(C.Denied):G.exact_root_privsep_pair(C,parent,master)
   proc.stdout.close();proc.stderr.close()
   # A real uid0 child with the same deceptive [net] title must still fail.
   postauth=script.replace('os.setresgid(74,74,74);os.setresuid(74,74,74)',
                          'os.setresgid(0,0,0);os.setresuid(0,0,0)')
   proc=subprocess.Popen([sys.executable,'-I','-B','-S','-c',postauth,'PAD'*100],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
   self.assertTrue(select.select([proc.stdout],[],[],5)[0]);line=proc.stdout.readline()
   if not line:self.fail('uid0 fixture stderr: '+proc.stderr.read(4096).decode())
   ids=json.loads(line.decode());master=G.ssh_live_identity(C,os.getpid());parent=G.ssh_live_identity(C,ids['parent'])
   with patch.object(G,'SSH_PRIVSEP_EXE',os.readlink('/proc/self/exe')),patch.object(G,'SSH_PRIVSEP_MASTERS',(os.getpid(),)):
    with self.assertRaises(C.Denied):G.exact_root_privsep_pair(C,parent,master)
   proc.stdin.write(b'Q');proc.stdin.flush();proc.stdin.close();self.assertEqual(proc.wait(timeout=5),0)
  finally:
   if proc is not None:
    if proc.poll()is None:
     try:proc.stdin.close()
     except (OSError,ValueError):pass
     try:proc.wait(timeout=5)
     except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=2)
    proc.stdout.close();proc.stderr.close()
   libc.prctl(15,old_comm.encode(),0,0,0)


if __name__=='__main__':unittest.main(verbosity=2)
