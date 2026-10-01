#!/usr/bin/env python3
"""Verify the frozen release; --output builds an isolated reproduction only.

Never rewrite hub_stage, the released patch, or Main's candidate. No Hub access.
"""
import argparse
import ast
import difflib
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
FROZEN_STAGE = HERE / 'hub_stage'
HISTORICAL_BASE = HERE / 'fixtures/observer_base_b9d17058.py.txt'
BASE_SHA = 'b9d17058046d4c32f3ce2c47644e7c635026a0187b509042ad6f33ced5bdd836'
FROZEN_MANIFEST_SHA = '61c32be7cd8859353f1ae4a00454d9d33c8e609d687220da46495bb89ae837cd'
SNIPPET_SHA = 'cfec0f281bc991f2ddd0ffa6afc0d8fb26aea162077992394a902f3e14b3685e'
PACKAGE = 'qf_knowledge_publication'
MODULES = {
    'publication_contract': PACKAGE + '.contract',
    'remote_handoff_reader': PACKAGE + '.reader',
    'marker_candidate': PACKAGE + '.native_backend',
}
FILES = {
    'observer_knowledge_projection.py': 'observer_knowledge_projection.py',
    'publication_contract.py': PACKAGE + '/contract.py',
    'remote_handoff_reader.py': PACKAGE + '/reader.py',
    'marker_candidate.py': PACKAGE + '/native_backend.py',
    'projection_publisher.py': PACKAGE + '/publisher.py',
}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class ScopedImports(ast.NodeTransformer):
    def visit_ImportFrom(self, node):
        if node.module in MODULES:
            node.module = MODULES[node.module]
        return node

    def visit_Import(self, node):
        for name in node.names:
            if name.name in MODULES:
                name.asname = name.asname or name.name
                name.name = MODULES[name.name]
        return node


def transformed(raw):
    tree = ScopedImports().visit(ast.parse(raw))
    ast.fix_missing_locations(tree)
    return ('#!/usr/bin/env python3\n' + ast.unparse(tree) + '\n').encode('ascii')


def frozen_manifest():
    path = FROZEN_STAGE / 'bundle_manifest.json'
    raw = path.read_bytes()
    if path.is_symlink() or sha(raw) != FROZEN_MANIFEST_SHA:
        raise ValueError('FROZEN_MANIFEST_IDENTITY_CONFLICT')
    return json.loads(raw)


def historical_patch(observer_base=HISTORICAL_BASE):
    observer_base = Path(observer_base)
    raw = observer_base.read_bytes()
    if observer_base.is_symlink() or sha(raw) != BASE_SHA:
        raise ValueError('OBSERVER_HOOK_REBASE_REQUIRED')
    manifest = frozen_manifest()
    if manifest['observer_base_sha256'] != BASE_SHA:
        raise ValueError('OBSERVER_HOOK_REBASE_REQUIRED')
    before = raw.decode('utf-8')
    anchor = '    print(json.dumps(result, indent=2, default=str))\n'
    if before.count(anchor) != 1 or "result['knowledge_publication']" in before:
        raise ValueError('OBSERVER_HOOK_REBASE_REQUIRED')
    snippet = (HERE / 'observer_epilogue.snippet').read_bytes()
    if sha(snippet) != SNIPPET_SHA:
        raise ValueError('FROZEN_SNIPPET_IDENTITY_CONFLICT')
    after = before.replace(anchor, snippet.decode('utf-8') + anchor)
    ast.parse(after)
    patch = ''.join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                    fromfile='a/observer_candidate_bridge.py', tofile='b/observer_candidate_bridge.py'))
    if (sha(after.encode()) != manifest['observer_staged_result_sha256']
            or sha(patch.encode()) != manifest['observer_hook_sha256']
            or (HERE / 'observer_epilogue.patch').read_bytes() != patch.encode()):
        raise ValueError('FROZEN_PATCH_IDENTITY_CONFLICT')
    return before, after, patch


