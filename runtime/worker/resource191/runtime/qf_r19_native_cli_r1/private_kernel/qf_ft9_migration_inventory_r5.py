"""Finite, stable read-only directory observation for original funding migration.

The numeric timeframe table is plain planning input, NOT authority or loaded
ccxt qualification. No-mutation observation never authorizes constructor/start.
Original migrate_data is retained by the entry and must run under native guard.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import time

MAX_ENTRIES=256
MAX_SECONDS=2.0
OHLCV_REGEX=re.compile(r'^([\w-]+)\-(\d+[a-zA-Z]{1,2})\-?([a-zA-Z_]*)?(?=\.)')
CANDLE_TYPES=frozenset(('spot','futures','mark','index','premiumIndex','funding_rate','open_interest'))

def need(ok,code):
 if not ok:raise ValueError('FT9_migration_inventory_r5:'+code)

def shape(s):
 return (s.st_dev,s.st_ino,s.st_mode,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_nlink)

def classification(names,mode,funding_timeframe,seconds):
 need(mode in ('spot','futures') and type(mode) is str,'trading_mode')
 need(type(names) is list and len(names)<=MAX_ENTRIES and len(set(names))==len(names),'finite_unique_names')
 need(all(type(n) is str and 0<len(n)<=256 and '/' not in n and '\\' not in n for n in names),'filename_shape')
 if mode=='spot':
  return {'stage':'ORIGINAL_SPOT_EARLY_RETURN','candidate_ordinals':[],'comparison_complete':True,'writes_required':False,'execution_eligible':False}
 need(type(funding_timeframe) is str and re.fullmatch(r'[0-9]{1,6}[a-zA-Z]{1,2}',funding_timeframe),'funding_timeframe')
 need(type(seconds) is dict and len(seconds)<=MAX_ENTRIES+1 and all(type(k) is str and type(v) is int and 0<v<=10**10 for k,v in seconds.items()),'finite_numeric_seconds')
 need(funding_timeframe in seconds,'funding_seconds_missing')
 candidates=[];funding_count=0
 for ordinal,name in enumerate(names):
  # Match original *.json glob under the current platform's case semantics.
  suffix=name.lower() if os.name=='nt' else name
  if not suffix.endswith('.json'):continue
  match=OHLCV_REGEX.search(name)
  if not match:continue
  timeframe=re.sub('1mo','1M',match[2],flags=re.IGNORECASE)
  candle=match[3] or 'spot'
  need(candle in CANDLE_TYPES,'original_CandleType_would_reject')
  if candle!='funding_rate':continue
  funding_count+=1
  if timeframe!=funding_timeframe:
   need(timeframe in seconds,'source_timeframe_seconds_missing')
   if seconds[timeframe]<seconds[funding_timeframe]:candidates.append(ordinal)
 return {'stage':'MIGRATION_CANDIDATES' if candidates else 'ORIGINAL_SELECTED_SET_EMPTY',
         'candidate_ordinals':candidates,'funding_files_observed':funding_count,
         'comparison_complete':True,'writes_required':None if candidates else False,
         'timeframe_table_authority':'PLAIN_INPUT_NOT_SOURCE_QUALIFICATION',
         'execution_eligible':False}

def physical(path, directory=False):
 need(path.is_absolute() and path.resolve(strict=True)==path,'physical_path')
 for part in (path,*path.parents):
  s=part.lstat()
  need(not stat.S_ISLNK(s.st_mode) and not getattr(s,'st_file_attributes',0)&0x400,'path_reparse')
 before=path.lstat()
 need(stat.S_ISDIR(before.st_mode) if directory else stat.S_ISREG(before.st_mode),'object_type')
 if not directory:need(before.st_nlink==1,'data_file_alias')
 return shape(before)

def observe(datadir,mode,funding_timeframe,seconds):
 """Acquire an actual finite listing; missing/partial/racing inventory refuses.

 No file contents or arbitrary path/error text appear in the public projection.
 All entries are counted, including entries outside original *.json matching.
 Directory identity and every matching file identity are re-read at completion.
 This is a read observation; it neither locks future namespace changes nor
 substitutes for the native process/descriptor boundary required by the entry.
 """
 need(mode in ('spot','futures') and type(mode) is str,'trading_mode')
 if mode=='spot':return {'schema':'FT9_funding_migration_observation_r5',**classification([],mode,None,{}),'directory_read':False,'native_readonly_proven':False}
 path=Path(datadir)/'futures';before=physical(path,True);started=time.monotonic()
 names=[];files=[]
 with os.scandir(path) as entries:
  for entry in entries:
   need(time.monotonic()-started<=MAX_SECONDS,'inventory_time_bound')
   need(len(names)<MAX_ENTRIES,'inventory_entry_bound')
   need(0<len(entry.name)<=256,'filename_bound')
   names.append(entry.name)
   suffix=entry.name.lower() if os.name=='nt' else entry.name
   if suffix.endswith('.json'):files.append((path/entry.name,physical(path/entry.name)))
 need(time.monotonic()-started<=MAX_SECONDS,'inventory_time_bound')
 need(physical(path,True)==before,'directory_changed')
 for file,expected in files:need(physical(file)==expected,'data_file_changed')
 ordered=sorted(names)
 result=classification(ordered,mode,funding_timeframe,seconds)
 result.update(schema='FT9_funding_migration_observation_r5',complete_finite_listing=True,
       directory_read=True,entries_observed=len(names),json_files_observed=len(files),
       names_sha256=hashlib.sha256(json.dumps(ordered,ensure_ascii=True,separators=(',',':')).encode()).hexdigest(),
       native_readonly_proven=False,filesystem_mutation_performed=False)
 return result

def require_empty_selected_set(observation):
 """One pre-effect refusal gate, never permission for the rest of the kernel."""
 need(type(observation) is dict and observation.get('schema')=='FT9_funding_migration_observation_r5','observation_schema')
 need(observation.get('comparison_complete') is True and observation.get('candidate_ordinals')==[] and observation.get('writes_required') is False,'original_funding_migration_may_mutate')
 return {'migration_precheck':'SELECTED_SET_EMPTY_OBSERVED','complete_native_boundary':False,'execution_eligible':False}
