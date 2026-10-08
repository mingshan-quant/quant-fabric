"""Verify the146 custody snapshot; no production imports or network."""
import hashlib
import json
from pathlib import Path

root=Path(__file__).resolve().parents[3]
manifest=root/"evidence/freqtrade-native-maintenance-20261008/source-manifest.json"
value=json.loads(manifest.read_bytes())
assert value["schema"]=="qf_worker146_small_custody_index_v1"
for row in value["files"]:
 path=root/row["path"]
 assert path.resolve().is_relative_to(root) and path.is_file() and not path.is_symlink()
 raw=path.read_bytes()
 assert len(raw)==row["bytes"] and hashlib.sha256(raw).hexdigest()==row["sha256"],row["path"]
for name,pin in value["source_pins"].items():
 assert hashlib.sha256((root/name).read_bytes()).hexdigest()==pin,name
print(json.dumps({"status":"EXACT146_SOURCE_CUSTODY_NOT_FORMAL_ACCEPTANCE","files":len(value["files"]),"new_economic_results":0}))
