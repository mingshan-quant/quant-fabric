"""Fixed186 create-only transport reusing the original staged writer and preflight."""
import argparse
import ast
import base64
import hashlib
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TARGET = "/opt/quant-fabric/04_reports/governance-receiving-20261009-r1/r10-r2-20261010/windows-adoption/release186-terminal-r8/main-transport"
PYTHON = "/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python"
sha = lambda value: hashlib.sha256(value).hexdigest()


def original_constant(source, name):
    values = [ast.literal_eval(n.value) for n in ast.parse(source).body
              if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name)
              and t.id == name for t in n.targets)]
    if len(values) != 1 or not isinstance(values[0], str):
        raise ValueError("original_constant")
    return values[0]


def build_remote(stage_source, preflight_source):
    if sha(stage_source) != "3e02d0816cfc45c856b31e27c97ab99f5d05253afefe416a04acb33e91b83532":
        raise ValueError("original_writer_changed")
    original = original_constant(stage_source, "SCRIPT")
    hydrate = ast.parse(original_constant(preflight_source, "HYDRATE"))
    names = {"need", "rel", "disk", "preflight_targets"}
    functions = [n for n in hydrate.body if isinstance(n, ast.FunctionDef) and n.name in names]
    if {n.name for n in functions} != names:
        raise ValueError("original_preflight_missing")
    prefix = "import base64,hashlib,io,json,os,pathlib,stat,sys\n"
    prefix += ast.unparse(ast.Module(body=functions, type_ignores=[])) + "\n"
    prefix += "TARGET=" + repr(TARGET) + "\nORIGINAL=" + repr(original) + "\n"
    return prefix + r'''
os.umask(0o077)
raw=sys.stdin.buffer.read(8*1024*1024+1)
need(len(raw)<=8*1024*1024, 'packet_bound')
rows=json.loads(raw)
need(type(rows) is list and 0<len(rows)<=100, 'row_count')
need(len({r['name'] for r in rows})==len(rows), 'duplicate_path')
names={r['name'] for r in rows}
need(not any(str(p) in names for r in rows for p in rel(r['name']).parents if str(p)!='.'), 'packet_file_parent_collision')
total=0
for r in rows:
 need(set(r)=={'name','sha256','base64'}, 'row_shape')
 rel(r['name'])
 content=base64.b64decode(r['base64'],validate=True)
 need(len(content)<=4*1024*1024 and hashlib.sha256(content).hexdigest()==r['sha256'], 'source_identity')
 total+=len(content)
need(total<=6*1024*1024, 'total_bound')
root=pathlib.Path(TARGET)
preflight_targets(root,rows)
for p in [*reversed(root.parents),root]:
 if not p.exists(): p.mkdir(mode=0o700)
need(root.resolve()==root and not root.lstat().st_mode&0o077, 'root_identity')
sys.stdin=io.StringIO(json.dumps(rows));sys.argv=['original_stage186',TARGET]
exec(compile(ORIGINAL,'original_stage_files.SCRIPT','exec'))
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--packet", type=Path, required=True)
    parser.add_argument("--packet-sha256", required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--original-stage", type=Path, required=True)
    parser.add_argument("--original-preflight", type=Path, required=True)
    parser.add_argument("--original-preflight-sha256", required=True)
    args = parser.parse_args()
    intent_path = args.receipt.with_name(args.receipt.name + ".intent.json")
    if args.receipt.exists() or intent_path.exists():
        raise ValueError("receipt_exists_reconcile_first")
    if not args.receipt.parent.is_dir():
        raise ValueError("receipt_parent_missing_before_transport")
    raw = args.packet.read_bytes()
    if len(raw) > 8*1024*1024 or sha(raw) != args.packet_sha256:
        raise ValueError("packet_identity")
    preflight = args.original_preflight.read_bytes()
    if sha(preflight) != args.original_preflight_sha256:
        raise ValueError("preflight_source_identity")
    code = build_remote(args.original_stage.read_bytes(), preflight)
    command = PYTHON + " -I -S -B -c " + shlex.quote(code)
    record = {"returncode": None, "target": TARGET, "packet_sha256": sha(raw),
              "remote_code_sha256": sha(code.encode()), "publication": False, "dispatch": False,
              "automatic_retry": False, "state": "UNKNOWN_POSSIBLE_REMOTE_EFFECT", "full_readback_equal": False}
    # The exclusive intent survives every transport or readback failure.
    with intent_path.open("x") as stream:
        json.dump(dict(record, state="ONE_TRANSPORT_INTENT_RECONCILE_BEFORE_REUSE"), stream, indent=2)
        stream.write("\n"); stream.flush(); os.fsync(stream.fileno())
    directory_fd = os.open(intent_path.parent, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)
    result = None
    try:
        result = subprocess.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectionAttempts=1",
                                 "-o", "ConnectTimeout=10", "-p", "443", "cloud-hub-01", command],
                                input=raw, capture_output=True, timeout=60)
        record.update(returncode=result.returncode, stderr_bytes=len(result.stderr),
                      stderr_sha256=sha(result.stderr), stdout_bytes=len(result.stdout), stdout_sha256=sha(result.stdout))
        if result.returncode == 0:
            received = json.loads(result.stdout)
            expected = json.loads(raw)
            if len(expected) != len(received):
                raise ValueError("readback_count")
            for a, b in zip(expected, received):
                if (b["path"] != TARGET + "/" + a["name"] or b["sha256"] != a["sha256"]
                        or b["bytes"] != len(base64.b64decode(a["base64"], validate=True))):
                    raise ValueError("readback_identity")
            record.update(files=received, full_readback_equal=True, state="TRANSPORT_READBACK_CONFIRMED_NOT_DEPLOYMENT")
    except Exception as exc:
        record["transport_or_readback_error_type"] = type(exc).__name__
    with args.receipt.open("x") as stream:
        json.dump(record, stream, indent=2); stream.write("\n")
        stream.flush(); os.fsync(stream.fileno())
    print(json.dumps({k: v for k, v in record.items() if k != "files"}))
    return 0 if record["full_readback_equal"] else 1


if __name__ == "__main__":
    sys.exit(main())
