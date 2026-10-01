"""Prepend a hash-bound R3 checkpoint without altering any historical Mission bytes."""
from pathlib import Path
import hashlib,sys,json
from datetime import datetime,timezone
D=Path('/opt/quant-fabric/04_reports/CODEX-QUANT-ROOT-ASCENT-20260909');H=D/'research/deploy_api_pin_guard.py'
assert hashlib.sha256(H.read_bytes()).hexdigest()=='48c1ac8e4173f24303395cfceb9bb54c780720446552c5b38ff72aed9d9c3f8b'
sys.path.insert(0,str(H.parent));from deploy_api_pin_guard import host_identity,sha,metadata,frozen,record,install
host=host_identity();old=(D/'MISSION.md').read_bytes();checkpoint=(D/'r3/R3_CHECKPOINT.md').read_bytes()
assert sha(old)=='9b89e6a313f9ebe450eea4c7a40c9958e015ba52450daba9c75cef432687e19d'
assert b'## R3 Current Operating Checkpoint' not in old
title,history=old.split(b'\n\n',1);new=title+b'\n\n'+checkpoint+b'\n'+history
out=D/'r3'/('mission-checkpoint-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'));out.mkdir()
frozen(out/'MISSION.preimage.md',old);frozen(out/'MISSION.successor.md',new)
info=metadata(D/'MISSION.md');record(out/'intent.json',{'host':host,'before':sha(old),'after':sha(new),'metadata':info})
install(D/'MISSION.md',new,info,expected_sha256=sha(old));assert (D/'MISSION.md').read_bytes()==new
record(out/'receipt.json',{'before':sha(old),'after':sha(new),'history_byte_preserved':True,'root_changed':False,'acceptance':False})
print(json.dumps({'receipt':str(out/'receipt.json'),'sha256':sha((out/'receipt.json').read_bytes()),'mission_sha256':sha(new)}))
