"""Seal only this builder release and verify the prior review seal is unchanged."""
import ast
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
MISSION = HERE.parents[3]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    require_new = [HERE/"PURE_CALLER_CAS.json",HERE/"FILES_SHA256.json"]
    assert not any(p.exists() for p in require_new), "already_sealed"
    tests = json.loads((HERE/"TEST_RESULTS.json").read_text())
    assert tests["status"] == "PASS" and tests["tests"] == 25
    previous = json.loads((HERE.parent/"FILES_SHA256.json").read_text())
    for item in previous["files"]:
        assert sha(HERE.parent/item["path"]) == item["sha256"], "previous_review_changed"
    names = {"digest","file_sha","load","timestamp","resolve","validate_program","build_task"}
    paths = {"tested":HERE.parent/"source/candidate/research_program_controller.py",
             "current":MISSION/"candidate/research_program_controller.py"}
    signatures = {}
    for key,path in paths.items():
        signatures[key] = {n.name:hashlib.sha256(ast.dump(n,include_attributes=False).encode()).hexdigest()
                          for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef) and n.name in names}
    cas = {"current_controller_sha256":sha(paths["current"]),"tested_controller_sha256":sha(paths["tested"]),
           "tested_pure_functions_match_current":signatures["current"] == signatures["tested"],
           "scope":"only pure schema/build helper CAS, not runtime/receiver/deployment acceptance",
           "prior_review_seal_unchanged":True,"shared_or_hub_writes":False}
    require_new[0].write_text(json.dumps(cas,indent=2,sort_keys=True)+"\n")
    files = []
    for path in sorted(HERE.rglob("*")):
        assert not path.is_symlink()
        if path.is_file():
            assert path.stat().st_size < 4*1024*1024
            files.append({"path":str(path.relative_to(HERE)),"bytes":path.stat().st_size,"sha256":sha(path)})
    require_new[1].write_text(json.dumps({"schema":"v7_offline_builder_release_v1","files":files,
        "count_excluding_seal":len(files),"tests_passed":25,"hub_published":False,"programme_enabled":False},indent=2,sort_keys=True)+"\n")
    print(json.dumps({"status":"SEALED","builder_sha256":sha(HERE/"build_v7.py"),
        "input_proof_sha256":sha(HERE/"input-proof-pins.json"),"seal_sha256":sha(require_new[1]),
        "files_excluding_seal":len(files),"pure_caller_cas":cas["tested_pure_functions_match_current"]}))


if __name__ == "__main__":
    main()