def verify_frozen():
    manifest = frozen_manifest()
    historical_patch()
    for row in manifest['files']:
        path = FROZEN_STAGE / row['target']
        if (path.resolve() != path or not path.is_file()
                or sha(path.read_bytes()) != row['sha256']
                or oct(path.stat().st_mode & 0o777) != row['mode']):
            raise ValueError('FROZEN_PAYLOAD_IDENTITY_CONFLICT')
    return {'status': 'FROZEN_RELEASE_VERIFIED', 'written': False,
            'manifest_sha256': FROZEN_MANIFEST_SHA, 'file_count': len(manifest['files']),
            'historical_observer_sha256': BASE_SHA}


def build(directory=None, *, observer_base=HISTORICAL_BASE):
    if directory is None:
        raise ValueError('EXPLICIT_REPRODUCTION_DIRECTORY_REQUIRED')
    directory = Path(directory).absolute()
    if (directory == HERE or not directory.is_relative_to(HERE)
            or directory.resolve() != directory):
        raise ValueError('LOCAL_KNOWLEDGE_STAGE_ONLY')
    if directory.is_relative_to(FROZEN_STAGE) or directory.is_relative_to(HERE / 'fixtures'):
        raise ValueError('FROZEN_STAGE_WRITE_FORBIDDEN')
    # Authorize the historical base and all inputs before creating any output.
    before, after, patch = historical_patch(observer_base)
    verify_frozen()
    release = frozen_manifest()
    expected = {row['target']: row for row in release['files']}
    prepared = []
    for source, target in FILES.items():
        raw = (HERE / source).read_bytes()
        content = transformed(raw)
        row = expected['10_scripts/' + target]
        if sha(raw) != row['source_sha256'] or sha(content) != row['sha256']:
            raise ValueError('RELEASE_SOURCE_OR_TRANSFORM_CHANGED')
        prepared.append((source, target, raw, content))
    package = directory / '10_scripts' / PACKAGE
    if package.resolve() != package:
        raise ValueError('STAGE_SYMLINK_REJECTED')
    directory.mkdir(exist_ok=True)
    package.mkdir(parents=True, exist_ok=True)
    artifacts = []
    for source, target, raw, content in prepared:
        dest = directory / '10_scripts' / target
        if dest.is_symlink():
            raise ValueError('STAGE_SYMLINK_REJECTED')
        dest.write_bytes(content)
        dest.chmod(0o755 if source == 'observer_knowledge_projection.py' else 0o644)
        artifacts.append({'source': source, 'source_sha256': sha(raw),
                          'target': '10_scripts/' + target, 'sha256': sha(content),
                          'mode': oct(dest.stat().st_mode & 0o777)})
    init = package / '__init__.py'
    if init.is_symlink():
        raise ValueError('STAGE_SYMLINK_REJECTED')
    content = b'"""Private mission publication helpers; import performs no authorization."""\n'
    init.write_bytes(content)
    init.chmod(0o644)
    artifacts.append({'source': 'stage_hub_bundle.py:package_init',
                      'target': '10_scripts/' + PACKAGE + '/__init__.py',
                      'sha256': sha(content), 'mode': '0o644'})
    (directory / 'observer_epilogue.patch').write_text(patch)
    receipt = {'schema': 'quant-knowledge-hub-bundle/v1', 'local_stage_only': True,
               'hub_writes': 0, 'observer_modified': False,
               'observer_base_sha256': sha(before.encode()),
               'observer_hook_sha256': sha(patch.encode()),
               'observer_staged_result_sha256': sha(after.encode()),
               'builder_sha256': sha(Path(__file__).read_bytes()), 'files': artifacts,
               'reproduces_frozen_manifest_sha256': FROZEN_MANIFEST_SHA,
               'original_release_builder_sha256': release['builder_sha256']}
    (directory / 'bundle_manifest.json').write_text(json.dumps(receipt, sort_keys=True, indent=2) + '\n')
    return receipt


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, help='Explicit local reproduction directory; frozen stage is forbidden')
    args = parser.parse_args()
    print(json.dumps(build(args.output) if args.output else verify_frozen(), sort_keys=True))
