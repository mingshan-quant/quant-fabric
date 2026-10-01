"""Read-only R55 inputs; every local output stays in this review directory."""
import argparse
import base64
import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "source"
PROGRAM = "economic-loop-c01-governed-r10-child-06-run-02"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def save(path, raw):
    path.resolve().relative_to(HERE)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        assert path.read_bytes() == raw, f"immutable capture conflict: {path}"
    else:
        with path.open("xb") as stream:
            stream.write(raw)


def json_bytes(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def snapshot():
    manifest = {"captured_at": datetime.now(timezone.utc).isoformat(),
                "scope": "independent scoped verification only", "files": {}}
    for path in sorted(SOURCE.glob("*.py")):
        raw = path.read_bytes()
        save(HERE / "before-source" / path.name, raw)
        assert path.read_bytes() == raw, f"source changed during capture: {path}"
        manifest["files"][path.name] = {"source_path": str(path),
            "bytes": len(raw), "sha256": sha(raw)}
    save(HERE / "before-hashes.json", json_bytes(manifest))
    print(json.dumps(manifest, indent=2))


def provided():
    manifest = {"captured_at": datetime.now(timezone.utc).isoformat(), "files": {}}
    for name in ("runtime-fixture.json", "successor-initial.json", "successor-support.json"):
        path = HERE.parent / name
        raw = path.read_bytes()
        save(HERE / "fixtures/provided" / name, raw)
        manifest["files"][name] = {"source_path": str(path), "bytes": len(raw), "sha256": sha(raw)}
    save(HERE / "fixtures/provided-manifest.json", json_bytes(manifest))
    print(json.dumps({"provided_files_captured": len(manifest["files"])}))


REMOTE = r'''
import base64,datetime,hashlib,json,sqlite3
from pathlib import Path
R=Path('/opt/quant-fabric')
PID='economic-loop-c01-governed-r10-child-06-run-02'
out={'captured_at':datetime.datetime.now(datetime.timezone.utc).isoformat(),
     'guard':'context.py instance-id/region/eipv4/hostname gate passed', 'files':{}}
def capture(rel, limit=6000000):
 p=(R/rel).resolve(strict=True);p.relative_to(R)
 assert p.is_file() and p.stat().st_size<=limit,rel
 raw=p.read_bytes()
 assert b'-----BEGIN' not in raw and b'Bearer ' not in raw, 'non-secret fixture check'
 out['files'][rel]={'sha256':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),
                    'base64':base64.b64encode(raw).decode()}
 return json.loads(raw) if rel.endswith('.json') else None
program=capture('11_packages/research_programs/'+PID+'/active-program.json')
disp=capture('14_ledgers/research_program_review_dispositions/'+PID+'.json')
for name in ('research_program_review.py','research_development_supply.py',
             'research_program_controller.py','research_program_recovery.py',
             'strategy_compatibility.py','development_economic_interpretation.py',
             'normal_run_recovered_consumer.py'):
 capture('10_scripts/'+name)
for trial in program['trials']:
 for key in ('task_payload_path','strategy_contract_path'):
  if trial.get(key):capture(trial[key])
for covered in disp['covered_trials']:
 capture(str(Path(covered['evidence']['path']).relative_to(R)) if
         Path(covered['evidence']['path']).is_absolute() else covered['evidence']['path'])
conn=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
conn.execute('PRAGMA query_only=ON');conn.execute('BEGIN')
out['canonical_head']=conn.execute('SELECT max(commit_seq) FROM outbox').fetchone()[0]
rows=conn.execute("SELECT payload_json,commit_seq,ordinal FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.params.research_program_id')=? ORDER BY commit_seq,ordinal LIMIT 101",(str(R/'14_ledgers/tasks.jsonl'),PID)).fetchall()
assert 0<len(rows)<=100
out['tasks']=[dict(json.loads(raw),_v8_commit_seq=seq,_review_ordinal=ordinal) for raw,seq,ordinal in rows]
ids=sorted({t['task_id'] for t in out['tasks']})
out['evidence_index']=[]
for tid in ids:
 rows=conn.execute("SELECT payload_json,commit_seq,ordinal FROM outbox WHERE ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY commit_seq,ordinal LIMIT 101",(str(R/'14_ledgers/evidence_index.jsonl'),tid)).fetchall()
 assert len(rows)<=100
 for raw,seq,ordinal in rows:
  row=dict(json.loads(raw),_v8_commit_seq=seq,_review_ordinal=ordinal)
  out['evidence_index'].append(row)
  name=row['stored_as'];assert Path(name).name==name
  capture('03_evidence/inbox/'+name)
conn.close()
print(json.dumps(out))
'''


def hub(dependencies=False):
    path = HERE.parents[2] / "context.py"
    spec = importlib.util.spec_from_file_location("r55_readonly_transport", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    code = REMOTE
    if dependencies:
        names = (("qf_normal_run_source_recovery.py",) if dependencies == "runtime" else
                 ("normal_run_recovery_custody.py", "qf_native_execution_contract.py")
                 if dependencies == "extra" else (
                 "native_execution_result_custody.py", "qf_native_execution_artifact.py",
                 "qf_research_cashflow.py", "paired_research_contract.py"))
        code = REMOTE.split("program=capture(")[0] + "\nfor name in " + repr((
            names)) + ":\n capture('10_scripts/'+name)\nprint(json.dumps(out))\n"
        if dependencies == "runtime":
            code = code.replace("print(json.dumps(out))", r'''
conn=sqlite3.connect((R/'14_ledgers/v8_canonical_core.sqlite3').as_uri()+'?mode=ro',uri=True,timeout=5)
conn.execute('PRAGMA query_only=ON');conn.execute('BEGIN')
tid=PID+'-trial-001'
rows=conn.execute("SELECT o.payload_json,o.commit_seq,o.ordinal,c.created_at FROM outbox o JOIN commits c ON c.commit_seq=o.commit_seq WHERE ledger_path=? AND json_extract(payload_json,'$.task_id')=? ORDER BY o.commit_seq,o.ordinal LIMIT 101",(str(R/'14_ledgers/results.jsonl'),tid)).fetchall()
assert len(rows)<=100
out['results']=[dict(json.loads(raw),_v8_commit_seq=seq,_review_ordinal=ordinal) for raw,seq,ordinal,at in rows]
out['commit_times']={str(seq):at for seq,at in conn.execute('SELECT commit_seq,created_at FROM commits WHERE commit_seq IN (4633,4635,4636,4637,4638)').fetchall()}
conn.close()
print(json.dumps(out))
''')
    captured = module.run(code, limit=90)
    for rel, record in captured["files"].items():
        raw = base64.b64decode(record.pop("base64"))
        assert sha(raw) == record["sha256"]
        save(HERE / "fixtures" / "hub" / rel, raw)
    name = "hub-runtime.json" if dependencies == "runtime" else "hub-extra.json" if dependencies == "extra" else "hub-dependencies.json" if dependencies else "hub-capture.json"
    save(HERE / "fixtures" / name, json_bytes(captured))
    print(json.dumps({"captured_at": captured["captured_at"],
        "canonical_head": captured.get("canonical_head"), "files": len(captured["files"]),
        "task_rows": len(captured.get("tasks", [])), "evidence_rows": len(captured.get("evidence_index", []))}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("snapshot", "provided", "hub", "hub-deps", "hub-extra", "hub-runtime"))
    args = parser.parse_args()
    {"snapshot": snapshot, "provided": provided, "hub": hub, "hub-deps": lambda: hub(True), "hub-extra": lambda: hub("extra"), "hub-runtime": lambda: hub("runtime")}[args.action]()
