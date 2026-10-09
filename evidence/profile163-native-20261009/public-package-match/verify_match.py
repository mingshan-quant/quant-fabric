"""Offline byte/source replay only; no network or imported package code."""
import ast
import base64
import hashlib
import io
import json
from pathlib import Path
import tarfile

BASE = Path(__file__).resolve().parent
WORK = BASE.parents[1]
sha = lambda raw: hashlib.sha256(raw).hexdigest()


def main():
    body = (BASE/'0.2.0-rc.2.package.json').read_bytes()
    assert len(body) == 7333
    assert sha(body) == '0a85203e3e907dd2e3bec34324a2494758ca6cdee234b07090a7c8df0b11acac'
    archive = (BASE/'0.2.0-rc.2.tgz').read_bytes()
    metadata = json.loads((BASE/'0.2.0-rc.2.metadata.json').read_bytes())
    assert hashlib.sha1(archive).hexdigest() == metadata['dist']['shasum']
    assert 'sha512-'+base64.b64encode(hashlib.sha512(archive).digest()).decode() == metadata['dist']['integrity']
    with tarfile.open(fileobj=io.BytesIO(archive), mode='r:gz') as bundle:
        assert bundle.extractfile('package/package.json').read() == body
    collection_path = WORK/'budget100-continuation/profile163-once/COLLECT_20261009T150311Z.json'
    collected = json.loads(collection_path.read_bytes())
    original = collected['reports'][0]['raw_utf8'].encode()
    assert sha(original) == collected['reports'][0]['declared_sha256']
    observation = json.loads(original)['attestation']['installation_observations']['package']
    assert observation['sha256'] == sha(body) and observation['bytes'] == len(body)
    helper = WORK/'worker163-candidate/runtime/worker/deepseek_harness_canary.py'
    source = helper.read_bytes()
    assert sha(source) == '1c937abd84dac9ccbd4a5d9f82c900400a22f8ef203919098d82dea54d1129d5'
    fn = next(n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef) and n.name == '_routing_installation')
    gate = next(n for n in fn.body if isinstance(n, ast.If) and any(
        isinstance(c, ast.Constant) and c.value == 'INSTALLED_DSH_VERSION_OR_ENTRY_UNREVIEWED' for c in ast.walk(n)))
    app = json.loads(body)
    results = [eval(compile(ast.Expression(body=term), str(helper), 'eval'),
                    {'__builtins__': {}}, {'app': app}) for term in gate.test.values]
    assert results == [False, True, False]
    result = {'status': 'EXACT_CURRENT_PACKAGE_METADATA_VERSION_MISMATCH_PROVEN',
        'package_bytes': len(body), 'package_sha256': sha(body),
        'recovered_from_equal_official_bytes': {k: app[k] for k in ('name', 'version', 'bin')},
        'original_predicate_mismatch': dict(zip(('name', 'version', 'bin'), results)),
        'first_cause': 'ACTUAL_PACKAGE_VERSION_0.2.0-rc.2_VS_REVIEWED_0.1.5-rc.1',
        'source_line': gate.lineno, 'source_sha256': sha(source),
        'worker_original_evidence_sha256': sha(original),
        'archive_sha256': sha(archive), 'archive_registry_sha1_and_sha512_match': True,
        'package_raw_equal_archive_member': True, 'no_field_reconstruction_or_reserialization': True,
        'entry_file_bytes_compatibility': 'NOT_PROVEN_BY_PACKAGE_METADATA',
        'transitive_dependency_profile_compatibility': 'NOT_PROVEN',
        'publisher_signature_verified': False, 'installation_actor_or_time': 'NOT_ATTRIBUTED',
        'original_failure_overwritten': False, 'native_calls': 0, 'Provider_calls': 0}
    raw = (json.dumps(result, indent=2)+'\n').encode()
    with (BASE/'EXACT_GATE_REPLAY.json').open('xb') as stream:
        stream.write(raw)
    print(json.dumps({'sha256': sha(raw), 'bytes': len(raw), 'mismatch': result['original_predicate_mismatch']}))


if __name__ == '__main__':
    main()
