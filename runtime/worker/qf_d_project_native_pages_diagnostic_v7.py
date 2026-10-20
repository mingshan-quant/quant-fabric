"""Original fixed NTFS page primitives plus actual directory stream bounds."""
import base64,ctypes,hashlib,json,os,sys
from pathlib import Path,PureWindowsPath
if __package__ in (None,''):sys.path.insert(0,str(Path(__file__).resolve().parent))
from qf_d_storage import consumer as c
from qf_d_native_pages import Native as OriginalNative,NativePages as OriginalPages,MAX_NAMES
from qf_d_project_allocation import directory_stream_upper_bound
import qf_d_readonly_alias_inventory_v1 as alias_stock

DIRECTORY_STREAM_SCHEMA = 'held_directory_stream_enumeration_v1'
ERROR_HANDLE_EOF = 38
ERRORS = {5: 'ACCESS_DENIED', 6: 'INVALID_HANDLE', 50: 'NOT_SUPPORTED',
          87: 'INVALID_PARAMETER', 122: 'BUFFER_INSUFFICIENT', 234: 'BUFFER_MORE_DATA'}
PREFIX = 'readonly_native_directory_stream_'


def directory_stream_query(fs, handle, bounded):
    """Query the same held native handle; caller owns source/NTFS/identity proof."""
    bounded()
    data = ctypes.create_string_buffer(65536)
    # WindowsHandles owns kernel32 with use_last_error=True. Clear the private
    # ctypes slot before the call; copy it immediately, before fallible work.
    ctypes.set_last_error(0)
    ok = fs.k.GetFileInformationByHandleEx(handle, 7, data, len(data))
    error = ctypes.get_last_error()
    if not ok:
        if error != ERROR_HANDLE_EOF:
            raise ValueError(PREFIX + ERRORS.get(error, 'OTHER_NATIVE_ERROR'))
        # Microsoft documents this as an enumeration with no returned streams.
        # No stream buffer is parsed, and no arbitrary failed query is accepted.
        return dict(schema=DIRECTORY_STREAM_SCHEMA, outcome='DOCUMENTED_NO_STREAMS_EOF',
                    allocated_upper_bound_bytes=0, query_error=ERROR_HANDLE_EOF,
                    stream_buffer_sha256=None)
    upper = directory_stream_upper_bound(data.raw)
    # Nonzero return with an empty/malformed buffer still fails the parser.
    return dict(schema=DIRECTORY_STREAM_SCHEMA, outcome='NATIVE_STREAMS_RETURNED',
                allocated_upper_bound_bytes=upper, query_error=None,
                stream_buffer_sha256=hashlib.sha256(data.raw).hexdigest())



