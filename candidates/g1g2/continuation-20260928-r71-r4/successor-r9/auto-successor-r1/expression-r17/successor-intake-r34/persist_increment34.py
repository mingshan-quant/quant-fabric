"""Small candidate custody package; never signs, deploys or grants resources."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import tarfile

HERE = Path(__file__).resolve().parent
BASE = HERE.parent
SHA = lambda raw: hashlib.sha256(raw).hexdigest()


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def build():
    now = datetime.now(timezone.utc)
    out = BASE / 'delivery-r34' / now.strftime('%Y%m%dT%H%M%SZ')
    out.mkdir(parents=True, exist_ok=False)
    files = []
    folders = ('settlement-effective-decisions-r32', 'predecessor-custody-r33', 'successor-intake-r34')
    for folder in folders:
        for path in sorted((BASE / folder).rglob('*')):
            if not path.is_file() or '__pycache__' in path.parts or path.suffix == '.pyc':
                continue
            if path.resolve() != path or path.stat().st_size > 2097152:
                raise ValueError('physical_small_candidate:' + str(path))
            raw = path.read_bytes()
            files.append(dict(path=str(path.relative_to(BASE)), sha256=SHA(raw), bytes=len(raw)))
    run = subprocess.run(['/opt/homebrew/bin/python3', '-B', '-m', 'unittest', '-v',
        'test_intake34', 'test_installed_sources34', 'test_qualification34'],
        cwd=HERE, capture_output=True, timeout=30)
    (out / 'builder-tests.stdout').write_bytes(run.stdout)
    (out / 'builder-tests.stderr').write_bytes(run.stderr)
    run.check_returncode()
    index = dict(schema_version='g1g2_scoped_candidate_custody_v1',
        mission='CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926',
        generated_at_utc=now.isoformat(), business_timezone='Asia/Shanghai',
        registry_role='DRAFT_PRE_FREEZE', independent_acceptance=False, production_deployed=False,
        model='gpt-6.1-sol', reasoning_effort='high', speed_requested='standard', speed_actual='NOT_VERIFIED',
        status='CANDIDATE_INTEGRATION_IN_PROGRESS_NOT_FORMAL_DELIVERY',
        prior_accepted_source=dict(manifest_sha256='7c6c178fd62d0c89bad3e98670bc4d3eea0f9e8c6cc80253e18afdb7ae0d415f',
            runtime_manifest_sha256='17f1c1b69bd44e546c25041a32b306b87f4370dc509fb25f75aaa93894dc0e1b',
            runtime_signature_sha256='ab3bc66592a974d99174d4ccd7395b29672a6bd485bf2db3e325ecb149b9f0f1'),
        effects=dict(new_allocation=False, new_model_proposal=False, economic_retry=False,
            source_qualification=False, refund=False, refill=False, promotion=False),
        tests=dict(exit_code=run.returncode, scope='52 local synthetic/mock tests; not genuine receiver qualification',
            stdout_sha256=SHA(run.stdout), stderr_sha256=SHA(run.stderr)),
        gaps=['R33 changed source closure not yet independently qualified/deployed',
            'R34 accepted receiver manifest and reviewed current template not yet produced',
            'original runner fresh-process intake/pack/qualifier boundaries not yet integrated',
            'same-logical-event append-only receiving revision not yet integrated',
            'no new finite allocation or autonomous next research claimed'],
        correction='Helmholtz bounded stop was Main deadline, not a human pause; its original report preserved',
        files=files)
    raw = encoded(index)
    (out / 'candidate-index.json').write_bytes(raw)
    archive = out / 'candidate-evidence.tar.gz'
    with tarfile.open(archive, 'w:gz') as tar:
        for row in files:
            path = BASE / row['path']
            if SHA(path.read_bytes()) != row['sha256']:
                raise ValueError('candidate_changed_during_archive')
            tar.add(path, arcname=row['path'], recursive=False)
        for name in ('candidate-index.json', 'builder-tests.stdout', 'builder-tests.stderr'):
            tar.add(out / name, arcname='custody/' + name, recursive=False)
    receipt = dict(out=str(out), index_sha256=SHA(raw), archive_sha256=SHA(archive.read_bytes()),
        archive_bytes=archive.stat().st_size, source_members=len(files),
        not_deployment=True, not_acceptance=True)
    (out / 'local-custody.json').write_bytes(encoded(receipt))
    print(json.dumps(receipt))


if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()
    build()
