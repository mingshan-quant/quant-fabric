"""Replay the original 26 synthetic STOP controls against exact archived daily Source."""
import ast
import importlib.util
import json
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('_native12_source',
    ROOT / 'tools/source_build/owned_v2/rebuild_native12_c298.py')
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
plan = b.make_plan(ROOT)
ref = plan['forward']['refs']['stop_transition_test']
raw = b.read_exact(ROOT, ref['path'], {k: ref[k] for k in ('bytes', 'sha256')})
tree = ast.parse(raw)
end = next(i for i, node in enumerate(tree.body) if isinstance(node, ast.Assign) and
           any(isinstance(target, ast.Name) and target.id == 'report' for target in node.targets))
with tempfile.TemporaryDirectory(prefix='native12-author-fixtures-') as tmp:
    folder = Path(tmp)
    path = folder / Path(ref['path']).name
    path.write_bytes(raw)
    (folder / 'research_daily_envelope_v1.R11.R8.Source.py').write_bytes(
        plan['sources']['research_daily_envelope_v1.py'])
    previous = tempfile.tempdir
    tempfile.tempdir = str(folder)
    try:
        env = {'__file__': str(path), '__name__': '_archived_author_STOP_controls'}
        exec(compile(ast.Module(body=tree.body[:end + 1], type_ignores=[]), str(path), 'exec'), env)
    finally:
        tempfile.tempdir = previous
    report = env['report']
    assert report['passed'] == 26 and report['failed'] == 0, report['checks']
    print(json.dumps({'author_controls_passed': 26, 'failed': 0,
                      'source_sha256': report['source_sha256'],
                      'authority_and_locks_are_synthetic_fixtures': True,
                      'production_Native_or_cost_acceptance': False}, sort_keys=True))
