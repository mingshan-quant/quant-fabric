"""Pure thin measurement on a caller-owned, fixed private readonly connection.

No DB opening, filesystem writes, parent driver, service, or arbitrary path API.
Main's existing capped/namespace caller must bind R3 inputs read-only first.
"""
import hashlib,json,sqlite3,time
from pathlib import Path

R3=Path('/root/qf-r19-owned-v2-modulefacts-forward-20261021-r1/r40-hermes-maintenance/r44-stream-raw-image-ctime-qualification-r3/recovery')
PRIVATE_INPUTS=tuple(R3/('database-'+str(i)+'.sqlite3') for i in range(3))
MAX_ROW=8*1024**2;MAX_ENCODED=16*1024**2
FAST_LENGTH_CLASS=None  # Main binds only the separately pinned FastLength class.

def need(ok,why):
    if not ok:raise ValueError(why)

def measure_connection(source,typed,index,seconds=1800):
    """Dedicated connection only; all progress-handler state is removed at exit."""
    need(type(index)is int and 0<=index<3,'FIXED_PRIVATE_INDEX')
    need(FAST_LENGTH_CLASS is not None,'FAST_CODEC_NOT_BOUND')
    need(type(seconds)is int and 1<=seconds<=1800,'FINITE_TYPED_MEASURE_DEADLINE')
    databases=source.execute('PRAGMA database_list').fetchall()
    need(len(databases)==1 and databases[0][1]=='main' and
         Path(databases[0][2])==PRIVATE_INPUTS[index],'FIXED_R3_PRIVATE_CONNECTION_ONLY')
    need(source.execute('PRAGMA query_only').fetchone()[0]==1,'PRIVATE_QUERY_ONLY_REQUIRED')
    need(hasattr(source,'setlimit'),'SQLITE_LENGTH_LIMIT_REQUIRED')
    source.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,MAX_ROW)
    source.execute('PRAGMA cache_size=-2048');source.execute('PRAGMA mmap_size=0')
    deadline=time.monotonic()+seconds
    def tick():need(time.monotonic()<=deadline,'TYPED_MEASURE_DEADLINE')
    def interrupted():return int(time.monotonic()>deadline)
    source.set_progress_handler(interrupted,1000)
    try:
        source.execute('BEGIN')
        schema=[];schema_bytes=2
        for row in source.execute('SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name,tbl_name'):
            tick();value=dict(zip(('type','name','tbl_name','sql'),row))
            predicted=2+3+sum(typed.string_length(k)+1+(4 if v is None else typed.string_length(v)) for k,v in value.items())
            schema_bytes+=predicted+(1 if schema else 0)
            need(len(schema)<1024 and schema_bytes<=262144,'ORIGINAL_TYPED_SCHEMA_BOUND')
            schema.append(value)
        canonical_schema=typed.canonical(schema)
        need(len(canonical_schema)<=262144,'ORIGINAL_TYPED_SCHEMA_BOUND')
        version=source.execute('PRAGMA user_version').fetchone()[0]
        pages=source.execute('PRAGMA page_count').fetchone()[0]
        page_size=source.execute('PRAGMA page_size').fetchone()[0]
        fast=FAST_LENGTH_CLASS(typed)
        output=len(b'{"row_order":'+typed.canonical(typed.ROW_ORDER)+b',"schema":'+canonical_schema+
                   b',"snapshot_encoding":'+typed.canonical(typed.ENCODING)+b',"tables":{')
        tables={};largest_work=0;max_encoded=0;total_rows=0
        for name in sorted(r['name'] for r in schema if r['type']=='table'):
            tick();cur=source.execute('SELECT * FROM '+typed.quote(name));columns=[v[0] for v in cur.description]
            need(len(columns)<=2048,'ORIGINAL_TYPED_COLUMN_BOUND')
            fixed=fast.columns_fixed_bytes(columns)
            count=0;payload=0;max_row=0
            for row in cur:
                tick()
                encoded=fast.row_length(fixed,row)
                need(encoded<=MAX_ENCODED,'ORIGINAL_TYPED_ENCODED_ROW_BOUND')
                payload+=encoded;count+=1;max_row=max(max_row,encoded)
                row=None  # release the old decoded row before fetching another
            row=None
            output+=(1 if tables else 0)+len(typed.canonical(name)+b':{"columns":'+typed.canonical(columns)+b',"rows":[')
            output+=payload+max(0,count-1)+len(b']}')
            # A finite conservative starting cap from measured payload/count,
            # not a proof of exact SQLite B-tree occupancy; original max_page_count
            # stays authoritative and any cap refusal remains an actual failure.
            work=((2*payload+512*count+64*1024**2+4095)//4096)*4096
            largest_work=max(largest_work,work);max_encoded=max(max_encoded,max_row);total_rows+=count
            tables[name]={'rows':count,'encoded_payload_bytes':payload,'max_encoded_row_bytes':max_row}
        output+=len(b'},"user_version":'+typed.canonical(version)+b'}\n')
        need(0<output<=64*1024**3 and 0<largest_work<=64*1024**3,'ORIGINAL_TYPED_DISK_CEILING')
        result={'schema':'r44-fixed-private-typed-measure/1','index':index,'source':str(PRIVATE_INPUTS[index]),
            'snapshot_encoding':typed.ENCODING,'row_order':typed.ROW_ORDER,'schema_sha256':hashlib.sha256(canonical_schema).hexdigest(),
            'exact_output_bytes':output,'measured_rows':total_rows,'max_encoded_row_bytes':max_encoded,'tables':tables,'user_version':version,
            'work_initial_cap_bytes':largest_work,'work_cap_exact':False,'page_count':pages,'page_size':page_size,
            'private_restore_initial_cap_bytes':pages*page_size+(pages*page_size+1)//2+1024**2,
            'source_max_row_bytes_limit':MAX_ROW,'encoded_row_bytes_limit':MAX_ENCODED,
            'production_quiescent':False,'resource_qualified':False}
        need(len(json.dumps(result,sort_keys=True).encode())<=50000,'MEASURE_RECEIPT_BOUND')
        return result
    finally:
        source.set_progress_handler(None,0);source.rollback()

def plans_from_measurements(measurements,seconds=1800):
    need(type(measurements)is list and len(measurements)==3 and {v.get('index') for v in measurements}=={0,1,2},'THREE_MEASUREMENTS_REQUIRED')
    need(type(seconds)is int and 1<=seconds<=1800,'FINITE_TYPED_DEADLINE')
    plans=[]
    for value in sorted(measurements,key=lambda v:v['index']):
        output=value['exact_output_bytes'];work=value['work_initial_cap_bytes']
        need(type(output)is int and 0<output<=64*1024**3 and type(work)is int and 0<work<=64*1024**3,'ORIGINAL_TYPED_DISK_CEILING')
        plans.append({'schema_version':1,'max_row_bytes':MAX_ROW,'max_encoded_row_bytes':MAX_ENCODED,
            'max_output_bytes':output,'max_work_bytes':work,'deadline_seconds':seconds,'free_reserve_bytes':2*1024**3})
    total_output=sum(v['exact_output_bytes'] for v in measurements)
    restore=sum(v['private_restore_initial_cap_bytes'] for v in measurements)
    work=max(v['work_initial_cap_bytes'] for v in measurements)
    return {'typed_per_database':plans,'one_export_bytes':total_output,'two_export_bytes':2*total_output,
        'private_binary_restore_cap_bytes':restore,'sequential_max_work_cap_bytes':work,
        'required_free_bytes_before_all_stages':2*total_output+restore+work+2*1024**3,
        'work_cap_exact':False,'automatic_disk_permission':False,'production_quiescent':False}
