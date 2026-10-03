#!/usr/bin/env python3
"""Validate fixed remote custody using the existing contract without staging."""
import argparse
import hashlib
import importlib.util
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

META = '27e3a48cefeaae11e03b12fd52c3f89f1900ef7b'
MANIFEST = 'evidence/source24-next-review-20261003/engineering-custody-manifest.json'
PIN = 'b875f6f6e2b82838ba3259dc65adffc7193a56ebf15b0dbf07442258c64e4e1e'


class ReadOnlyGit:
    def run(self, *args, check=True, limit=2000000):
        if args[0] not in ('show', 'rev-parse', 'merge-base'):
            raise ValueError('read_only_git')
        result = subprocess.run(['git', *args], capture_output=True, timeout=5)
        if len(result.stdout) > limit or (check and result.returncode):
            raise ValueError('bounded_git_read')
        return result.returncode, result.stdout

    def blob(self, commit, path):
        return self.run('show', commit+':'+path)[1]

    def ancestor(self, first, second):
        return self.run('merge-base', '--is-ancestor', first, second, check=False)[0] == 0


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--destination', type=Path, required=True)
    args = parser.parse_args()
    spec = importlib.util.spec_from_file_location('custody_contract', 'tools/hub_github_delivery.py')
    contract = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(contract)
    git = ReadOnlyGit()
    manifest = json.loads(git.blob(META, MANIFEST))
    doc = dict(schema='quant-fabric/github-delivery-request/1', repository=contract.REPO,
               repository_id=contract.REPO_ID, task_id=manifest['task_id'],
               scope='engineering_custody_only', production_execution=False,
               branch='codex/source24-loader-offline-20261003', commit=META,
               manifest_path=MANIFEST, manifest_sha256=PIN)
    contract.request(doc, [doc['branch']])
    raw, files, source = contract.validate_packet(git, doc)
    if len(files) != 16 or sum(map(len, files.values())) != 66124:
        raise ValueError('fixed_payload_size')
    rows = []
    for entry in manifest['files']:
        previous = git.blob(entry['original_commit'], entry['original_path'])
        blob = git.run('rev-parse', entry['original_commit']+':'+entry['original_path'], limit=100)[1].decode().strip()
        if previous != files[entry['path']] or blob != entry['original_blob_id']:
            raise ValueError('original_custody_copy_changed')
        rows.append(dict(path=entry['path'], original_blob_id=blob, bytes=len(previous),
                         sha256=hashlib.sha256(previous).hexdigest(), original_bytes_equal=True))
    receipt = dict(schema='source24-fixed-next-review-custody-validation/1',
                   observed_at_utc=datetime.now(timezone.utc).isoformat(),
                   request=doc, delivery_identity=contract.digest(contract.encode(doc)),
                   packet_commit=source, members=rows, total_bytes=66124,
                   maximum_path_length=max(map(len, files)),
                   status='EXISTING_CUSTODY_CONTRACT_PASS_NOT_HUB_RECEIVED',
                   real_Hub_reception=False, formal_acceptance=False, paid_calls=0,
                   Worker_runs=0, request002_release=False)
    args.destination.parent.mkdir(parents=True, exist_ok=True)
    if args.destination.exists():
        raise ValueError('do_not_replace_fixed_validation')
    args.destination.write_text(json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2)+'\n')
    print(json.dumps({k: receipt[k] for k in ('status', 'delivery_identity', 'total_bytes', 'maximum_path_length')}))


if __name__ == '__main__':
    main()
