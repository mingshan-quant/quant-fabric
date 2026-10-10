"""Fixed NTFS metadata-only child, bounded by the existing ProcessScope runner.

No journal creation/deletion, writes, elevation, arbitrary shell or contents.
USN V2 only. Unsupported versions, wrap, access denial and large flat
directories are explicit failures, never an excuse to remove a policy root.
"""
import base64
from contextlib import contextmanager
import ctypes
from ctypes import wintypes as w
import json
import os
from pathlib import Path, PureWindowsPath
import struct
import sys
import time

if __package__ in (None,''):
    sys.path.insert(0,str(Path(__file__).resolve().parent))
from qf_d_storage import consumer as c
from qf_d_storage.sampler import WindowsHandles

MAX_NAMES=4096


def parse_journal(raw, target):
    c.require(8<=len(raw)<=65536,'USN_output_bound')
    next_usn=struct.unpack_from('<q',raw)[0];offset=8;events=[]
    while offset<len(raw):
        c.require(offset+60<=len(raw),'USN_record_truncated')
        size,major,minor=struct.unpack_from('<IHH',raw,offset)
        c.require(major==2 and minor==0 and size>=60 and size%8==0
                  and offset+size<=len(raw),'USN_version_or_length_unsupported')
        fid,parent,usn=struct.unpack_from('<QQq',raw,offset+8)
        reason=struct.unpack_from('<I',raw,offset+40)[0]
        nlen,noff=struct.unpack_from('<HH',raw,offset+56)
        c.require(nlen%2==0 and noff>=60 and noff+nlen<=size,'USN_name_bound')
        if usn<target:
            events.append({'id':fid.to_bytes(8,'little').hex()+'0'*16,
                'parent':parent.to_bytes(8,'little').hex()+'0'*16,'reason':reason})
        offset+=size
    c.require(len(events)<=1024,'USN_event_bound')
    return next_usn,events


