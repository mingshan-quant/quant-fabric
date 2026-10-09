"""No dispatch/network: reproduce the complete fixed request's two failures."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

parser = argparse.ArgumentParser()
parser.add_argument('--deps', required=True, type=Path)
args = parser.parse_args()
here = Path(__file__).resolve().parent
manifest = json.loads((here/'manifest.json').read_bytes())
for row in manifest['files']:
    raw = (here/row['path']).read_bytes()
    assert len(raw) == row['bytes'] and hashlib.sha256(raw).hexdigest() == row['sha256']
for file, key in [('research_material_projection.py', 'projection_sha256'),
                  ('research_proposal_interface.py', 'interface_sha256')]:
    assert hashlib.sha256((args.deps/file).read_bytes()).hexdigest() == manifest['runtime_dependencies'][key]
sys.path.insert(0, str(args.deps.resolve()))
import research_material_projection as projection
import research_proposal_interface as interface
policy = json.loads((here/'policy.NOT_ISSUED.json').read_bytes())
context = json.loads((here/'context.NOT_ISSUED.json').read_bytes())
observations = json.loads((here/'observations.json').read_bytes())
material = context['material_projection']
grammar = interface.grammar(material['feature_scope'], expression_v3=True, prospective=True)
expected = ['material_projection:initial_worker',
            'material_projection:prompt_resource_or_utf16_bound:utf8=31216/27000:argv_utf16=34353/30000']
calls = [lambda: projection.build_initial_material_request(policy, 1, context, observations, grammar),
         lambda: projection.compose_material_request(policy, 1, context, observations, grammar,
             material, context['material_initial']['projection_reference'], 'material_initial')]
for call, reason in zip(calls, expected):
    try:
        call()
    except ValueError as exc:
        assert str(exc) == reason, str(exc)
        print(reason)
    else:
        raise AssertionError('Expected known counterexample')
print('2 real-input preflight failures reproduced; Provider=0; dispatch=0')
