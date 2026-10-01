"""Register immutable received sources through the existing knowledge index."""
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

from run_remote import HERE, SSH, remote

MISSION = 'CODEX-QUANT-ROOT-ASCENT-20260909'
LOCAL = HERE.parents[1]
SOURCE = LOCAL / 'knowledge-closure-20260912-received'
D = '/opt/quant-fabric/04_reports/' + MISSION
K = 'knowledge-closure-20260912-received-publication'
STAGE = HERE / K
VAULT = Path('/Users/dengmingshan/Desktop/明山的知识库日志obsidian/明山的知识库日志')
EXPECTED = {'owner-offline-source.txt': '09ac961f9438e6d831b543eb0234623a148f3ac4bb545425bc2711b9fc5cd5f8',
            'MISSION_R1.md': '283b4b1c0d1e3e07213bfe8ae1f1dc75b5ba8d7d3bbe44027cbdffea57394c68',
            'SOP_2.11.md': 'b15fd46c15f90fdffda3f1534f7bdae1f43d3956f56e25d32f7369a87fd061f4'}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def exclusive(path, raw):
    assert path.parent.resolve() == path.parent and not path.is_symlink()
    if path.exists():
        assert path.read_bytes() == raw, 'IDENTITY_COLLISION:' + str(path)
        return
    with path.open('xb') as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())


def json_file(name, value):
    exclusive(STAGE / name, (json.dumps(value, indent=2, ensure_ascii=False) + '\n').encode())


