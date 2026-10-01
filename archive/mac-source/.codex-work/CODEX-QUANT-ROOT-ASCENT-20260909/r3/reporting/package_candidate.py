"""Produce an exact unified integration diff and source-bound Builder receipt, locally only."""
import ast
import difflib
import hashlib
import json
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import operating_report as report
import reporting_snapshot as provider

BASE = Path(__file__).resolve().parent


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    pins = json.loads((BASE/'preimage_pins.json').read_bytes())
    assert all(pins['graph']['new_module_absence'].values()), 'NEW_TARGET_ALREADY_EXISTS'
    old = (BASE/'preimages/10_scripts/daily_report_v6.py').read_text()
    generate_anchor = 'def generate(output: Path, drilldown: Path) -> None:\n'
    main_anchor = '''def main() -> int:
    parser = argparse.ArgumentParser()
    date = datetime.now(BJT).strftime("%Y%m%d")
    parser.add_argument("--output", default=str(REPORTS / f"daily_report_{date}.md"))
    parser.add_argument("--drilldown", default=str(REPORTS / f"daily_report_{date}_drilldown.md"))
    args = parser.parse_args()
    generate(Path(args.output), Path(args.drilldown))
    print(args.output)
    return 0
'''
    assert old.count(generate_anchor) == 1 and old.count(main_anchor) == 1
    updated = old.replace(generate_anchor, generate_anchor+
        '    from operating_report import generate as generate_operating\n'
        '    return generate_operating(ROOT, output=output)\n'
        '    # Retired legacy body retained for historical code review only.\n')
    updated = updated.replace(main_anchor, 'def main() -> int:\n'
                              '    from operating_report import main as operating_main\n'
                              '    return operating_main()\n')
    targets = {
        '10_scripts/daily_report_v6.py': updated,
        '10_scripts/daily_report.sh': (BASE/'daily_report.sh').read_text(),
        '09_configs/hermes/scripts/daily_report_deliver_existing.sh': (BASE/'daily_report_deliver_existing.sh').read_text(),
        '10_scripts/reporting_snapshot.py': (BASE/'reporting_snapshot.py').read_text(),
        '10_scripts/operating_report.py': (BASE/'operating_report.py').read_text(),
    }
    diff, manifest = [], {}
    for name, candidate in targets.items():
        preimage = BASE/'preimages'/name
        before = preimage.read_text() if preimage.exists() else ''
        if preimage.exists():
            assert sha(before.encode()) == pins['sources'][name]['sha256'], name
        manifest[name] = {'preimage_sha256': sha(before.encode()) if preimage.exists() else None,
                          'requires_absent': not preimage.exists(), 'candidate_sha256': sha(candidate.encode())}
        diff.extend(difflib.unified_diff(before.splitlines(True), candidate.splitlines(True),
                    fromfile='a/'+name if preimage.exists() else '/dev/null', tofile='b/'+name))
        if name.endswith('.py'):
            ast.parse(candidate, filename=name)
    patch_text = ''.join(diff)
    (BASE/'integration.patch').write_text(patch_text)
    # Apply only inside a disposable LOCAL replica, never to the Hub or original R2.
    with tempfile.TemporaryDirectory(dir=BASE) as name:
        root = Path(name)
        for target in targets:
            source = BASE/'preimages'/target
            if source.exists():
                destination = root/target
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(source.read_bytes())
        subprocess.run(['git', 'apply', '--check', str(BASE/'integration.patch')], cwd=root, check=True)
        subprocess.run(['git', 'apply', str(BASE/'integration.patch')], cwd=root, check=True)
        for target, item in manifest.items():
            assert sha((root/target).read_bytes()) == item['candidate_sha256']
    data = json.loads((BASE/'fresh_snapshot.json').read_bytes())
    sample = report.project_report(data, as_of=data['window']['end'], generated_at=data['source_observed_at'])
    sample['validation_scope'] = 'HISTORICAL_WINDOW_SHADOW_NO_SEND_NOT_NATURAL_ACCEPTANCE'
    (BASE/'example_report.json').write_bytes(provider.json_bytes(sample))
    (BASE/'example_report.md').write_text(report.render_markdown(sample))
    result = subprocess.run(['python3', '-B', '-m', 'unittest', '-v', 'test_reporting.py'],
                            cwd=BASE, capture_output=True, text=True)
    receipt = {'created_at': datetime.now(timezone.utc).isoformat(), 'role': 'BUILDER_ONLY',
               'registry_role': 'HISTORICAL_ATTACHMENT', 'overall_status': 'PARTIAL_NOT_ACCEPTED',
               'deployed': False, 'qq_sent': False, 'independent_acceptance': False,
               'natural_morning_acceptance': False, 'hub_writes': False, 'targets': manifest,
               'integration_patch_sha256': sha(patch_text.encode()), 'preimage_pins_sha256': sha((BASE/'preimage_pins.json').read_bytes()),
               'test_exit_code': result.returncode, 'test_output': result.stderr,
               'artifacts': {n: sha((BASE/n).read_bytes()) for n in
                             ['reporting_snapshot.py', 'operating_report.py', 'test_reporting.py', 'fresh_snapshot.json',
                              'example_report.json', 'example_report.md', 'legacy_recovery_fixture_receipt.json', 'README.md', 'API.md']}}
    for name in ['previous_window_hook.patch', 'previous_window_hook_receipt.json']:
        if (BASE/name).exists():
            receipt['artifacts'][name] = sha((BASE/name).read_bytes())
    for path in BASE.rglob('*manifest*.json'):
        if json.loads(path.read_bytes()).get('registry_role') not in ['PACKAGE_MANIFEST_DEPENDENCY', 'HISTORICAL_ATTACHMENT']:
            raise RuntimeError('UNSAFE_REGISTRY_MANIFEST: '+str(path))
    receipt['manifest_reverse_scan'] = 'PASS_NO_UNCLASSIFIED_MANIFESTS'
    (BASE/'builder_receipt.json').write_bytes(provider.json_bytes(receipt))
    print(json.dumps({k:v for k,v in receipt.items() if k != 'test_output'}, indent=2))
    if result.returncode:
        raise SystemExit(result.stderr)


if __name__ == '__main__':
    main()
