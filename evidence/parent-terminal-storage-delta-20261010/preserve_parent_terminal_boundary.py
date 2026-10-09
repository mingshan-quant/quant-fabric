"""Preserve the original final answer and bounded metadata, never reasoning."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess


ROOT = Path(__file__).resolve().parent
DEST = ROOT / "parent-public-boundary-20261010"
REMOTE = r'''
from datetime import datetime, timezone
from pathlib import Path
import hashlib,json
root=Path('/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/budget100-20261009/cost-parent-review-r7')
origins=[]
def read(name, maximum):
    p=root/name
    assert p.is_file() and not p.is_symlink() and p.stat().st_nlink==1
    with p.open('rb') as f: raw=f.read(maximum+1)
    assert len(raw)<=maximum
    origins.append({'path':str(p),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()})
    return json.loads(raw)
native=read('execution-native-result.private.json',2097152)
assert origins[-1]['sha256']=='a4d40848089b5f304ca445331ed7226d36ea6dd0e0454ce55f67c70adda631fa'
final=native['final_response']
assert isinstance(final,str) and len(final.encode())==2418
assert hashlib.sha256(final.encode()).hexdigest()=='2e68f98a2aae8867bcc81a965ed7b4e7c53f02be93f4d0d6718591420d5b11db'
identity=read('execution-native-identity.json',16384)
terminal=read('execution-terminal-cap100.json',16384)
wire=read('execution-wire.raw.json',2097152)
assert identity['tools']==0 and identity['request_mode']=='NONSTREAM'
assert terminal['acceptance_signed'] is False and terminal['grant_effective'] is False
try:
    json.loads(final)
    parsed=True
except ValueError:
    parsed=False
print(json.dumps({'observed_utc':datetime.now(timezone.utc).isoformat(),
    'schema':'parent_native_terminal_boundary_v1','originals':origins,
    'final_response':final,'native_identity':identity,'terminal':terminal,
    'parse':{'strict_json':parsed,'contains_textual_dsml':'DSML' in final,
        'textual_tool_executed':False,'signer_called':False,'Registry_consumed':False},
    'wire':{'stream_field_present':'stream' in wire,'stream_field_value':wire.get('stream'),
        'tools_field_present':'tools' in wire,'tools_count':len(wire.get('tools',[])),
        'tool_choice':wire.get('tool_choice'),'thinking':wire.get('thinking'),
        'max_tokens':wire.get('max_tokens')},
    'reasoning_exported':False,'provider_calls_by_preserver':0},ensure_ascii=False))
'''


def main():
    target = DEST / "PARENT_TERMINAL_BOUNDARY.json"
    if target.exists():
        raw = target.read_bytes()
        print(json.dumps({"status": "ALREADY_PRESERVED", "sha256": hashlib.sha256(raw).hexdigest()}))
        return
    proc = subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", "-p", "443", "cloud-hub-01",
         "/opt/quant-fabric/06_services/hermes/hermes-agent/venv/bin/python -I -B -c " + shlex.quote(REMOTE)],
        capture_output=True, timeout=40,
    )
    if proc.returncode != 0:
        raise RuntimeError("READ_FAILED_NO_RAW_ERROR_EXPORT")
    value = json.loads(proc.stdout)
    DEST.mkdir(mode=0o700, exist_ok=True)
    raw = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
    with os.fdopen(os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({"path": str(target), "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(),
                      "parse": value["parse"], "wire": value["wire"],
                      "budget": value["terminal"]["runtime_budget_state"]}))


if __name__ == "__main__":
    main()
