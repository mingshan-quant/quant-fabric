#!/usr/bin/env python3
"""Read a final merged installation tree; write DISABLED pins only in staging.

Never writes the target root, starts Hermes, or changes a program/cron/task.
Main supplies the reviewed standing-authority/data/seed references once.
"""
import argparse
import json
from pathlib import Path
import sys

BASE = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE / 'candidate'))
import research_governance_consumer as g


def prepare(root, template):
    root = Path(root).resolve()
    candidate = json.loads(json.dumps(template))
    candidate['enabled'] = False
    names = [p.name for p in (BASE / 'candidate').glob('*.py')]
    candidate['code_sha256'] = {name: g.sha(g.scoped(root, '10_scripts/' + name, ['10_scripts'])) for name in sorted(names)}
    candidate['main_controller_pins'] = g.controller_pin_snapshot(root)
    path = root / '09_configs/research_programs_v1.json'
    programs = g.read_json(path) if path.exists() else {'programs': []}
    refs = [r for r in programs['programs'] if r.get('enabled')]
    if len(refs) > 1:
        raise ValueError('multiple_current_programs')
    for ref in refs:
        source = g.scoped(root, ref['path'], ['09_configs', '04_reports', '11_packages'])
        if g.sha(source) != ref['sha256'] or g.read_json(source).get('sample_class') != g.SAMPLE:
            raise ValueError('current_program_pin_or_scope_invalid')
    candidate['integration_observation'] = {'programs': refs, 'not_an_enabled_binding': True}
    candidate['integration_status'] = 'DISABLED_FINAL_MERGED_PINS_FOR_MAIN_REVIEW'
    return candidate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--template', type=Path, default=BASE / 'policy.template.json')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    output.relative_to(BASE)
    if output.is_relative_to(args.root.resolve()):
        raise ValueError('output_must_not_be_inside_inspected_installation')
    g.atomic(output, prepare(args.root, g.read_json(args.template)))
    print(json.dumps({'status': 'DISABLED_CANDIDATE_ONLY', 'path': str(output), 'sha256': g.sha(output)}))


if __name__ == '__main__':
    main()
