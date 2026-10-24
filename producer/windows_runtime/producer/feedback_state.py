"""Bounded per-result feedback journal; no scheduler/database/network.

Root control and EVERY journal read/write keep the same524288B boundary.
Reserved record allowances include future intent/result growth; total allowance
is frozen4MiB including root-control allowance and exact legacy preimage.
"""
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import stat

LAYOUT='QF_FEEDBACK_RECORDS_V1'
MAX_RECORD=524288
MAX_TOTAL=4*1024*1024
MAX_RECORDS=1024
DISPOSITION_HEADROOM=8192
FIRST_META_KEY='__metadata_first_full_get__'
FIRST_META_RESERVE=4096
MAPS=('receptions','successor_followups','result_events','rejected_results')
META=('cursor_by_run','cursor_semantics','transport','first_full_get',
      'legacy_pending_migration','rejection_identity_version','rejection_identity_index',
      'rejection_migration_unresolved')


def _bytes(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n'


def _hash(raw):return hashlib.sha256(raw).hexdigest()


def _read(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>MAX_RECORD:
        raise ValueError('feedback_record_read_boundary')
    return json.loads(path.read_bytes())


def _folder(root):
    folder=Path(root)/'state/feedback_records_v1'
    if folder.is_symlink():raise ValueError('feedback_record_directory')
    return folder


def _filename(key):return 'key-'+_hash(key.encode())+'.json'


def _scan(root,errors=None):
    folder=_folder(root)
    if not folder.exists():return {}
    files=list(folder.glob('key-*.json'))
    if len(files)>MAX_RECORDS:raise ValueError('feedback_record_count_boundary')
    fixed=MAX_RECORD+sum(p.stat().st_size for p in folder.glob('legacy-*.json'))
    reserved=fixed;records={}
    for path in files:
        try:
            record=_read(path);key=record.get('result_key')
            if (type(key) is not str or path.name!=_filename(key) or type(record.get('schema_version')) is not int or record.get('schema_version')!=1
                    or type(record.get('reserved_bytes')) is not int
                    or not len(_bytes(record))<=record['reserved_bytes']<=MAX_RECORD):
                raise ValueError('feedback_record_identity_or_reservation')
        except (ValueError,OSError,AttributeError) as exc:
            if errors is None:raise
            errors.append({'file':path.name,'reason':type(exc).__name__});continue
        reserved+=record['reserved_bytes']
        if reserved>MAX_TOTAL:raise ValueError('feedback_record_total_read_boundary')
        records[key]=record
    return records


def load(root,control=None):
    """Compatible read facade: original pending/maps/keys are restored in memory.

    No archive constructor/writes on a read. The large virtual view is NEVER
    written as one control object; only the original bounded records are saved.
    """
    root=Path(root);control=_read(root/'state/feedback_consumed.json') if control is None else control
    if type(control) is not dict or control.get('feedback_layout')!=LAYOUT:return control
    ref=control.get('legacy_root_ref',{})
    path=_folder(root)/ref.get('filename','INVALID')
    if path.name!='legacy-'+ref.get('sha256','')+'.json':raise ValueError('feedback_legacy_ref')
    if path.is_symlink() or not path.is_file() or path.stat().st_size!=ref.get('bytes') or path.stat().st_size>MAX_RECORD:
        raise ValueError('feedback_legacy_read_boundary')
    raw=path.read_bytes()
    if _hash(raw)!=ref['sha256']:raise ValueError('feedback_legacy_hash')
    state=json.loads(raw)
    for name in MAPS:state[name]={}
    state.update(control.get('metadata',{}))
    if control.get('pending_cleared') is True:state.pop('pending_result',None)
    plans={}
    errors=[]
    for key,record in _scan(root,errors).items():
        if key==FIRST_META_KEY:
            state.update(record.get('metadata_overlay',{}))
            continue
        for name in MAPS:
            if record.get(name) is not None:state[name][key]=record[name]
        if record.get('ack_plan') is not None:plans[key]=record['ack_plan']
    state['_feedback_ack_plans']=plans
    state['_feedback_record_errors']=errors
    return state


class Store:
    def __init__(self,root):
        self.root=Path(root);self.path=self.root/'state/feedback_consumed.json';self.folder=_folder(root)
        self.folder.mkdir(parents=True,exist_ok=True)
        # Called by consume under the ORIGINAL process/file lock. Only known
        # unpublished atomic-write temporaries in this private folder qualify;
        # authoritative key/legacy files and unknown objects are never removed.
        for temporary in self.folder.iterdir():
            if re.fullmatch(r'\.core-(?:freeze-)?[A-Za-z0-9_-]{8}',temporary.name):
                info=temporary.lstat()
                if (stat.S_ISREG(info.st_mode) and info.st_nlink==1
                        and info.st_uid==self.folder.stat().st_uid and not info.st_mode&0o077):
                    temporary.unlink()
        self.control=_read(self.path) if self.path.exists() else {'consumed':[]}
        if self.control.get('feedback_layout')!=LAYOUT:self._migrate()
        self.original=_read(self.folder/self.control['legacy_root_ref']['filename'])

    def _migrate(self):
        import supply_core as S
        old=self.control
        raw=self.path.read_bytes() if self.path.exists() else _bytes(old)
        if len(raw)>MAX_RECORD:raise ValueError('feedback_legacy_read_boundary')
        digest=_hash(raw);filename='legacy-'+digest+'.json'
        keys=set().union(*(old.get(name,{}) for name in MAPS))
        proposed={key:self._payload(old,key) for key in keys}
        for record in proposed.values():record['reserved_bytes']=self._allowance(record)
        if FIRST_META_KEY in proposed:raise ValueError('feedback_reserved_key_conflict')
        proposed[FIRST_META_KEY]={'schema_version':1,'result_key':FIRST_META_KEY,'ack_plan':None,
            **{name:None for name in MAPS},'reserved_bytes':FIRST_META_RESERVE,
            'metadata_overlay':({'first_full_get':old['first_full_get']} if 'first_full_get' in old else {})}
        existing=_scan(self.root)
        for key,record in proposed.items():
            if key in existing:
                record['reserved_bytes']=existing[key]['reserved_bytes']
                if record!=existing[key]:raise ValueError('feedback_record_migration_conflict')
        all_records={**existing,**proposed}
        legacy_bytes=sum(p.stat().st_size for p in self.folder.glob('legacy-*.json'))
        if not (self.folder/filename).exists():legacy_bytes+=len(raw)
        if (len(all_records)>MAX_RECORDS or MAX_RECORD+legacy_bytes+sum(r['reserved_bytes'] for r in all_records.values())>MAX_TOTAL):
            raise ValueError('feedback_record_migration_capacity')
        # Exact original, once. No old control/maps are erased before ALL keyed
        # records exist and a small root pointer commits this layout.
        S.exclusive(self.folder/filename,raw)
        for key,record in proposed.items():
            target=self.folder/_filename(key)
            if target.exists():
                existing=_read(target)
                record['reserved_bytes']=existing['reserved_bytes']
                if existing!=record:raise ValueError('feedback_record_migration_conflict')
            if not target.exists():S.atomic(target,record)
        control={'feedback_layout':LAYOUT,'legacy_root_ref':{'filename':filename,'sha256':digest,'bytes':len(raw)},
                 'metadata':{k:old[k] for k in META if k in old},'pending_cleared':'pending_result' not in old,
                 'limits':{'root_and_single_record':MAX_RECORD,'total_reserved':MAX_TOTAL,
                           'records':MAX_RECORDS,'disposition_headroom':DISPOSITION_HEADROOM}}
        S.atomic(self.path,control);self.control=control

    @staticmethod
    def _payload(state,key):
        return {'schema_version':1,'result_key':key,'ack_plan':None,
                **{name:copy.deepcopy(state.get(name,{}).get(key)) for name in MAPS}}

    @staticmethod
    def _allowance(record):
        row=(record.get('receptions') or (record.get('ack_plan') or {}).get('record') or {}).get('event',record.get('result_events') or {})
        parent=(record.get('successor_followups') or {}).get('parent',{})
        identity={k:row.get(k) for k in ('event_id','run_id','package_sha256','trade_id','sequence')}
        reserve=len(_bytes(record))+DISPOSITION_HEADROOM+4*len(_bytes(parent or identity))
        if reserve>MAX_RECORD:raise ValueError('feedback_record_single_capacity')
        return reserve

    def record(self,key):
        path=self.folder/_filename(key)
        return _read(path) if path.exists() else None

    def _write(self,key,record,*,new=False):
        import supply_core as S
        old=self.record(key)
        if old is not None:
            record['reserved_bytes']=old['reserved_bytes']
        else:
            record['reserved_bytes']=self._allowance(record)
            records=_scan(self.root)
            if (len(records)>=MAX_RECORDS or MAX_RECORD+sum(p.stat().st_size for p in self.folder.glob('legacy-*.json'))
                    +sum(r['reserved_bytes'] for r in records.values())+record['reserved_bytes']>MAX_TOTAL):
                raise ValueError('feedback_record_total_capacity')
        if len(_bytes(record))>record['reserved_bytes'] or len(_bytes(record))>MAX_RECORD:
            raise ValueError('feedback_record_reserved_capacity')
        if old!=record:S.atomic(self.folder/_filename(key),record)

    def prepare_ack(self,key,plan):
        record=self.record(key)
        if record is not None and (record.get('receptions') is not None or record.get('ack_plan') is not None):
            return record.get('ack_plan')
        record=record or {'schema_version':1,'result_key':key,**{n:None for n in MAPS}}
        record['ack_plan']=copy.deepcopy(plan)
        self._write(key,record,new=True)
        return record['ack_plan']

    def commit_key(self,state,key):
        record=self._payload(state,key)
        prior=self.record(key)
        # The ACK plan is cleared only with the durable complete reception.
        if not any(record.get(name) is not None for name in MAPS) and prior:
            record['ack_plan']=prior.get('ack_plan')
        self._write(key,record)

    def restore_key(self,state,key):
        record=self.record(key)
        for name in MAPS:
            if record and record.get(name) is not None:state.setdefault(name,{})[key]=copy.deepcopy(record[name])
            else:state.setdefault(name,{}).pop(key,None)

    def commit_metadata(self,state):
        import supply_core as S
        before=_read(self.path)
        control=copy.deepcopy(before)
        if 'first_full_get' in state:
            first=self.record(FIRST_META_KEY)
            desired={**first,'metadata_overlay':{'first_full_get':copy.deepcopy(state['first_full_get'])}}
            if desired!=first:self._write(FIRST_META_KEY,desired)
        original=self.original
        control['metadata']={k:v for k,v in state.items()
            if k not in MAPS and k!='pending_result' and not k.startswith('_feedback_')
            and (k in META or k not in original or v!=original[k])}
        if 'pending_result' in state and state['pending_result']!=original.get('pending_result'):
            control['metadata']['pending_result']=state['pending_result']
        control['pending_cleared']='pending_result' not in state
        # Root storage was fully reserved up front; existing dispositions never
        # compete with newly admitted keys for root/record update capacity.
        if control!=before:S.atomic(self.path,control)
        self.control=copy.deepcopy(control)

    def commit_all(self,state):
        for key in set().union(*(state.get(name,{}) for name in MAPS)):self.commit_key(state,key)
        self.commit_metadata(state)

    def usage(self):
        records=_scan(self.root)
        return {'records':len(records),'reserved_bytes':MAX_RECORD+sum(p.stat().st_size for p in self.folder.glob('legacy-*.json'))
                +sum(r['reserved_bytes'] for r in records.values()),'total_limit':MAX_TOTAL,
                'root_bytes':self.path.stat().st_size}
