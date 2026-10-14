"""Source-only explicit candidate assembly, never install/activate/grant.

Reads an exact original core profile and its bounded physical source bytes;
creates a new empty staging tree. Production paths/configs are never selected.
"""
import argparse,hashlib,importlib.util,json,os
from pathlib import Path

HERE=Path(__file__).resolve().parent
CORE_NEW=('research_deterministic_grant.py','research_run_profile.py','research_run_bootstrap.py',
          'qf_finite_successor_rule_r1.py','qf_successor_stdlib_r1.py')
TOOLS={'assemble_run_loader.py','bundle_loader_helpers.source.py','build_bundle_profile.py','stage_run_bundle.py'}
ASSET_CODE={'deterministic_snapshot_query.py','deterministic_snapshot_sandbox.py'}

def load_tool(name,file):
 spec=importlib.util.spec_from_file_location(name,file);module=importlib.util.module_from_spec(spec)
 spec.loader.exec_module(module);return module

def write_new(path,raw):
 path.parent.mkdir(parents=True,exist_ok=True)
 fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
 with os.fdopen(fd,'wb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())

def stage(root,profile_ref,output):
 root=Path(root);output=Path(output)
 if not root.is_absolute() or root.resolve()!=root or not output.is_absolute() or output.resolve()!=output or output.exists():
  raise ValueError('stage_run_bundle:explicit_physical_root_and_new_staging_only')
 if output.is_relative_to(root/'10_scripts') or output.is_relative_to(root/'09_configs') or output.is_relative_to(root/'14_ledgers'):
  raise ValueError('stage_run_bundle:no_production_directory')
 loader=load_tool('source_only_bundle_loader',HERE/'research_run_profile.py')
 builder=load_tool('source_only_profile_builder',HERE/'build_bundle_profile.py')
 if set(profile_ref)!={'path','sha256'}:raise ValueError('stage_run_bundle:profile_reference')
 rel=Path(profile_ref['path'])
 if rel.is_absolute() or '..' in rel.parts:raise ValueError('stage_run_bundle:profile_reference_path')
 profile=json.loads(loader.read_source(root/rel,profile_ref['sha256']))
 if profile.get('schema_version')!=loader.SCHEMA:raise ValueError('stage_run_bundle:exact_v1_base_required')
 directory,pins=loader.verify(root,profile,profile['profiles']['control'],loaded=False)
 base_sources={name:loader.read_source(directory/name,pin) for name,pin in pins.items()}
 new_sources={name:(HERE/name).read_bytes() for name in CORE_NEW}
 files={};modules=[]
 for file in sorted(HERE.rglob('*.py')):
  if '__pycache__' in file.parts:continue
  rel=file.relative_to(HERE).as_posix()
  if '/' not in rel and rel in set(CORE_NEW)|TOOLS:continue
  files['runtime/'+rel]=file.read_bytes()
  if rel not in ASSET_CODE:modules.append(rel)
 source_root=HERE.parent
 for file in sorted((source_root/'upstream').glob('*.py')):files['upstream/'+file.name]=file.read_bytes()
 for name in ('TYPED_IMPLEMENTATION_PINS.json','FT8_PRIVATE_SOURCE_INDEX.json'):
  files[name]=(source_root/name).read_bytes()
 result=builder.assemble(profile,base_sources,new_sources,files,sorted(modules))
 forward=result['profile'];core_rel=Path(forward['source_directory'])
 for name,raw in result['core_sources'].items():write_new(output/core_rel/name,raw)
 bundle_rel=Path(forward['private_bundles'][0]['manifest']['path'])
 write_new(output/bundle_rel,result['bundle_manifest_raw'])
 for name,raw in files.items():write_new(output/bundle_rel.parent/name,raw)
 write_new(output/'PROFILE.json',builder.encode(forward))
 # Full fixed-source and AST dependency readback before reporting staging.
 loader.verify(output,forward,forward['core_profile']['profiles']['control'],loaded=False)
 return dict(status='SOURCE_STAGED_NOT_INSTALLED',profile_sha256=builder.sha(builder.encode(forward)),
      bundle_manifest_sha256=forward['private_bundles'][0]['manifest']['sha256'],core_source_directory=forward['source_directory'],
      original_role_counts={k:len(v) for k,v in forward['core_profile']['profiles'].items()},
      bundle_modules=len(modules),actual_role=False,installed=False,API=False,Worker=False,
      key=False,signature=False,grant=False,task=False,Provider=False)

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--root',required=True);parser.add_argument('--base-profile-path',required=True)
 parser.add_argument('--base-profile-sha256',required=True);parser.add_argument('--staging-directory',required=True)
 args=parser.parse_args();print(json.dumps(stage(args.root,dict(path=args.base_profile_path,sha256=args.base_profile_sha256),args.staging_directory),sort_keys=True))

if __name__=='__main__':main()