class Native:
    def __init__(self):
        self.fs=WindowsHandles();self.end=time.monotonic()+6
    def bounded(self):c.require(time.monotonic()<self.end,'native_page_deadline')
    @contextmanager
    def chain(self,path):
        p=PureWindowsPath(path)
        c.require(p.is_absolute() and p.drive=='D:' and '..' not in p.parts
                  and len(str(p))<=240,'native_page_path')
        handles=[];ancestors=[];missing=None
        try:
            h=self.fs.open_volume('D:');handles.append(h);volume=self.fs.volume(h)
            c.require(volume['filesystem']=='NTFS' and volume['drive_type']==3,'native_NTFS_required')
            for name in p.parts[1:]:
                self.bounded();parent=self.fs.info(h)
                ancestors.append(parent['file_id'])
                try:h=self.fs.open_child(h,name)
                except OSError as exc:
                    if str(exc) not in ('NtCreateFile:0xc0000034','NtCreateFile:0xc000003a'):raise
                    names=[]
                    for value in self.fs.entries(handles[-1]):
                        self.bounded();names.append(value)
                        c.require(len(names)<=MAX_NAMES,'native_flat_directory_bound')
                    c.require(name.casefold() not in {n.casefold() for n in names},'native_absence_conflict')
                    self.fs.verify_unchanged(handles[-1]);missing=name;break
                handles.append(h);info=self.fs.info(h)
                c.require(not info['reparse'] and info['directory'],'native_ancestor_reparse_or_not_directory')
            yield h,volume,ancestors,missing
            for handle in handles:self.fs.verify_unchanged(handle)
        finally:
            for handle in reversed(handles):self.fs.close(handle)
    def directory(self,path):
        with self.chain(path) as (h,volume,ancestors,missing):
            if missing:
                return {'path':path,'allocated_bytes':0,'ids':[],'children':[],
                    'ancestor_ids':ancestors,'absent':True,'absence_verified_by_parent_enumeration':True}
            own=self.fs.info(h);ids=[own['file_id']];children=[];allocated=own['allocated_bytes'];count=0
            for name in self.fs.entries(h):
                self.bounded();count+=1;c.require(count<=MAX_NAMES,'native_flat_directory_bound')
                child=self.fs.open_child(h,name)
                try:
                    info=self.fs.info(child)
                    c.require(not info['reparse'] and (info['directory'] or info['links']==1)
                              and type(info['allocated_bytes']) is int and info['allocated_bytes']>=0,
                              'native_object_allocation_or_alias')
                    if info['directory']:children.append(str(PureWindowsPath(path)/name))
                    else:allocated+=info['allocated_bytes'];ids.append(info['file_id'])
                    self.fs.verify_unchanged(child)
                finally:self.fs.close(child)
            return {'path':path,'directory_id':own['file_id'],'allocated_bytes':allocated,
                'ids':ids,'children':children,'ancestor_ids':ancestors,'absent':False}
    @contextmanager
    def journal(self):
        k=self.fs.k
        h=k.CreateFileW(r'\\.\D:',0x80000000,7,None,3,0,None)
        c.require(h!=ctypes.c_void_p(-1).value,'native_journal_open_failed_no_elevation')
        try:yield h
        finally:c.require(k.CloseHandle(h)!=0,'native_journal_close_failed')
    def ioctl(self,h,code,payload,size):
        self.bounded();out=ctypes.create_string_buffer(size);returned=w.DWORD()
        inp=ctypes.create_string_buffer(payload) if payload else None
        call=self.fs.k.DeviceIoControl
        call.argtypes=[w.HANDLE,w.DWORD,ctypes.c_void_p,w.DWORD,ctypes.c_void_p,w.DWORD,
                       ctypes.POINTER(w.DWORD),ctypes.c_void_p]
        c.require(call(h,code,inp,len(payload),out,size,ctypes.byref(returned),None)!=0,
                  'native_journal_ioctl_failed')
        c.require(returned.value<=size,'native_journal_output_bound')
        return out.raw[:returned.value]
    def head(self):
        with self.chain('D:\\') as (_,volume,_,_):pass
        sectors,bytes_per_sector,free,total=(w.DWORD() for _ in range(4))
        query=self.fs.k.GetDiskFreeSpaceW
        query.argtypes=[w.LPCWSTR,*([ctypes.POINTER(w.DWORD)]*4)]
        query.restype=w.BOOL
        c.require(query(volume['volume_id'],ctypes.byref(sectors),ctypes.byref(bytes_per_sector),
                        ctypes.byref(free),ctypes.byref(total))!=0,'native_allocation_unit_unknown')
        unit=sectors.value*bytes_per_sector.value
        c.require(512<=unit<=2*1024*1024 and unit&(unit-1)==0,'native_allocation_unit_bound')
        volume['allocation_unit_bytes']=unit
        with self.journal() as h:raw=self.ioctl(h,0x000900f4,b'',128)
        c.require(len(raw)>=56,'native_journal_header')
        jid,first,nxt,low,maximum,size,delta=struct.unpack_from('<QqqqqQQ',raw)
        c.require(0<=first<=nxt and 0<=low<=nxt,'native_journal_range')
        return {'journal_id':jid,'first':first,'next':nxt,'lowest_valid':low,'volume':volume}
    def changes(self,before,target):
        now=self.head()
        c.require(before['volume']['volume_id']==target['volume']['volume_id']==now['volume']['volume_id']
                  and before['journal_id']==target['journal_id']==now['journal_id'],
                  'USN_journal_replaced_rebaseline_required')
        c.require(max(now['first'],now['lowest_valid'])<=before['next']<=target['next']<=now['next'],
                  'USN_gap_rebaseline_required')
        if before['next']==target['next']:return {'events':[],'complete':True,'watermark':target}
        payload=struct.pack('<qIIQQQ',before['next'],0xffffffff,0,0,0,target['journal_id'])
        with self.journal() as h:raw=self.ioctl(h,0x000900bb,payload,65536)
        nxt,events=parse_journal(raw,target['next'])
        c.require(nxt>before['next'],'USN_no_progress')
        mark=dict(target);mark['next']=min(nxt,target['next'])
        return {'events':events,'complete':nxt>=target['next'],'watermark':mark}
    def verify_roots(self,scope,nodes):
        for root in scope['persistent_roots']:
            with self.chain(root) as (h,_,_,missing):
                old=nodes[root]
                if old.get('absent'):c.require(missing is not None,'native_root_appeared_reconcile')
                else:c.require(missing is None and self.fs.info(h)['file_id']==old['directory_id'],
                               'native_root_moved_or_replaced')
        return True


class NativePages:
    def __init__(self,temp):self.temp=temp
    def call(self,op,**args):
        from qf_freqtrade_candidate_health import bounded_process
        payload=c.encoded({'op':op,**args})
        c.require(len(payload)<=32768,'native_page_request_bound')
        argv=[sys.executable,'-I','-B',str(Path(__file__).resolve()),'--native-page',
              base64.b64encode(payload).decode('ascii')]
        env={'SystemRoot':os.environ['SystemRoot'],'TEMP':self.temp,'TMP':self.temp,'TMPDIR':self.temp}
        result=bounded_process(argv,cwd=str(Path(__file__).resolve().parent),env=env,
                               timeout=8,capture_full=True,require_tree_exit=True)
        c.require(result['returncode']==0 and result['tree_exit_confirmed'] is True,
                  'native_page_child_unproven')
        return json.loads(result['_stdout_full'])
    def head(self):return self.call('head')
    def changes(self,before,target):return self.call('changes',before=before,target=target)
    def directory(self,path):return self.call('directory',path=path)
    def verify_roots(self,scope,nodes):
        roots={p:{k:v for k,v in nodes[p].items() if k in ('directory_id','absent')}
               for p in scope['persistent_roots']}
        return self.call('verify_roots',scope=scope,nodes=roots)


if __name__=='__main__':
    c.require(len(sys.argv)==3 and sys.argv[1]=='--native-page','fixed_native_child_required')
    raw=base64.b64decode(sys.argv[2],validate=True);c.require(len(raw)<=32768,'native_page_request_bound')
    value=json.loads(raw);op=value.pop('op')
    c.require(op in ('head','changes','directory','verify_roots'),'native_page_operation')
    result=getattr(Native(),op)(**value);raw=c.encoded(result)
    c.require(len(raw)<=256*1024,'native_page_output_bound')
    print(raw.decode('ascii'))