def object_allocation_guard(info):
    """Same five native clauses after required shape/type checks.

    NON_DIRECTORY is the original FILE_STANDARD_INFORMATION Directory flag,
    not proof of an ordinary file or an actual alias. No names/IDs escape.
    Directory link counts retain the original exemption. Native info() emits bool flags, integer link counts and integer allocation.
    Invalid/absent native shapes refuse before the retained five clauses.
    """
    c.require(type(info) is dict, 'native_object_info_shape_UNKNOWN')
    c.require(all(key in info for key in ('directory', 'reparse', 'allocated_bytes')),
        'native_object_required_field_MISSING')
    c.require(type(info['directory']) is bool, 'native_object_directory_type_UNKNOWN')
    c.require(type(info['reparse']) is bool, 'native_object_reparse_type_UNKNOWN')
    c.require(type(info.get('delete_pending', False)) is bool,
        'native_object_delete_pending_type_UNKNOWN')
    kind = 'DIRECTORY' if info['directory'] else 'NON_DIRECTORY'
    c.require(not info['reparse'], 'native_object_' + kind + '_reparse_FORBIDDEN')
    c.require(not info.get('delete_pending', False),
        'native_object_' + kind + '_delete_pending_FORBIDDEN')
    if not info['directory']:
        c.require('links' in info, 'native_object_required_field_MISSING')
        c.require(type(info['links']) is int, 'native_object_NON_DIRECTORY_links_type_UNKNOWN')
        c.require(info['links'] >= 0, 'native_object_NON_DIRECTORY_links_negative_UNKNOWN')
        c.require(info['links'] != 0, 'native_object_NON_DIRECTORY_links_ZERO_UNQUALIFIED')
        c.require(info['links'] == 1, 'native_object_NON_DIRECTORY_links_MULTIPLE_FORBIDDEN')
    c.require(type(info['allocated_bytes']) is int,
        'native_object_' + kind + '_allocation_type_UNKNOWN')
    c.require(info['allocated_bytes'] >= 0,
        'native_object_' + kind + '_allocation_negative_UNKNOWN')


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
                    'absence_upper_from_original_parent_enumeration':True,'directory_streams_queried':False,'stock_records':[]}
            own=self.fs.info(handle);c.require(own['directory'],'readonly_native_directory_required')
            c.require(all(type(fid) is str and len(fid)==32 and fid[16:]=='0'*16 for fid in ancestors),
                'readonly_USN_V2_ancestor_identity_UNSUPPORTED')
            c.require(type(own['file_id']) is str and len(own['file_id'])==32 and
                own['file_id'][16:]=='0'*16,'readonly_USN_V2_file_identity_UNSUPPORTED')
            streams=directory_stream_query(self.fs,handle,self.bounded)
            extra=streams['allocated_upper_bound_bytes']
            ids=[own['file_id']];children=[];records=[alias_stock.record(own)];count=0
            for name in self.fs.entries(handle):
                self.bounded();count+=1;c.require(count<=MAX_NAMES,'native_flat_directory_bound')
                child=self.fs.open_child(handle,name)
                try:
                    info=self.fs.info(child)
                    c.require(type(info['file_id']) is str and len(info['file_id'])==32 and
                        info['file_id'][16:]=='0'*16,'readonly_USN_V2_file_identity_UNSUPPORTED')
                    row=alias_stock.record(info)
                    if info['directory']:children.append(str(PureWindowsPath(path)/name))
                    else:records.append(row);ids.append(info['file_id'])
                    self.fs.verify_unchanged(child)
                finally:self.fs.close(child)
            self.fs.verify_unchanged(handle)
            c.require(self.fs.info(handle)==own,'readonly_native_directory_changed')
            final=directory_stream_query(self.fs,handle,self.bounded)
            c.require(final==streams,'readonly_native_directory_stream_changed')
            stock=alias_stock.summarize(records)
            return {'path':path,'directory_id':own['file_id'],'allocated_bytes':stock['allocated_lower_bound_bytes'],'ids':list(dict.fromkeys(ids)),
                'children':children,'ancestor_ids':ancestors,'absent':False,
                'allocated_upper_bound_bytes':stock['allocated_namespace_upper_bound_bytes']+extra,
                'stock_records':records,'alias_stock_inventory':stock,
                'directory_stream_allocation_upper_bound_bytes':extra,
                'directory_streams_queried':True,'directory_stream_enumeration':streams}



NATIVE_FAILURE_CODES = alias_stock.CODES | frozenset(('D_project_allocation:directory_stream_allocation_bound', 'D_project_allocation:directory_stream_count_bound', 'D_project_allocation:directory_stream_offset', 'D_project_allocation:directory_stream_output_UNKNOWN', 'D_project_allocation:directory_stream_shape_UNKNOWN', 'D_project_allocation:directory_stream_truncated', 'D_project_allocation:directory_stream_type_or_duplicate_UNKNOWN', 'USN_event_bound', 'USN_gap_rebaseline_required', 'USN_journal_replaced_rebaseline_required', 'USN_name_bound', 'USN_no_progress', 'USN_output_bound', 'USN_record_truncated', 'USN_version_or_length_unsupported', 'fixed_native_child_required', 'native_NTFS_required', 'native_absence_ancestor_identity_UNSUPPORTED', 'native_absence_conflict', 'native_allocation_unit_bound', 'native_allocation_unit_unknown', 'native_ancestor_reparse_or_not_directory', 'native_flat_directory_bound', 'native_journal_close_failed', 'native_journal_header', 'native_journal_ioctl_failed', 'native_journal_open_failed_no_elevation', 'native_journal_output_bound', 'native_journal_range', 'native_object_allocation_or_alias', 'native_object_NON_DIRECTORY_links_negative_UNKNOWN', 'native_object_NON_DIRECTORY_links_ZERO_UNQUALIFIED', 'native_object_NON_DIRECTORY_links_MULTIPLE_FORBIDDEN', 'native_object_info_shape_UNKNOWN', 'native_object_required_field_MISSING', 'native_object_directory_type_UNKNOWN', 'native_object_reparse_type_UNKNOWN', 'native_object_delete_pending_type_UNKNOWN', 'native_object_NON_DIRECTORY_links_type_UNKNOWN', 'native_object_DIRECTORY_reparse_FORBIDDEN', 'native_object_DIRECTORY_delete_pending_FORBIDDEN', 'native_object_DIRECTORY_allocation_type_UNKNOWN', 'native_object_DIRECTORY_allocation_negative_UNKNOWN', 'native_object_NON_DIRECTORY_reparse_FORBIDDEN', 'native_object_NON_DIRECTORY_delete_pending_FORBIDDEN', 'native_object_NON_DIRECTORY_allocation_type_UNKNOWN', 'native_object_NON_DIRECTORY_allocation_negative_UNKNOWN', 'native_page_child_unproven', 'native_page_deadline', 'native_page_operation', 'native_page_output_bound', 'native_page_path', 'native_page_request_bound', 'native_root_appeared_reconcile', 'native_root_moved_or_replaced', 'readonly_USN_V2_ancestor_identity_UNSUPPORTED', 'readonly_USN_V2_file_identity_UNSUPPORTED', 'readonly_native_directory_changed', 'readonly_native_directory_required', 'readonly_native_directory_stream_ACCESS_DENIED', 'readonly_native_directory_stream_BUFFER_INSUFFICIENT', 'readonly_native_directory_stream_BUFFER_MORE_DATA', 'readonly_native_directory_stream_INVALID_HANDLE', 'readonly_native_directory_stream_INVALID_PARAMETER', 'readonly_native_directory_stream_NOT_SUPPORTED', 'readonly_native_directory_stream_OTHER_NATIVE_ERROR', 'readonly_native_directory_stream_UNSUPPORTED', 'readonly_native_directory_stream_changed', 'readonly_native_final_source_changed', 'readonly_native_source_changed'))

