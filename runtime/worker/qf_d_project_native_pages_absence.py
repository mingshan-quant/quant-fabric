"""Original fixed NTFS page primitives plus actual directory stream bounds."""
import base64,ctypes,hashlib,json,os,sys
from pathlib import Path,PureWindowsPath
if __package__ in (None,''):sys.path.insert(0,str(Path(__file__).resolve().parent))
from qf_d_storage import consumer as c
from qf_d_native_pages import Native as OriginalNative,NativePages as OriginalPages,MAX_NAMES
from qf_d_project_allocation import directory_stream_upper_bound


class Native(OriginalNative):
    def directory(self,path):
        with self.chain(path) as (handle,volume,ancestors,missing):
            if missing is not None:
                # Original Native.chain has enumerated the real parent,
                # pinned plain NTFS ancestors and retained their identities.
                # Context-manager exit rechecks every held handle as well.
                c.require(bool(ancestors) and all(type(fid) is str and len(fid)==32 and
                    fid[16:]=='0'*16 for fid in ancestors),'native_absence_ancestor_identity_UNSUPPORTED')
                return {'path':path,'allocated_bytes':0,'allocated_upper_bound_bytes':0,'ids':[],'children':[],
                    'ancestor_ids':ancestors,'absent':True,'absence_verified_by_parent_enumeration':True,
                    'absence_upper_from_original_parent_enumeration':True,'directory_streams_queried':False}
            own=self.fs.info(handle);c.require(own['directory'],'readonly_native_directory_required')
            c.require(all(type(fid) is str and len(fid)==32 and fid[16:]=='0'*16 for fid in ancestors),
                'readonly_USN_V2_ancestor_identity_UNSUPPORTED')
            c.require(type(own['file_id']) is str and len(own['file_id'])==32 and
                own['file_id'][16:]=='0'*16,'readonly_USN_V2_file_identity_UNSUPPORTED')
            streams=ctypes.create_string_buffer(65536)
            c.require(self.fs.k.GetFileInformationByHandleEx(handle,7,streams,len(streams))!=0,
                'readonly_native_directory_stream_UNSUPPORTED')
            extra=directory_stream_upper_bound(streams.raw)
            ids=[own['file_id']];children=[];lower=own['allocated_bytes'];upper=lower+extra;count=0
            for name in self.fs.entries(handle):
                self.bounded();count+=1;c.require(count<=MAX_NAMES,'native_flat_directory_bound')
                child=self.fs.open_child(handle,name)
                try:
                    info=self.fs.info(child)
                    c.require(type(info['file_id']) is str and len(info['file_id'])==32 and
                        info['file_id'][16:]=='0'*16,'readonly_USN_V2_file_identity_UNSUPPORTED')
                    c.require(not info['reparse'] and not info.get('delete_pending',False) and
                        (info['directory'] or info['links']==1) and type(info['allocated_bytes']) is int
                        and info['allocated_bytes']>=0,'native_object_allocation_or_alias')
                    if info['directory']:children.append(str(PureWindowsPath(path)/name))
                    else:lower+=info['allocated_bytes'];upper+=info['allocated_bytes'];ids.append(info['file_id'])
                    self.fs.verify_unchanged(child)
                finally:self.fs.close(child)
            self.fs.verify_unchanged(handle)
            c.require(self.fs.info(handle)==own,'readonly_native_directory_changed')
            final=ctypes.create_string_buffer(65536)
            c.require(self.fs.k.GetFileInformationByHandleEx(handle,7,final,len(final))!=0 and
                directory_stream_upper_bound(final.raw)==extra,'readonly_native_directory_stream_changed')
            return {'path':path,'directory_id':own['file_id'],'allocated_bytes':lower,'ids':ids,
                'children':children,'ancestor_ids':ancestors,'absent':False,
                'allocated_upper_bound_bytes':upper,'directory_stream_allocation_upper_bound_bytes':extra,
                'directory_streams_queried':True}


class NativePages(OriginalPages):
    def call(self,op,**args):
        from qf_freqtrade_candidate_health import bounded_process
        from qf_d_readonly_bootstrap import read
        source=Path(__file__).resolve();raw=read(source,128*1024);sha=hashlib.sha256(raw).hexdigest()
        payload=c.encoded({'op':op,**args});c.require(len(payload)<=32768,'native_page_request_bound')
        argv=[sys.executable,'-I','-B',str(source),'--readonly-native-page',sha,base64.b64encode(payload).decode('ascii')]
        env={'SystemRoot':os.environ['SystemRoot'],'TEMP':self.temp,'TMP':self.temp,'TMPDIR':self.temp}
        result=bounded_process(argv,cwd=str(source.parent),env=env,timeout=8,capture_full=True,require_tree_exit=True)
        c.require(result['returncode']==0 and result['tree_exit_confirmed'] is True and
            result.get('timeout') is False,'native_page_child_unproven')
        text=result['_stdout_full'];c.require(type(text) is str and len(text.encode())<=512*1024,'native_page_output_bound')
        value=json.loads(text);c.require(hashlib.sha256(read(source,128*1024)).hexdigest()==sha and
            value['producer_source_sha256']==sha,'readonly_native_source_changed')
        return value['page']


if __name__=='__main__':
    from qf_d_readonly_bootstrap import read
    c.require(len(sys.argv)==4 and sys.argv[1]=='--readonly-native-page','fixed_native_child_required')
    source=Path(__file__).resolve();sha=hashlib.sha256(read(source,128*1024)).hexdigest()
    c.require(sha==sys.argv[2],'readonly_native_source_changed')
    raw=base64.b64decode(sys.argv[3],validate=True);c.require(len(raw)<=32768,'native_page_request_bound')
    value=json.loads(raw);op=value.pop('op')
    c.require(op in ('head','changes','directory','verify_roots'),'native_page_operation')
    result=getattr(Native(),op)(**value)
    c.require(hashlib.sha256(read(source,128*1024)).hexdigest()==sha,'readonly_native_final_source_changed')
    raw=c.encoded({'page':result,'producer_source_sha256':sha});c.require(len(raw)<=512*1024,'native_page_output_bound')
    print(raw.decode('ascii'))
