"""Create-only literal binding of reviewed thin bridge R2 to actual RUN517.

No module import or business call. The RUN's actual Loader qualification is
recorded separately; it does not confer a live Scope or execution permission.
"""
from pathlib import Path
import ast
import difflib
import hashlib
import json

D = Path(__file__).resolve().parent
O = D.parent
R2 = O/'owned-governed-thin-bridge-Source-candidate-r2'
RUN = O/'combined-k-published-recovery-Source-preparation-r2/prepared-RUN101'
OUT = D/'generated'
OLD_ENTRY = '04_reports/r19-owned-governed-thin-bridge-source-r2/observer_owned_governed_entry.py'
NEW_ENTRY = '04_reports/r19-owned-governed-thin-bridge-source-r3/observer_owned_governed_entry.py'
OLD_PROFILE = '11_packages/research_supply/run-source-341b36e4f95b64cd95fc8a971c63151d5b9cb221b9a4248526b47f2403b93ae7/profile.json'
NEW_PROFILE = '11_packages/research_supply/run-source-51788370f91bd93a8aa464787e331574fe01937cf34bd19588adc999b933906d/profile.json'
OLD_SHA = '1e8e9b06006927019b6868fc92b2d2fa7f9e0350f9ad185018259cde45b2fea6'
NEW_SHA = '728f40156de256464fc389fe731d2b9b16a78757ab2d1b040806e28d98be1200'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()


def put(path, raw):
    with path.open('xb') as stream:
        stream.write(raw)


def main():
    raw = (R2/'generated/observer_owned_governed_entry.Source.py').read_bytes()
    assert (len(raw), sha(raw)) == (25013, '048567c7bad9db3886d22a6baca63e1f9d9cf5672e0145c9ff6134c3512912dd')
    original = raw.decode()
    profile_raw = (RUN/'profile.json').read_bytes()
    assert (len(profile_raw), sha(profile_raw)) == (26526, NEW_SHA)
    profile = json.loads(profile_raw)
    assert profile['source_directory'] == str(Path(NEW_PROFILE).parent/'runtime')
    transformed = original
    for before, after in ((OLD_ENTRY, NEW_ENTRY), (OLD_PROFILE, NEW_PROFILE), (OLD_SHA, NEW_SHA)):
        assert transformed.count(before) == 1
        transformed = transformed.replace(before, after, 1)
    old, new = ast.parse(original), ast.parse(transformed)
    old_functions = {n.name: n for n in old.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    new_functions = {n.name: n for n in new.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
    assert old_functions.keys() == new_functions.keys()
    assert all(ast.dump(n, include_attributes=False) == ast.dump(new_functions[name], include_attributes=False)
               for name, n in old_functions.items())
    def helper(tree):
        return next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == 'ORIGINAL_HELPERS_SOURCE' for t in n.targets))
    assert helper(old) == helper(new)
    assert sha(helper(new).encode()) == '67ed554a07333f4b1b7ea481287a75e774fd413201719f8224ce8705c5f81bd3'
    compile(transformed, NEW_ENTRY, 'exec', dont_inherit=True)
    entry_raw = transformed.encode()
    old_owner = json.loads((R2/'generated/RUN-owner-scope.json').read_bytes())
    owner = dict(old_owner, entrypoints={'/opt/quant-fabric/' + NEW_ENTRY: sha(entry_raw)})
    assert owner['import_modules'] == old_owner['import_modules']
    proof = {'schema': 'reviewed_R2_thin_bridge_actual_RUN517_three_literal_binding_v1',
        'old_entry': {'bytes': len(raw), 'sha256': sha(raw)},
        'new_entry': {'bytes': len(entry_raw), 'sha256': sha(entry_raw)},
        'literal_changes_only': {'ENTRY_REL': [OLD_ENTRY, NEW_ENTRY],
                                'PROFILE_REL': [OLD_PROFILE, NEW_PROFILE],
                                'PROFILE_SHA': [OLD_SHA, NEW_SHA]},
        'all_function_and_class_ASTs_unchanged': sorted(new_functions),
        'helper_literal_sha256': sha(helper(new).encode()), 'helper_literal_bytes': len(helper(new).encode()),
        'new_project_imports': [], 'owner_import_modules_unchanged': True,
        'profile': {'bytes': len(profile_raw), 'sha256': sha(profile_raw)},
        'Root_network_service_business_actions': False,
        'live_Scope_or_budget_or_Runtime_GO': False}
    OUT.mkdir(exist_ok=False)
    put(OUT/'observer_owned_governed_entry.Source.py', entry_raw)
    put(OUT/'RUN-owner-scope.json', encoded(owner))
    put(OUT/'ACTUAL_PROFILE_LITERAL_BINDING_PROOF.json', encoded(proof))
    put(OUT/'R2_TO_R3_LITERAL_BINDING.diff', ''.join(difflib.unified_diff(
        original.splitlines(True), transformed.splitlines(True), fromfile='frozen-R2-048567', tofile='R3-RUN517')).encode())
    print(json.dumps(proof, sort_keys=True))


if __name__ == '__main__':
    main()