OPERATIONS = frozenset(('head', 'changes', 'directory', 'verify_roots'))
CHILD_STAGES = frozenset(('CHILD_ENTRY', 'CHILD_CONTRACT', 'CHILD_NATIVE', 'CHILD_TERMINAL'))
FAILURE_SEAL = object()


class NativePageFailure(ValueError):
    def __init__(self, receipt):
        super().__init__('native_page_child_unproven')
        self.seal = FAILURE_SEAL
        self.receipt = receipt


def native_failure_projection(error):
    if type(error) is NativePageFailure and error.seal is FAILURE_SEAL:
        return dict(error.receipt)
    original = vars(error).get('_native_page_diagnostic_v7')
    if type(original) is tuple and len(original)==2 and original[0] is FAILURE_SEAL:
        return dict(original[1])
    return None


def safe_child_failure(stage, op, source_sha256, error):
    from qf_d_readonly_bootstrap import diagnostic_failure
    # Reuse the original bounded no-secret code matcher. It never formats args.
    value = diagnostic_failure('UNCLASSIFIED', error,
        allowed_codes=NATIVE_FAILURE_CODES, native_sample_attempted=stage == 'CHILD_NATIVE')['details']
    return {'schema': 'bounded_native_page_child_failure_v4',
        'stage': stage if stage in CHILD_STAGES else 'CHILD_ENTRY',
        'operation': op if op in OPERATIONS else 'UNAVAILABLE',
        'source_sha256': source_sha256,
        'predicate': value['failure_reason'],
        'exception_class': value['exception_class'], 'raw_error_exported': False}


