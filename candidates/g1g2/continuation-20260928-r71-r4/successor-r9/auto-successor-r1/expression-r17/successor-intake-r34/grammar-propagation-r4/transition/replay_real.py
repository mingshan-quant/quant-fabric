"""Offline raw guard replay; not canonical authentication or acceptance."""
import ast
import hashlib
import importlib.util
import json
import re
import sys
import types
from pathlib import Path

HERE = Path(__file__).resolve().parent
R34 = HERE.parent.parent
EXPR = R34.parent

def pinned(path, expected):
    raw = path.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == expected, str(path)
    return raw

def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    value = importlib.util.module_from_spec(spec)
    sys.modules[name] = value
    spec.loader.exec_module(value)
    return value

def setup():
    source = EXPR / 'source/10_scripts'
    pinned(source / 'research_proposal_rejection.py', 'cd4c64f977b93e950bc111e9108b16652c51fc792f679be080c545d35d256f77')
    pinned(source / 'research_development_supply_contract.py', 'e5f2131c0579caa3cfd62c67500d225ffe01c44f1c6776154935933580812259')
    module('research_proposal_rejection', source / 'research_proposal_rejection.py')
    contract = module('research_development_supply_contract', source / 'research_development_supply_contract.py')
    raw = pinned(HERE / 'baseline/research_development_supply.py', '712ba19d919eeb9be327d547c41a2d7d0d52a293ff4bcda77cbb30346f135d42')
    names = {'completion_requirement', 'valid_model_identity', 'completion_usage', 'verify_completion_proof'}
    tree = ast.parse(raw)
    selected = ast.Module(body=[x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name in names], type_ignores=[])
    supply = types.ModuleType('research_development_supply')
    supply.__dict__.update(json=json, re=re, sha=contract.sha, encoded=contract.encoded)
    exec(compile(selected, str(HERE / 'baseline/research_development_supply.py'), 'exec'), supply.__dict__)
    sys.modules[supply.__name__] = supply
    return module('replayed_abstention', HERE / 'candidate/10_scripts/research_proposal_abstention.py')

def inputs():
    review = R34 / 'remaining-review-r3'
    directory = review / 'economic-loop-c01-finite-governed-successor-11/requests/001'
    eraw = pinned(review / 'worker-proposal-evidence.json', '282a9e852bb00a714dd94d8d7dcb0d0b614b79d4155054bedf663ccf0329dd87')
    request = json.loads(pinned(directory / 'request.json', 'b62d76ebb243ed502ff43d1841d4a2129285218cc47c8a7cb6837aaa8c684b99'))
    decision = json.loads(pinned(directory / 'decision.json', '3619a904a97e330acebf6de16fe862899f7f7573e36373a5857e66146ac5f1d4'))
    envelope = json.loads(eraw)
    return envelope.get('evidence', envelope), request['task']['params'], decision

def diagnose(function, ev, expected):
    failures = []
    def trace(frame, event, value):
        if event == 'exception' and frame.f_code.co_name == function.__name__:
            failures.append({'line': frame.f_lineno, 'error': str(value[1]),
                             'source': Path(frame.f_code.co_filename).read_text().splitlines()[frame.f_lineno-1].strip()})
        return trace
    sys.settrace(trace)
    try:
        proof = function(ev, expected)
        return {'passed': True, 'proof': proof}
    except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        return {'passed': False, 'error': str(exc), 'first_failure': failures[-1] if failures else None}
    finally:
        sys.settrace(None)

def replay():
    classifier = setup()
    ev, expected, decision = inputs()
    before = json.dumps(ev, sort_keys=True)
    result = {'scope': 'OFFLINE_PURE_GUARD_REPLAY_NOT_CANONICAL_OR_SIGNED_AUTHENTICATION',
              'original_decision_status': decision['status'],
              'model_keys': sorted(ev['model_response']),
              'original_model_sha256': ev['model_output_sha256'],
              'v1': diagnose(classifier._classify, ev, expected),
              'v2': diagnose(classifier._classify_format_negative_v2, ev, expected)}
    assert before == json.dumps(ev, sort_keys=True)
    result['raw_evidence_unchanged'] = True
    return result

def prototype_negative():
    """Freezeable prototype, NOT authenticated authority or a planning decision."""
    classifier=setup()
    ev, expected, decision=inputs()
    negative=classifier._classify_format_negative_v2(ev,expected)
    directory='11_packages/research_supply/'+ev['task_id'].rsplit('-idea-',1)[0]+'/requests/001/'
    return {'schema_version':'research_original_format_negative_interpretation_v2',
        'status':'ORIGINAL_FORMAT_REJECTED_SEMANTIC_ABSTENTION', 'authority_scope':'GOVERNANCE_ONLY',
        'prior_request':{'path':directory+'request.json','sha256':'b62d76ebb243ed502ff43d1841d4a2129285218cc47c8a7cb6837aaa8c684b99'},
        'prior_decision':{'path':directory+'decision.json','sha256':'3619a904a97e330acebf6de16fe862899f7f7573e36373a5857e66146ac5f1d4'},
        'original_evidence_sha256':'282a9e852bb00a714dd94d8d7dcb0d0b614b79d4155054bedf663ccf0329dd87',
        'original_model_sha256':negative['original_model_sha256'],
        'source_reference':decision['source_reference'],'limitations':negative['reopen_if'],
        'original_status':'EXECUTION_FAILURE','original_format_valid':False,
        'transport_marker':{'type':'json_object'},'history_unchanged':True,'charge_retained':True,
        'refund':False,'refill':False,'positive_admission':False,'economic_promotion':False,'automatic_retry':False}

if __name__ == '__main__':
    print(json.dumps(prototype_negative() if '--prototype' in sys.argv else replay(), indent=2, sort_keys=True))
