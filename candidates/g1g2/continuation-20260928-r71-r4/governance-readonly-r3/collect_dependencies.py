#!/usr/bin/env python3
"""Observe a bounded AST import closure. Never execute collected native sources."""
import argparse
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('window_helpers', HERE / 'governance_window.py')
W = importlib.util.module_from_spec(spec)
spec.loader.exec_module(W)


def literal_pins(raw):
    tree = ast.parse(raw)
    names = {'AFTER', 'BEFORE', 'PROTECTED'}
    result, symbols = {}, {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            name = node.targets[0].id
            if name in {'GOV', 'SUPPLY', 'NEW'}:
                symbols[name] = ast.literal_eval(node.value)
            if name in names:
                W.require(isinstance(node.value, ast.Dict), 'literal_pin_dictionary_required')
                result[name] = {symbols[key.id] if isinstance(key, ast.Name) else ast.literal_eval(key):
                                ast.literal_eval(value) for key, value in zip(node.value.keys, node.value.values)}
    W.require(set(result) == names, 'reviewed_tool_literal_pins_required')
    return result


def collect(scripts, candidate_dir, candidates, seeds, material, max_files=128):
    W.require(1 <= max_files <= 128 and scripts.is_absolute()
              and scripts.resolve(strict=True) == scripts, 'bounded_physical_scripts_prefix')
    queue = []
    for row in seeds.values():
        path = Path(row['path'])
        expected = material.get(path.name, row['sha256']) if path.parent == scripts else row['sha256']
        W.pinned(path, expected)
        # Trace identities stay pinned; only candidate imports seed this preflight.
    queue.extend(scripts / name for name in candidates)
    seen, files, edges = {}, {}, []
    while queue:
        path = queue.pop(0)
        if str(path) in seen:
            continue
        W.require(len(seen) < max_files, 'AST_closure_file_bound_exceeded')
        candidate = path.parent == scripts and path.name in candidates
        source = candidate_dir / path.name if candidate else path
        W.require(source.resolve(strict=True) == source and source.is_file(), 'nonphysical_AST_source')
        raw = source.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if candidate:
            W.require(digest == candidates[path.name], 'candidate_source_changed')
        seen[str(path)] = digest
        if not candidate and path.parent == scripts:
            files[path.name] = {'path': str(path), 'sha256': digest}
        tree = ast.parse(raw, filename=str(source))
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split('.')[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                W.require(node.level == 0, 'relative_import_requires_explicit_package_review:' + str(source))
                if node.module:
                    imports.add(node.module.split('.')[0])
        for name in sorted(imports):
            W.require(name.isidentifier(), 'invalid_local_module_name')
            target = scripts / (name + '.py')
            if target.name in candidates or os.path.lexists(target):
                W.require(target.name in candidates or target.resolve(strict=True) == target, 'local_import_symlink')
                edges.append({'from': str(path), 'to': str(target)})
                queue.append(target)
            else:
                W.require(not os.path.lexists(scripts / name), 'local_package_requires_explicit_review:' + name)
    # Re-read every observed source; no drift is absorbed into the manifest.
    for path, digest in seen.items():
        original = Path(path)
        source = candidate_dir / original.name if original.parent == scripts and original.name in candidates else original
        W.pinned(source, digest)
    return files, edges


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for flag in ('root', 'candidate-dir', 'governance-tool', 'trace', 'trace-sha256', 'output'):
        p.add_argument('--' + flag, required=True)
    args = p.parse_args()
    root = Path(args.root)
    W.require(root.is_absolute() and root.resolve(strict=True) == root, 'physical_root')
    pins = literal_pins(W.pinned(Path(args.governance_tool), W.GOVERNANCE_SHA))
    trace = json.loads(W.pinned(Path(args.trace), args.trace_sha256))
    W.require(not trace['parse_errors'] and trace['api_main_reaches_material'], 'invalid_original_trace')
    W.require(set(pins['AFTER']) == W.NAMES, 'candidate_scope')
    material = pins['PROTECTED'] | {'research_development_supply.py': pins['BEFORE']['research_development_supply.py']}
    files, edges = collect(root / '10_scripts', Path(args.candidate_dir), pins['AFTER'], trace['records'], material)
    value = {'schema_version': 'governance_candidate_import_closure_v1',
        'scripts_prefix': str(root / '10_scripts'), 'original_trace': {'path': args.trace, 'sha256': args.trace_sha256},
        'candidate_hashes': pins['AFTER'], 'governance_tool_sha256': W.GOVERNANCE_SHA,
        'files': files, 'edges': edges, 'max_ast_files': 128, 'source_execution': False,
        'scope': 'candidate-rooted static absolute imports; original trace identities verified separately; dynamic imports not claimed complete', 'acceptance': False}
    output = Path(args.output)
    site = root / '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/governance-site-r4'
    W.require(output.is_absolute() and output.parent.resolve(strict=True) == site
              and output.parent == site and not os.path.lexists(output), 'new_governance_site_observation_required')
    raw = (json.dumps(value, sort_keys=True, indent=2) + '\n').encode()
    with output.open('xb') as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    fd = os.open(output.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    print(json.dumps({'path': str(output), 'sha256': hashlib.sha256(raw).hexdigest(),
                      'observed_files': len(files), 'source_execution': False, 'acceptance': False}))


if __name__ == '__main__':
    main()
