"""Read-only Builder counterexamples; never independent acceptance."""
import ast
import hashlib
import json
from pathlib import Path

ROOT = Path('/opt/quant-fabric')
HERE = Path(__file__).resolve().parent

def read(path, pin=None):
    if path.resolve() != path or not path.is_file():
        raise ValueError('physical_file')
    with path.open('rb') as stream:
        body = stream.read(2097153)
    if len(body) > 2097152 or (pin and hashlib.sha256(body).hexdigest() != pin):
        raise ValueError('bounded_pinned_file')
    return body

def main():
    manifest_body = read(HERE/'qualification/manifest.json',
        '8c8daee2c5346ca30c05642e570ee01088bd4d1af0923edfae5e632240fc11b8')
    manifest = json.loads(manifest_body)
    resource = manifest['scoped_review_resource']
    driver = ast.parse(read(HERE/'scoped_review_r12.py',
        '64276f209258755300585547921e9e7effc640ec93ae34bd6d78c1364178bfa4'))
    invocation = json.loads(read(HERE/'H64-invocation.actual.json',
        '0a29c9cb7661efb9a560ec6b9308203846fcfcb350164eb8cfceecd93604d7b3'))
    intent = json.loads(read(HERE/'H64-intent.actual.json',
        '7f7ec179cb450977a873590ab9d433a6fe6cc2d3505a6e808b953b4dc4c1da68'))
    original = read(HERE/'verifier.original.H64.py',
        '2747bb80637b14ade46d2731f25e7e26db66121998dd11640be0549bebadd73a').decode()
    relay_path = HERE.parent/'future-receiver-r7/candidate/research_settlement_relay_r37.py'
    relay = read(relay_path,
        'db40b2db3240dfd10f179ce8581ff7976a3b702fb42009feb36ae3b4b97eea22')
    reconcile = next(n for n in ast.parse(relay).body
        if isinstance(n, ast.FunctionDef) and n.name == 'legacy_reconcile')
    disabled = next(n for n in reconcile.body if isinstance(n, ast.If)
        and any(isinstance(c, ast.Constant) and c.value == 'DISABLED'
            for c in ast.walk(n)))
    following = [n for n in reconcile.body if n.lineno > disabled.end_lineno]
    args = invocation['args']
    def flag(name):
        if args.count(name) != 1:
            raise ValueError('unique_option:'+name)
        return args[args.index(name)+1]
    template = invocation['template']
    read(ROOT/template['path'], template['sha256'])
    read(HERE/'qualification-request.txt', invocation['request_sha256'])
    expected = {p: dict(run_id='closure-r12-'+p+'-qual',
        target_path=str((HERE/p/'manifest.json').relative_to(ROOT)),
        request_path=str((HERE/(p+'-request.txt')).relative_to(ROOT)))
        for p in ('qualification', 'runtime')}
    rows = {
        'R4_relative_purposes_are_exact': resource['purposes'] == expected,
        'H64b_exact_intent_not_reference': intent['authorization_ref'] ==
            'manifest-sha256:'+hashlib.sha256(manifest_body).hexdigest()
            and intent['resource_revision'] == manifest['scoped_review_resource_reference'],
        'H65_distinct_relative_target': expected['runtime']['target_path'] !=
            expected['qualification']['target_path'] and not (HERE/'runtime/manifest.json').exists(),
        'L3_actual_template_and_request_and_authorization': flag('--authorization-ref') ==
            intent['authorization_ref'] and template['path'] ==
            '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/choices-compat-r16/native-invocation.json',
        'F3_disabled_branch_returns_before_local_reconcile_work':
            any(isinstance(n, ast.Return) for n in disabled.body)
            and bool(following) and disabled.end_lineno < min(n.lineno for n in following),
    }
    if not all(rows.values()):
        raise ValueError('counterexample_unresolved:'+repr(rows))
    print(json.dumps(dict(builder_only=True, independent_acceptance=False,
        original_actor_source_unchanged=True, checks=rows,
        original_predicate_errors={
            'R4': 'absolute paths compared to contract-relative paths',
            'H64b': 'inventory stores decoded intent, not path/hash reference',
            'H65': 'absolute path compared to contract-relative target',
            'L3': 'hardcoded template directory wrong; authorization flag is present',
            'F3': 'mistyped relay hash and lexical comparison across different functions'},
        relay_control_flow_claim='AST-only; not whole runtime behavior proof',
        production_write=False, signature=False, paid_calls=0), sort_keys=True, indent=2))

if __name__ == '__main__':
    main()
