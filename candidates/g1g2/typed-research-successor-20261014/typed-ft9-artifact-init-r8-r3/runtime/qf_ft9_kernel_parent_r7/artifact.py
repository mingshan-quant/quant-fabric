"""Finite original-format artifact initialization under an occupied D window.

No atomic-download retries, stage replacement, cleanup or old-record overwrite.
The original complete readonly consumer remains the final semantic authority.
"""
from copy import deepcopy
from datetime import datetime,timezone
from io import BytesIO
from pathlib import Path,PurePosixPath,PureWindowsPath
import hashlib,json,math,ntpath,re,stat,time,zipfile
from urllib.parse import urlparse
from urllib.request import Request
from . import model

MAX_ZIP=8*1024*1024
MAX_EXPANDED=8*1024*1024
MAX_COMPONENT=2*1024*1024
MAX_COMPONENTS=4
MAX_SECONDS=45


def require(ok,code):
 if not ok:raise ValueError('FT9_artifact_init_r8:'+code)


def identity(params):
 return {k:deepcopy(params[k]) for k in ('candidate_id','strategy_artifact_sha256','strategy_contract_sha256',
  'execution_contract_sha256','pair','pairs','timeframe','timerange') if params.get(k) is not None}


def envelope(params,node):
 spec=params.get('research_input_artifact');require(type(spec) is dict and spec.get('source_mode')=='hub_prepared_offline','SPEC')
 require(type(spec.get('artifact_id')) is str and type(spec.get('artifact_version')) is str and re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{1,160}',spec['artifact_id']) is not None and
  re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{0,80}',spec.get('artifact_version','')) is not None,'IDENTITY')
 for key in ('bundle_sha256','manifest_sha256'):require(type(spec.get(key)) is str and re.fullmatch('[0-9a-f]{64}',spec[key]) is not None,'HASH')
 ident=identity(params);require(ident.get('candidate_id') and spec.get('research_identity')==ident,'RESEARCH_IDENTITY')
 require(not spec.get('research_identity_sha256') or spec['research_identity_sha256']==model.digest(ident),'RESEARCH_IDENTITY_HASH')
 return deepcopy(spec),ident


def url_allowed(url,base):
 a=urlparse(url);b=urlparse(base)
 return bool(a.scheme==b.scheme=='https' and a.hostname and a.hostname.lower()==(b.hostname or '').lower()
  and (a.port or 443)==(b.port or 443) and not(a.username or a.password or a.query or a.fragment)
  and re.fullmatch('/api/research-artifact/qf_research_artifact_[A-Za-z0-9][A-Za-z0-9_.-]{1,180}\\.(zip|json)',a.path))


def fetch(client,url,pin,limit,deadline,prepared,custody,token):
 require(type(url) is str and url_allowed(url,client.base_url) and client.ca_file and client.ssl_context is not None,'PINNED_HUB_URL')
 prepared.window.budget_check();require(custody.current(token),'TRANSPORT_CHANGED')
 parts=[];amount=0
 request=Request(url,headers={'Authorization':'Bearer '+client.token},method='GET')
 with client.open(request,timeout=15) as response:
  require(response.status==200 and response.geturl()==url,'HTTP_OR_REDIRECT')
  while True:
   require(time.monotonic()<deadline,'TIME_BOUND');prepared.window.budget_check()
   raw=response.read(min(32768,limit+1-amount))
   amount+=len(raw);require(amount<=limit,'DOWNLOAD_BOUND')
   if not raw:break
   parts.append(raw);require(custody.current(token),'TRANSPORT_CHANGED')
 require(time.monotonic()<deadline,'TIME_BOUND')
 raw=b''.join(parts);require(raw and model.sha(raw)==pin,'DOWNLOAD_HASH')
 return raw


def schema_preflight(manifest,params,spec):
 """Finite original manifest requirements before effects; final reader retained."""
 require(type(manifest.get('source_provenance')) is str and manifest['source_provenance'].strip(),'SOURCE_PROVENANCE')
 acquisition=manifest.get('acquisition');require(type(acquisition) is dict and
  acquisition.get('method')=='hub_prepared_from_retained_archive' and acquisition.get('network_fetch_during_packaging') is False,'ACQUISITION')
 try:at=datetime.fromisoformat(str(acquisition.get('acquired_at_utc') or '').replace('Z','+00:00'))
 except (ValueError,TypeError):require(False,'ACQUISITION_TIME')
 require(at.tzinfo is not None,'ACQUISITION_TIME')
 require(manifest.get('semantic_separation')=={
  'file_integrity':'transport/member hashes','data_completeness':'consumer continuity or declared exclusion semantics',
  'time_semantic_validity':'UTC boundaries and declared cadence/event semantics','research_identity_validity':'task-bound identity hash',
  'economic_evidence':'not_proven_by_artifact'},'SEMANTIC_SEPARATION')
 semantics=manifest.get('time_semantics');require(type(semantics) is dict and semantics.get('timezone')=='UTC' and
  semantics.get('boundary')=='start_inclusive_end_exclusive_utc_v1','TIME_SEMANTICS')
 require(all(type(manifest.get(k)) is str and manifest[k] for k in ('completeness_policy','duplicate_policy','missing_data_policy')) and
  manifest.get('fill_policy')=='forbidden','DATA_POLICIES')
 required=params.get('required_components') or spec.get('required_components') or []
 if type(required) is str:required=[required]
 require(type(required) is list and all(type(v) is str for v in required),'REQUIRED_COMPONENTS')
 aliases={'funding_rate':'funding','funding':'funding','mark_price':'mark','mark':'mark','ohlcv':'ohlcv'}
 required={aliases.get(v.lower(),v.lower()) for v in required if v};require(required,'REQUIRED_COMPONENTS')
 return required


def unpack(raw,manifest_raw,spec,params,node):
 require(type(raw) is bytes and 0<len(raw)<=MAX_ZIP and model.sha(raw)==spec['bundle_sha256'],'ZIP_HASH_OR_BOUND')
 require(0<len(manifest_raw)<=1048576 and model.sha(manifest_raw)==spec['manifest_sha256'],'MANIFEST_HASH_OR_BOUND')
 manifest=model.decode(manifest_raw,1048576);ident=identity(params)
 require(manifest.get('schema_version')=='quant_fabric_research_input_artifact_v1' and
  manifest.get('artifact_id')==spec['artifact_id'] and str(manifest.get('artifact_version'))==spec['artifact_version'] and
  manifest.get('research_identity')==ident and manifest.get('source_mode')=='hub_prepared_offline' and
  manifest.get('producer_node')=='cloud-hub-01' and node in (manifest.get('consumer_nodes') or []) and
  manifest.get('source_identity')=='hub_retained_research_archive','MANIFEST_IDENTITY')
 required=schema_preflight(manifest,params,spec)
 components=manifest.get('components');require(type(components) is list and 1<=len(components)<=MAX_COMPONENTS,'COMPONENT_BOUND')
 paths={};fold=set();kinds=set()
 for item in components:
  require(type(item) is dict and type(item.get('artifact_path')) is str,'COMPONENT')
  name=item['artifact_path'];canonical=PurePosixPath(name).as_posix();parts=PurePosixPath(name).parts
  require(name==canonical,'PATH_NOT_CANONICAL')
  require(not any(ntpath.isreserved(v) if hasattr(ntpath,'isreserved') else PureWindowsPath(v).is_reserved() for v in parts),'PATH_RESERVED')
  require(len(parts)==3 and parts[:2]==('data','futures') and
   re.fullmatch('[A-Za-z0-9][A-Za-z0-9_.-]{1,120}\\.json',parts[2]) and canonical.casefold() not in fold,'PATH_OR_ALIAS')
  require(item.get('artifact_type')=='freqtrade_json_rows_v1' and type(item.get('sha256')) is str and
   re.fullmatch('[0-9a-f]{64}',item['sha256']) is not None,'COMPONENT_HASH')
  kind=item.get('component') or item.get('kind');require(type(kind) is str and kind and kind.lower() not in kinds,'COMPONENT_KIND')
  kinds.add(kind.lower())
  require(type(item.get('row_count')) is int and item['row_count']>0 and type(item.get('expected_cadence_ms')) is int and item['expected_cadence_ms']>0,'COMPONENT_SHAPE')
  pairs=params.get('data_pairs') or params.get('pairs') or [params.get('pair')]
  if type(pairs) is str:pairs=[pairs]
  require(item.get('pair') in pairs and item.get('timeframe')==params.get('timeframe'),'COMPONENT_TASK')
  coverage=item.get('coverage');require(type(coverage) is dict and type(coverage.get('start_inclusive_ms')) is int and
   type(coverage.get('end_exclusive_ms')) is int and coverage['start_inclusive_ms']<coverage['end_exclusive_ms'] and
   item.get('data_completeness') in ('complete','partial','excluded_buckets_declared'),'COVERAGE_SEMANTICS')
  paths[name]=item;fold.add(canonical.casefold())
 require(required.issubset(kinds),'REQUIRED_COMPONENTS')
 result=[];total=0;rows=0
 with zipfile.ZipFile(BytesIO(raw),'r') as archive:
  infos=archive.infolist();require(len(infos)==len(paths)+1 and len({i.filename for i in infos})==len(infos),'ZIP_INDEX')
  require({i.filename for i in infos}==set(paths)|{'manifest.json'},'ZIP_MEMBERS')
  for info in infos:
   mode=(info.external_attr>>16)&0xffff
   require(not info.is_dir() and not info.flag_bits&1 and not stat.S_ISLNK(mode) and
    (not stat.S_IFMT(mode) or stat.S_ISREG(mode)),'ZIP_OBJECT')
   limit=1048576 if info.filename=='manifest.json' else MAX_COMPONENT
   require(0<info.file_size<=limit and 0<info.compress_size and info.file_size<=200*info.compress_size,'ZIP_SIZE_OR_RATIO')
   total+=info.file_size;require(total<=MAX_EXPANDED,'EXPANDED_BOUND')
   with archive.open(info,'r') as stream:data=stream.read(limit+1)
   require(len(data)==info.file_size,'ZIP_READ')
   if info.filename=='manifest.json':require(data==manifest_raw,'ZIP_MANIFEST');continue
   require(model.sha(data)==paths[info.filename]['sha256'],'MEMBER_HASH')
   value=json.loads(data,object_pairs_hook=model.strict,parse_constant=lambda _:require(False,'DATA_NONFINITE'))
   require(type(value) is list and len(value)==paths[info.filename].get('row_count'),'ROW_COUNT')
   rows+=len(value);require(rows<=65536,'ROW_BOUND')
   for row in value:
    require(type(row) is list and 6<=len(row)<=12 and all(type(v) is int and v.bit_length()<=4096 or
     type(v) is float and math.isfinite(v) for v in row),'ROW_SCALAR')
   for row in value:
    try:compatible=all(math.isfinite(float(v)) for v in row[1:6])
    except (OverflowError,ValueError,TypeError):compatible=False
    require(compatible,'ORIGINAL_ROW_FLOAT_BOUND')
   timestamps=[int(row[0]) for row in value]
   require(all(t>0 for t in timestamps) and all(a<b for a,b in zip(timestamps,timestamps[1:])),'ROW_TIME_ORDER')
   item=paths[info.filename];coverage=item['coverage']
   require(timestamps and item.get('first_timestamp_ms')==timestamps[0] and item.get('last_timestamp_ms')==timestamps[-1] and
    all(coverage['start_inclusive_ms']<=t<coverage['end_exclusive_ms'] for t in timestamps),'ROW_COVERAGE')
   result.append((info.filename,data))
 return manifest,result


def materialize(prepared,cache):
 from qf_typed_resource_heartbeat_r1 import custody
 from . import preparation
 params=prepared.task['params'];spec,ident=envelope(params,prepared.worker.node_id)
 # Original workspace naming/path budget is source-checked, never caller path.
 cache.actual_functions(prepared.worker)
 workspace=dict(schema_version='research_input_artifact_materialization_v2',task_id=prepared.task['task_id'],
  consumer_node=prepared.worker.node_id,artifact_id=spec['artifact_id'],artifact_version=spec['artifact_version'],
  bundle_sha256=spec['bundle_sha256'],manifest_sha256=spec['manifest_sha256'],research_identity_sha256=model.digest(ident))
 root,final,unused_stage=prepared.worker._research_artifact_compact_workspace(workspace)
 if final.exists():return cache.existing_artifact(prepared.worker,prepared.io,prepared.task['task_id'],params)
 require(Path(root)==Path(prepared.io.active_path('artifact')),'ORIGINAL_SLOT')
 token=None;c=custody();started=time.monotonic();failure=None
 try:
  token=c.begin(prepared.worker);deadline=started+MAX_SECONDS
  manifest_raw=fetch(token.client,spec['manifest_url'],spec['manifest_sha256'],1048576,deadline,prepared,c,token)
  bundle=fetch(token.client,spec['bundle_url'],spec['bundle_sha256'],MAX_ZIP,deadline,prepared,c,token)
  manifest,members=unpack(bundle,manifest_raw,spec,params,prepared.worker.node_id)
  require(time.monotonic()<deadline and c.current(token),'TIME_OR_TRANSPORT')
  # Plan declares12files: max7 artifact leaves plus strategy/bundle/capsule3.
  require(prepared.window.plan['max_created_files']>=12,'FINITE_FILE_PLAN')
  for directory in (root,final,final/'data',final/'data/futures'):prepared.window.mkdir(directory)
  writes=[]
  for name,data in [('transport.zip',bundle),('manifest.json',manifest_raw)]+members:
   require(c.current(token),'TRANSPORT_CHANGED');prepared.window.budget_check()
   writes.append(preparation.write_new(prepared,final/name,data,artifact_payload=True))
   require(time.monotonic()<deadline,'TIME_BOUND')
  marker=dict(workspace,materialized_at=datetime.now(timezone.utc).isoformat())
  writes.append(preparation.write_new(prepared,final/'.materialization.json',model.encoded(marker)))
  require(c.current(token),'TRANSPORT_CHANGED')
 except BaseException as error:failure=error
 finally:
  if token is not None:
   try:c.close(token)
   except BaseException as error:
    if failure is None:failure=error
 if failure is not None:raise failure
 # All original semantics and terminal sources/lease/day checks execute before
 # engine launch. Partial files/failed semantic checks retain occupied intent.
 result=cache.existing_artifact(prepared.worker,prepared.io,prepared.task['task_id'],params)
 return dict(result,initialization=dict(schema='FT9_original_artifact_finite_initialization_r8',writes=writes,
  marker_written_last=True,no_cleanup=True,no_rename=True,refund=False,automatic_retry=False,
  complete_original_readonly_validation=True))
