"""Rebuild exact source bytes only; no source execution, scope change or install."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess


def collect(archive, repo, read_archive=None):
    read_archive = read_archive or (lambda relative: (archive / relative).read_bytes())
    mapping = json.loads(read_archive('SOURCE_MAPPING.json'))
    profile = json.loads(read_archive('binding/consumer_migration_scope.json'))
    pins = profile['replacement_source_pins']
    rows = mapping['scope28_dependencies']
    if len(rows) != 28 or {r['name'] for r in rows} != set(pins):
        raise ValueError('scope28_mapping_set')
    outputs = {}
    for row in rows:
        name = row['name']
        if Path(name).name != name or not name.endswith('.py') or row['expected_sha256'] != pins[name]:
            raise ValueError('scope28_name_or_pin')
        if row['archived_new_path']:
            relative = Path(row['archived_new_path']).relative_to(mapping['namespace'])
            if '..' in relative.parts:
                raise ValueError('archive_path_escape')
            data = read_archive(str(relative))
        else:
            ref = row['exact_repo_reuse']
            if not ref or ref['commit'] != mapping['repo_preimage_commit']:
                raise ValueError('exact_repository_source_missing:' + name)
            blob = subprocess.check_output(['git', '-C', str(repo), 'rev-parse',
                                            ref['commit'] + ':' + ref['path']],
                                           env=dict(os.environ, GIT_OPTIONAL_LOCKS='0')).decode().strip()
            if blob != ref['git_blob_id']:
                raise ValueError('repository_blob_binding_changed')
            data = subprocess.check_output(['git', '-C', str(repo), 'cat-file', 'blob', blob],
                                           env=dict(os.environ, GIT_OPTIONAL_LOCKS='0'))
        if hashlib.sha256(data).hexdigest() != pins[name]:
            raise ValueError('source_pin_mismatch:' + name)
        outputs[name] = data
    return outputs


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', required=True, type=Path)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--verify-only', action='store_true')
    group.add_argument('--out', type=Path)
    args = parser.parse_args()
    archive, repo = Path(__file__).resolve().parent, args.repo.resolve()
    source = collect(archive, repo)
    if args.out is not None:
        out = args.out.absolute()
        if '..' in out.parts:
            raise ValueError('parent_traversal_output_forbidden')
        if any(p.is_symlink() for p in (out, *out.parents)) or out.exists():
            raise ValueError('fresh_nonalias_output_required')
        if out.is_relative_to(repo) or out.is_relative_to(archive) or str(out).startswith(('/opt/', '/etc/', '/run/')):
            raise ValueError('independent_nonproduction_output_required')
        out.mkdir(mode=0o700)
        for name, data in source.items():
            with (out / name).open('xb') as stream:
                stream.write(data)
    print(json.dumps({'exact_source_files': len(source), 'bytes': sum(map(len, source.values())),
                      'qualification': 'source28 bytes only; no imports, installation, RUN grant or runtime assertion',
                      'written': args.out is not None}, indent=2))


if __name__ == '__main__':
    main()
