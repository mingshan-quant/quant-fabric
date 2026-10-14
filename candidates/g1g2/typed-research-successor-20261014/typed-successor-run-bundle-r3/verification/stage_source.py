"""Ordinary source-only staging on synthetic base, using actual candidate bytes."""
import importlib.util,json,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent.parent
spec=importlib.util.spec_from_file_location('source_stage_tool',HERE/'runtime/stage_run_bundle.py');stage=importlib.util.module_from_spec(spec);spec.loader.exec_module(stage)
spec=importlib.util.spec_from_file_location('source_build_tool',HERE/'runtime/build_bundle_profile.py');build=importlib.util.module_from_spec(spec);spec.loader.exec_module(build)
with tempfile.TemporaryDirectory() as directory:
 root=Path(directory)/'source-input';root.mkdir();out=Path(directory)/'new-output'
 profiles={role:{} for role in ('control','material','result')};sources={}
 for role,count in (('control',31),('material',24),('result',32)):
  for n in range(count):
   name=f'{role}_{n}.py';raw=f'VALUE={n}\n'.encode();sources[name]=raw;profiles[role][name]=build.sha(raw)
 for n,name in enumerate(('research_deterministic_grant.py','research_run_profile.py','research_run_bootstrap.py')):
  del profiles['control'][f'control_{n}.py'];del sources[f'control_{n}.py']
  sources[name]=b'VALUE=1\n';profiles['control'][name]=build.sha(sources[name])
 deps={name:[] for name in sources};identity=build.sha(build.encode(dict(profiles=profiles,dependencies=deps)))
 profile=dict(schema_version='deterministic_RUN_role_source_profile_v1',mission='CODEX-QUANT-ROOT-ASCENT-20260909',profiles=profiles,dependencies=deps,source_directory='11_packages/research_supply/run-source-'+identity+'/runtime')
 for name,raw in sources.items():p=root/profile['source_directory']/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
 raw=build.encode(profile);(root/'BASE.json').write_bytes(raw)
 value=stage.stage(root,dict(path='BASE.json',sha256=build.sha(raw)),out)
 assert value['status']=='SOURCE_STAGED_NOT_INSTALLED' and value['bundle_modules']<=64 and value['original_role_counts']==dict(control=32,material=25,result=32)
 assert value['grant'] is False and value['installed'] is False
 report=dict(schema='actual_candidate_bundle_source_staging_author_v2',status='SOURCE_STAGING_AND_COMPLETE_READBACK_PASS',fixture='synthetic harmless87 base sources plus actual forward/private candidate bytes',result=value,application=False,issuer=False,native=False,Provider=False)
(HERE/'AUTHOR_SOURCE_STAGE.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report))
