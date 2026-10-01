"""Install an append-preserving checkpoint into the existing Mission only."""
import argparse
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sys

D = Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909')
HELPER = D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(HELPER.read_bytes()).hexdigest() == '48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0, str(HELPER.parent))
from deploy_api_pin_guard import host_identity, frozen, metadata, install, record, sha

p = argparse.ArgumentParser()
p.add_argument('--source', required=True)
p.add_argument('--old-sha256', required=True)
p.add_argument('--new-sha256', required=True)
args = p.parse_args()
host = host_identity()
source = D/'knowledge/r2-received'/args.source
assert source.name == args.source and source.resolve() == source
old = (D/'MISSION.md').read_bytes()
new = source.read_bytes()
assert sha(old) == args.old_sha256 and sha(new) == args.new_sha256
title, history = old.split(b'\n\n', 1)
assert new.startswith(title+b'\n\n') and new.endswith(history) and len(new) > len(old)
out = D/'knowledge/r2-received'/('mission-transition-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
out.mkdir(exist_ok=False)
frozen(out/'MISSION.preimage.md', old)
info = metadata(D/'MISSION.md')
record(out/'intent.json', {'host':host,'before':sha(old),'after':sha(new),'metadata':info})
install(D/'MISSION.md', new, info, expected_sha256=sha(old))
assert (D/'MISSION.md').read_bytes() == new
record(out/'receipt.json', {'before':sha(old),'after':sha(new),
    'history_byte_preserved':True,'new_root_created':False,'canonical_acceptance':False})
print(str(out/'receipt.json'),sha((out/'receipt.json').read_bytes()))
