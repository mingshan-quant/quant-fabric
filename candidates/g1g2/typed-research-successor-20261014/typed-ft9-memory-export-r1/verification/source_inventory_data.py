"""Bounded source-file data only; no vendor import, runtime or engine."""
from pathlib import Path
import json,shutil,sys,tempfile
HERE=Path(__file__).resolve().parent.parent;sys.dont_write_bytecode=True;sys.path.insert(0,str(HERE/'runtime'))
from qf_ft9_source_inventory_r1 import FILES,observe_source_inventory
cases=[]
def refuse(label,root,field):
 try:observe_source_inventory(root)
 except ValueError as e:assert field in str(e),str(e);cases.append(label)
 else:raise AssertionError(label)
actual=observe_source_inventory(HERE/'upstream/freqtrade')
assert actual['files']==5 and actual['bytes_read']==479752 and not actual['execution_eligible'] and not actual['loaded_source_proven'];cases.append('exact_fixed_source_bytes_not_loaded_runtime')
with tempfile.TemporaryDirectory() as directory:
 root=Path(directory)/'freqtrade';root.mkdir()
 for n in FILES:
  p=root/n;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((HERE/'upstream/freqtrade'/n).read_bytes())
 target=root/'freqtradebot.py';raw=target.read_bytes();target.write_bytes(b'X'+raw[1:]);refuse('same_size_patched_bot_drift_refused',root,'source_hash_freqtradebot_sha256');target.write_bytes(raw)
 target.write_bytes(raw+b'\n');refuse('larger_source_refused_before_full_read',root,'source_shape_freqtradebot_sha256');target.write_bytes(raw)
 target.unlink();target.symlink_to(HERE/'upstream/freqtrade/freqtradebot.py');refuse('source_alias_refused',root,'source_reparse')
value=dict(schema='FT9_source_inventory_data_author_r1',tests=len(cases),cases=cases,actual_vendor_installed=False,vendor_imported=False,engine=False,grant=False,production=False,Provider=False)
(HERE/'AUTHOR_SOURCE_INVENTORY.json').write_text(json.dumps(value,indent=2)+'\n');print(json.dumps(value))
