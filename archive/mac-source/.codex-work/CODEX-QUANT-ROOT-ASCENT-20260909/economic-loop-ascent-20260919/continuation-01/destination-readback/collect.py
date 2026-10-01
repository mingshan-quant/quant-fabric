#!/usr/bin/env python3
"""Main-invoked read-only collection. No publish, pull, refresh or index write."""
import argparse
import base64
import importlib.util
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
import probe

HERE = Path(__file__).resolve().parent
C = HERE.parent
MISSION_DIR = C.parents[1]
REMOTE_MISSION = '/opt/quant-fabric/04_reports/' + probe.MISSION
ENTRY = Path('/Users/dengmingshan/Desktop/明山的知识库日志obsidian/明山的知识库日志') / (probe.MISSION + '.md')


def context():
    spec = importlib.util.spec_from_file_location('readback_guarded_context', C / 'context.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--collect', action='store_true', help='Read current targets; writes only a receipt in this folder')
    args = parser.parse_args()
    if not args.collect:
        parser.error('--collect is required; no targets were contacted')
    source = (HERE / 'probe.py').read_text()
    ctx = context()
    remote = "\n" + source + "\nsys.path.insert(0, '/opt/quant-fabric/10_scripts')\nfrom qf_knowledge_publication.contract import validate_document, metadata_valid\n"
    result = {'schema': 'qf-destination-readback/v1', 'mission': probe.MISSION, 'observed_at': probe.now()}
    try:
        hub = ctx.run(remote + 'print(json.dumps(hub_snapshot(' + repr(REMOTE_MISSION) + ', validate_document, metadata_valid)))\n', limit=40)
        payload = base64.b64decode(hub.pop('_payload_b64') or '', validate=True)
        mac = probe.mac_snapshot(MISSION_DIR, ENTRY, Path.home(), payload, hub.get('bound'))
        final = ctx.run('\n' + source + '\nprint(json.dumps(anchors(Path(' + repr(REMOTE_MISSION) + ") / 'knowledge')))\n", limit=30)
        result = probe.assemble(hub, mac, final)
        result['guarded_context'] = {'path': str(C / 'context.py'), 'sha256': probe.sha((C / 'context.py').read_bytes()),
                                     'host_identity_verified_for_both_reads': True}
    except Exception as exc:
        # context.run exceptions can include SSH stderr: never serialize that text.
        result.update(status='COLLECTION_INCOMPLETE', error_class=type(exc).__name__,
                      production_mutations=False, model_calls=0)
    result['collector_sources'] = {p.name: probe.sha(p.read_bytes()) for p in (HERE / 'collect.py', HERE / 'probe.py')}
    directory = HERE / 'receipts'
    directory.mkdir(exist_ok=True)
    target = directory / (probe.datetime.now(probe.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    raw = (json.dumps(result, ensure_ascii=True, sort_keys=True, indent=2) + '\n').encode()
    with target.open('xb') as stream:
        stream.write(raw)
    print(json.dumps({'receipt': str(target), 'sha256': probe.sha(raw), 'status': result.get('status', result.get('source_scope')),
                      'bound_revision': result.get('hub', {}).get('bound'), 'cloud': result.get('hub', {}).get('cloud_native_readback', {}).get('status'),
                      'mac': result.get('mac', {}).get('payload_parity')}))
    return 2 if result.get('status') == 'COLLECTION_INCOMPLETE' else 0


if __name__ == '__main__':
    raise SystemExit(main())
