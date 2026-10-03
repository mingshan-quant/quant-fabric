"""Build an unsigned, read-only integration proposal; no receipt is required.

The output is not acceptance. Original Root/Registry acceptance is required by
the adapter before it selects the new intake/factory.
"""
import argparse
import hashlib
import json
from pathlib import Path

NAMESPACE = '04_reports/CODEX-QUANT-ROOT-ASCENT-20260909/g1g2-ascent-20260926/r71-integration/auto-successor-r1/expression-r17/successor-intake-r34/grammar-propagation-r4/loader-integration-r1'
ENGINEERING_SHA = '8fe5e454a36ffc50910c92951ef0d2f21fc5a6f69236d37285b6de8a259bf94b'
ENGINEERING_PATH = NAMESPACE.rsplit('/', 1)[0] + '/future-receiver-r7/freeze/successor11-terminal-r7-20261001/manifest.json'
FILES = {
    'source_factory': 'installed_sources34.py',
    'intake_helper': 'prepare_native_intake34.py',
    'qualification_adapter': 'qualification_adapter34.py',
    'custody_helper': 'loader_custody_helper.py',
    'caller': 'prewrite_r14.py',
}


def build(engineering_file, candidate_dir):
    raw = Path(engineering_file).read_bytes()
    if hashlib.sha256(raw).hexdigest() != ENGINEERING_SHA:
        raise ValueError('loader_binding_builder:original_engineering_pin')
    engineering = json.loads(raw)
    entries, rows = {}, []
    for key, name in FILES.items():
        source = Path(candidate_dir) / name
        if source.resolve() != source.absolute() or not source.is_file():
            raise ValueError('loader_binding_builder:physical_candidate:' + key)
        body = source.read_bytes()
        if len(body) > 131072:
            raise ValueError('loader_binding_builder:file_bound:' + key)
        entry = dict(path=NAMESPACE + '/' + name, sha256=hashlib.sha256(body).hexdigest())
        entries[key] = entry
        rows.append(dict(entry, bytes=len(body)))
    if entries['source_factory']['sha256'] != 'c367980c16a754e0eac664be6b2fe2a1cbe5a8052ebe9d7999c502c0d19c9def':
        raise ValueError('loader_binding_builder:exact_r2_factory')
    return dict(
        schema_version='qf_scoped_builder_delivery_v1',
        manifest_id='CODEX-QUANT-ROOT-ASCENT-20260909/source24-loader-integration-r1',
        task_id='CODEX-QUANT-ROOT-ASCENT-20260909',
        cloud_task_id='01a0fea2-92db-7268-a6ac-326d6661102f',
        builder='OpenAI Codex', status='PROPOSED_UNSIGNED',
        registry_role='CURRENT_FROZEN_DELIVERY',
        active_root_sha256=engineering['active_root_sha256'],
        scope='SOURCE24_LOADER_READ_ONLY_PREWRITE_V1',
        production_execution=False, transport_release=False, resource_reuse=False,
        new_allocation=False, resource_grant=False, candidate_deployed=False,
        economic_acceptance=False,
        original_engineering_manifest=dict(path=ENGINEERING_PATH, sha256=ENGINEERING_SHA),
        original_source_binding=engineering['finite_receiver_source_binding_v2'],
        loader_integration_files=entries, files=sorted(rows, key=lambda row: row['path']))


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--original-engineering', type=Path, required=True)
    parser.add_argument('--candidate-dir', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    body = encoded(build(args.original_engineering, args.candidate_dir))
    # Exclusive creation protects a previously reviewed proposal.
    with args.output.open('xb') as stream:
        stream.write(body)
    if args.output.read_bytes() != body:
        raise ValueError('loader_binding_builder:output_readback')
    print(json.dumps(dict(path=str(args.output), sha256=hashlib.sha256(body).hexdigest(),
                         bytes=len(body), accepted=False), sort_keys=True))


if __name__ == '__main__':
    main()