class NativePages(OriginalPages):
    def __init__(self, temp, roots=()):
        super().__init__(temp)
        self.roots = tuple(roots)

    def call(self, op, **args):
        from qf_freqtrade_candidate_health import bounded_process
        from qf_d_readonly_bootstrap import read, strict_json
        source=Path(__file__).resolve();raw=read(source,128*1024);sha=hashlib.sha256(raw).hexdigest()
        payload=c.encoded({'op':op,**args});c.require(len(payload)<=32768,'native_page_request_bound')
        argv=[sys.executable,'-I','-B',str(source),'--readonly-native-page',sha,base64.b64encode(payload).decode('ascii')]
        env={'SystemRoot':os.environ['SystemRoot'],'TEMP':self.temp,'TMP':self.temp,'TMPDIR':self.temp}
        root_ordinal=None
        path=args.get('path')
        if op == 'directory' and type(path) is str:
            for index,root in enumerate(self.roots):
                if PureWindowsPath(path).is_relative_to(PureWindowsPath(root)):
                    root_ordinal=index;break
        receipt={'schema':'bounded_native_page_process_failure_v4',
            'operation':op if op in OPERATIONS else 'UNAVAILABLE',
            'root_ordinal':root_ordinal,'source_sha256':sha,
            'returncode':None,'timeout':None,'tree_exit_confirmed':None,
            'process_outcome':'UNAVAILABLE','child':None,'source_recheck':'UNOBSERVED',
            'raw_error_exported':False}
        try:
            result=bounded_process(argv,cwd=str(source.parent),env=env,timeout=8,capture_full=True,require_tree_exit=True)
        except Exception as error:
            result=vars(error).get('process_result')
            if type(result) is dict:
                for key in ('returncode','timeout','tree_exit_confirmed'):
                    v=result.get(key)
                    receipt[key]=v if type(v) is (int if key=='returncode' else bool) else None
            receipt['process_outcome']='RUNNER_EXCEPTION'
            # Retain the runner's primary exception object as the cause; only
            # the finite projection travels across Worker result custody.
            error._native_page_diagnostic_v7 = (FAILURE_SEAL, receipt)
            raise
        if type(result) is not dict:
            receipt['process_outcome']='RESULT_SHAPE_UNKNOWN'
            raise NativePageFailure(receipt)
        for key in ('returncode','timeout','tree_exit_confirmed'):
            v=result.get(key)
            receipt[key]=v if type(v) is (int if key=='returncode' else bool) else None
        if not (result['returncode']==0 and result['tree_exit_confirmed'] is True and result.get('timeout') is False):
            receipt['process_outcome']='TERMINAL_UNPROVEN'
            try:source_matches=hashlib.sha256(read(source,128*1024)).hexdigest()==sha
            except Exception:source_matches=None
            if source_matches is True:
                receipt['source_recheck']='MATCH'
                text=result.get('_stdout_full')
                if (receipt['returncode']==1 and receipt['tree_exit_confirmed'] is True and receipt['timeout'] is False
                    and type(text) is str and len(text.encode())<=4096):
                    try:child=strict_json(text.encode())
                    except (ValueError,TypeError,UnicodeError):child=None
                    if (type(child) is dict and set(child)=={'schema','stage','operation','source_sha256','predicate','exception_class','raw_error_exported'}
                        and child['schema']=='bounded_native_page_child_failure_v4'
                        and child['stage'] in CHILD_STAGES and child['operation']==op and child['source_sha256']==sha
                        and child['predicate'] in NATIVE_FAILURE_CODES|{'D_DIAGNOSTIC_UNCLASSIFIED_EXCEPTION'}
                        and child['exception_class'] in {'ValueError','ZoneInfoNotFoundError','FileNotFoundError','PermissionError','OSError','TimeoutError','KeyError','TypeError','ImportError','ModuleNotFoundError','JSONDecodeError','OTHER'}
                        and child['raw_error_exported'] is False):receipt['child']=child
            elif source_matches is False:receipt['source_recheck']='CHANGED'
            raise NativePageFailure(receipt)
        text=result['_stdout_full'];c.require(type(text) is str and len(text.encode())<=512*1024,'native_page_output_bound')
        value=json.loads(text);c.require(hashlib.sha256(read(source,128*1024)).hexdigest()==sha and
            value['producer_source_sha256']==sha,'readonly_native_source_changed')
        return value['page']


def child_main():
    from qf_d_readonly_bootstrap import read
    stage='CHILD_ENTRY';op='UNAVAILABLE';sha=None
    try:
        c.require(len(sys.argv)==4 and sys.argv[1]=='--readonly-native-page','fixed_native_child_required')
        source=Path(__file__).resolve();sha=hashlib.sha256(read(source,128*1024)).hexdigest()
        stage='CHILD_CONTRACT'
        c.require(sha==sys.argv[2],'readonly_native_source_changed')
        raw=base64.b64decode(sys.argv[3],validate=True);c.require(len(raw)<=32768,'native_page_request_bound')
        value=json.loads(raw);op=value.pop('op')
        c.require(op in OPERATIONS,'native_page_operation')
        stage='CHILD_NATIVE';result=getattr(Native(),op)(**value)
        stage='CHILD_TERMINAL'
        c.require(hashlib.sha256(read(source,128*1024)).hexdigest()==sha,'readonly_native_final_source_changed')
        raw=c.encoded({'page':result,'producer_source_sha256':sha});c.require(len(raw)<=512*1024,'native_page_output_bound')
        print(raw.decode('ascii'));return 0
    except Exception as error:
        print(c.encoded(safe_child_failure(stage,op,sha,error)).decode('ascii'))
        return 1


if __name__=='__main__':
    raise SystemExit(child_main())
