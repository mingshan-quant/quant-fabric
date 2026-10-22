"""Run preserved author regressions with declared local Source-only fixtures."""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def builder():
    path = ROOT / 'tools/source_build/owned_v2/rebuild_RUN73.py'
    spec = importlib.util.spec_from_file_location('_RUN73_Source_builder', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def transform(text, changes):
    for row in changes:
        if text.count(row['before']) != row['count']:
            raise ValueError('RUN73_CI:undeclared_or_changed_original_transform')
        text = text.replace(row['before'], row['after'])
    return text


def main(case):
    b = builder()
    plan = b.make_plan(ROOT)
    refs = plan['forward']['refs']
    adapters = json.loads(b.checked(ROOT, refs['CI-adapters']['path'],
                                  {k: refs['CI-adapters'][k] for k in ('bytes', 'sha256')}))
    spec = adapters[case]
    source_ref = refs[spec['source_ref']]
    raw = b.checked(ROOT, source_ref['path'], {k: source_ref[k] for k in ('bytes', 'sha256')})
    text = transform(raw.decode(), spec['replacements'])
    with tempfile.TemporaryDirectory(prefix='qf-RUN73-author-') as directory:
        tmp = Path(directory).resolve(strict=True)
        scope = {'__name__': '__main__', '__file__': str(ROOT / source_ref['path'])}
        if case in ('held_claim', 'forward_prepare'):
            bundle = tmp / 'FROZEN_SOURCE_R2'
            bundle.mkdir()
            scope['FIXTURE_ROOT'] = bundle
            for name in ('research_deterministic_grant.py', 'qf_current_eligible_issuer_r8.py',
                         'research_program_controller.py'):
                (bundle / name).write_bytes(plan['sources'][name])
            fragment = refs['held-claim-author-fragment']
            (bundle / 'held_claim_context.fragment.Source.py').write_bytes(
                b.checked(ROOT, fragment['path'], {k: fragment[k] for k in ('bytes', 'sha256')}))
            if case == 'forward_prepare':
                old = spec['old_R1_derived_from_current_R2']
                before = transform(plan['sources']['research_deterministic_grant.py'].decode(),
                                   old['reverse_replacements']).encode()
                if b.pin(before) != {k: old[k] for k in ('bytes', 'sha256')}:
                    raise ValueError('RUN73_CI:original_R1_counterexample_whole_identity')
                (tmp / 'FROZEN_SOURCE_R1').mkdir()
                (tmp / 'FROZEN_SOURCE_R1/research_deterministic_grant.py').write_bytes(before)
        else:
            rebuilt = tmp / 'Source-only-RUN'
            b.rebuild(ROOT, rebuilt)
            scope['FIXTURE_RUN_ROOT'] = rebuilt
            scope['FIXTURE_GIT_BASELINE_CONTROLLER'] = ROOT / 'runtime/hub/research_program_controller.py'
        try:
            exec(compile(text, '<declared CI fixture:' + case + '>', 'exec'), scope)
        except SystemExit as exc:
            if exc.code not in (None, 0):
                raise
    print(json.dumps({'schema': 'RUN73_preserved_author_CI_execution_v1', 'case': case,
                      'original_author_source_sha256': hashlib.sha256(raw).hexdigest(),
                      'explicit_transform_count': len(spec['replacements']),
                      'Root_Windows_network_or_real_result_actions': False}, sort_keys=True))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('case', choices=['held_claim', 'forward_prepare', 'Controller'])
    main(parser.parse_args().case)
