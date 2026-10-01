"""Identity-gated Hub reads only; save source custody locally in this scope."""
import base64
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import sys

import prepare_publication as prep

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("continuation_readonly_context", HERE.parent / "context.py")
context = importlib.util.module_from_spec(spec)
spec.loader.exec_module(context)

CODE = r'''
import base64,datetime,hashlib,io,json,os,stat,zipfile
from pathlib import Path
R=Path('/opt/quant-fabric');P=R/'11_packages';N='local-worker-client_windows_v1'
def sha(raw):return hashlib.sha256(raw).hexdigest()
def info(p):
 s=p.lstat()
 return {'path':str(p),'size':s.st_size,'mode':stat.S_IMODE(s.st_mode),'uid':s.st_uid,'gid':s.st_gid,
  'inode':s.st_ino,'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'regular':stat.S_ISREG(s.st_mode)}
archive=(P/(N+'.zip')).read_bytes();manifest_raw=(P/(N+'_manifest.json')).read_bytes()
manifest=json.loads(manifest_raw);root=(R/'00_root_seed/current_root_package.json').read_bytes()
out={'at':datetime.datetime.now(datetime.timezone.utc).isoformat(),'root_sha256':sha(root),
 'archive_sha256':sha(archive),'manifest_sha256':sha(manifest_raw),
 'manifest_identity_sha256':sha(json.dumps(manifest,sort_keys=True,ensure_ascii=False,separators=(',',':')).encode()),
 'manifest':manifest,'archive_stat':info(P/(N+'.zip')),'manifest_stat':info(P/(N+'_manifest.json')),
 'tree_inventory':sorted(p.name for p in (P/N).iterdir()),'members':{},'read_only':True}
with zipfile.ZipFile(io.BytesIO(archive)) as z:
 names=z.namelist();assert len(names)==len(set(names))
 declared={r['path']:r['sha256'] for r in manifest['files']}
 for n in names:
  assert Path(n).name==n and n in declared
  packaged=z.read(n);p=P/N/n
  item={'zip_sha256':sha(packaged),'manifest_sha256':declared[n]}
  if not p.exists():item['live_status']='ABSENT'
  else:
   item['stat']=info(p)
   if item['stat']['regular']:
    raw=p.read_bytes();item['live_sha256']=sha(raw)
    item['live_zip_match']=raw==packaged
    if n=='deepseek_harness_canary.py':
     item['live_base64']=base64.b64encode(raw).decode()
     item['packaged_base64']=base64.b64encode(packaged).decode()
    item['read_stable']=p.read_bytes()==raw
   else:item['live_status']='NON_REGULAR'
  out['members'][n]=item
n=json.loads((R/'14_ledgers/latest_node_state.json').read_bytes()).get('workers',{}).get('local-01',{})
out['worker']={k:n.get(k) for k in ('timestamp','worker_version','runtime_source_hash','package_hash','manifest_identity_hash','current_task','worker_generation','startup_owner')}
out['end_pins']={'root_sha256':sha((R/'00_root_seed/current_root_package.json').read_bytes()),
 'archive_sha256':sha((P/(N+'.zip')).read_bytes()),'manifest_sha256':sha((P/(N+'_manifest.json')).read_bytes())}
print(json.dumps(out))
'''


def main():
    observed = context.run(CODE, 90)
    out = HERE / "base-divergence" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ")
    prep.freeze(out / "read-only-observation.json", prep.enc(observed) + b"\n")
    helper = observed["members"]["deepseek_harness_canary.py"]
    prep.freeze(out / "live.deepseek_harness_canary.py", base64.b64decode(helper["live_base64"]))
    prep.freeze(out / "package120.deepseek_harness_canary.py", base64.b64decode(helper["packaged_base64"]))
    changes = {name: {k: v for k, v in row.items() if k not in ("live_base64", "packaged_base64")}
               for name, row in observed["members"].items() if row.get("live_zip_match") is not True}
    print(json.dumps({"evidence_directory": str(out), "at": observed["at"],
        "root_sha256": observed["root_sha256"], "archive_sha256": observed["archive_sha256"],
        "manifest_sha256": observed["manifest_sha256"], "differences": changes,
        "worker": observed["worker"], "end_pins": observed["end_pins"]}, indent=2))


if __name__ == "__main__":
    main()