def main():
    assert LOCAL.name == MISSION
    STAGE.mkdir(exist_ok=True)
    if (STAGE / 'manifest.json').exists():
        raise RuntimeError('PUBLICATION_ALREADY_PREPARED; reconcile receipts, do not create another run')
    sys.path.insert(0, str(LOCAL / 'knowledge'))
    from publication_contract import scan
    at = datetime.datetime.now(datetime.timezone.utc).isoformat()
    refs = []
    for name, expected in EXPECTED.items():
        raw = (SOURCE / name).read_bytes()
        assert sha(raw) == expected
        scan(raw)
        refs.append({'key': MISSION.lower() + ':' + sha(raw),
                     'source_path': str(Path(D) / SOURCE.name / name), 'source_name': name,
                     'sha256': sha(raw), 'bytes': len(raw), 'canonical': False,
                     'status': 'PENDING_NOT_SENT', 'attempts': 0, 'drive_file_id': None,
                     'source_bytes_must_remain_unchanged': True})
    receipt_raw = (SOURCE / 'receipt.json').read_bytes()
    receipt = json.loads(receipt_raw)
    assert receipt['status'] == 'FULL_COMPONENTS_READ_AND_BYTE_VERIFIED'
    assert receipt['source_sha256'] == EXPECTED['owner-offline-source.txt']
    # The source-only mirror does not write the existing managed current note.
    archive = VAULT / '原始指令'
    archive.mkdir(exist_ok=True)
    mirrored = []
    labels = {'owner-offline-source.txt': '2026-09-12-离线补交原件',
              'MISSION_R1.md': '2026-09-12-集中工程Mission-R1', 'SOP_2.11.md': '2026-09-12-SOP-2.11'}
    for ref in refs:
        target = archive / (labels[ref['source_name']] + '-' + ref['sha256'][:12] + '.md')
        raw = (SOURCE / ref['source_name']).read_bytes()
        exclusive(target, raw)
        assert sha(target.read_bytes()) == ref['sha256']
        mirrored.append({'source_path': ref['source_path'], 'target': str(target),
                         'sha256': ref['sha256'], 'bytes': len(raw), 'readback_verified': True})
    index = '# 原始指令\n\n原文为只读审计镜像，不是新任务、运行队列或验收裁决。正文及换行字节不变。\n\n'
    index += ''.join('- [' + Path(x['target']).stem + '](' + Path(x['target']).name + ')\n' for x in mirrored)
    index += '\n[项目入口](../项目入口.md)\n'
    exclusive(archive / '2026-09-12-收件索引.md', index.encode())
    home = ('# 分布式量化协作组\n\n'
            '- [当前机器接棒与同步状态](CODEX-QUANT-ROOT-ASCENT-20260909.md)\n'
            '- [本轮 Mission 与 SOP 原始收件](原始指令/2026-09-12-收件索引.md)\n'
            '- [历史 R2 原始资料](QuantFabric-R2/INDEX.md)\n\n'
            '当前机器接棒由既有 Hub→Mac 拉取器单向维护。原文索引只引用审计副本；'
            'Google 上传、无人发布和 Mac 镜像分别取证。\n')
    home_created = not (VAULT / '项目入口.md').exists()
    if home_created:
        exclusive(VAULT / '项目入口.md', home.encode())
    else:
        # Never replace another writer's home note.
        assert (VAULT / '项目入口.md').read_bytes() == home.encode(), 'HOME_ALREADY_OWNED'
    json_file('mac-source-readback.json', {'mission': MISSION, 'at': at, 'status': 'SOURCE_MIRROR_READBACK_MATCH',
              'documents': mirrored, 'home': str(VAULT / '项目入口.md'), 'home_created': home_created,
              'home_sha256': sha((VAULT / '项目入口.md').read_bytes()), 'managed_current_note_changed': False,
              'google_readback': False, 'canonical_acceptance': False})
    pending = {'mission': MISSION, 'record_id': receipt['record_id'], 'at': at,
               'status': 'SOURCE_PUBLICATION_PENDING_AUTH_AND_COMPATIBLE_RECEIVER',
               'private_folder': '19r4lwCLfx6p9HggPqLWTmXv1kClrU70V', 'documents': refs,
               'existing_publication_manifest': D + '/knowledge/publication.json',
               'existing_index_role': 'google_upload',
               'runtime_manifest_unchanged': True,
               'consumer_constraints': ['native consumer currently permits only the single existing latest_handoff document',
                                        'source bytes have no sanitized-publication header and must not be rewritten to fake compatibility'],
               'automatic_source_upload_enabled': False,
               'next_receiver': 'same-Mission authorized Google connector when callable; existing publisher owner for any source-adapter change',
               'retry_condition': 'actual authorized connector availability or qualified offline-grant plus compatible original-source receiver',
               'dedup_rule': 'lookup mission/content sha256 identity; unknown upload outcome must reconcile before create',
               'backoff': 'no attempts while authorization absent; reuse existing bounded publisher backoff; no browser/token fallback',
               'new_scheduler': False, 'gpt_owned_navigation_write': False,
               'source_save_verified': True, 'session_upload': False, 'unattended_upload': False, 'target_readback': False}
    json_file('publication-manifest.json', pending)
    json_file('cloud-reference.json', {'mission': MISSION, 'at': at, 'status': pending['status'],
              'pending_manifest_path': str(Path(D) / K / 'publication-manifest.json'),
              'pending_manifest_sha256': sha((STAGE / 'publication-manifest.json').read_bytes()),
              'source_saved': True, 'session_connector_upload': False, 'hub_unattended_publication_proved': False,
              'target_readback': False, 'next_receiver': pending['next_receiver'], 'retry_condition': pending['retry_condition'],
              'supersedes_current_upload_claim_only': 'prior historical cloud receipts remain valid for their own objects'})
    json_file('coordination.json', {'mission': MISSION, 'record_id': receipt['record_id'], 'at': at,
              'status': 'OFFLINE_MISSION_RECEIVED_PRIOR_UNREAD_GAP_RESOLVED',
              'source_receipt': str(Path(D) / SOURCE.name / 'receipt.json'), 'source_receipt_sha256': sha(receipt_raw),
              'supersedes': receipt['supersedes_read_gap'], 'old_record_preserved': True,
              'next_receiver': 'same Mission main Builder; existing Hub knowledge observer and Mac mirror',
              'new_task': False, 'economic_budget_refill': False, 'canonical_acceptance': False,
              'google_status': pending['status'], 'owner_action_for_source_delivery': 'NONE',
              'scope': 'knowledge/capacity sidecar only; research/runtime/approval coordination belongs to main'})
    files = [{'path': p.name, 'sha256': sha(p.read_bytes()), 'bytes': p.stat().st_size} for p in sorted(STAGE.iterdir()) if p.is_file()]
    files.extend([{'path': '../' + SOURCE.name + '/' + name, 'sha256': sha((SOURCE / name).read_bytes()),
                   'bytes': (SOURCE / name).stat().st_size} for name in list(EXPECTED) + ['receipt.json']])
    json_file('manifest.json', {'mission': MISSION, 'at': at, 'files': files,
              'status': 'BUILDER_KNOWLEDGE_RECEIPT_SUCCESSOR_NOT_ACCEPTANCE'})
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode='w') as tar:
        for p in sorted(STAGE.iterdir()):
            tar.add(p, arcname=K + '/' + p.name, recursive=False)
    gate = ('test "$(hostname)" = cloud-hub-01 && '
            'test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/instance-id)" = i-j6c5p1lit9c8w4oq4wlr && '
            'test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/region-id)" = cn-hongkong && '
            'test "$(curl -fsS --max-time 3 http://100.100.100.200/latest/meta-data/eipv4)" = 47.239.19.85 && '
            'test ! -e ' + D + '/' + K + ' && tar -xf - --no-same-owner -C ' + D)
    subprocess.run(SSH + [gate], input=buf.getvalue(), check=True, timeout=30)
    print(json.dumps({'status': 'SOURCES_MIRRORED_AND_HUB_SUCCESSOR_STAGED', 'manifest_sha256': sha((STAGE / 'manifest.json').read_bytes())}))


if __name__ == '__main__':
    main()
