"""Offline temporary-root fixtures only; no SSH, Drive, launchctl or model."""
import base64
import json
from pathlib import Path
import plistlib
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import probe


def validate_meta(value):
    if value.get('mission') != probe.MISSION or type(value.get('revision')) is not int:
        raise ValueError('fixture schema')


def validate_payload(raw):
    value = json.loads(raw.decode().splitlines()[0][len('<!-- quant-handoff '):-4])
    validate_meta(value)
    return value


class ReadbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.mission = self.root / 'mission'
        self.k = self.mission / 'knowledge'
        self.revision = 714
        meta = {'mission': probe.MISSION, 'revision': self.revision}
        self.payload = ('<!-- quant-handoff ' + json.dumps(meta) + ' -->\nCURRENT SANITIZED PAYLOAD\n').encode()
        self.put('knowledge/latest_handoff.md', self.payload)
        self.manifest = dict(meta, documents=[{'path': 'latest_handoff.md', 'key': 'latest_handoff',
            'sha256': probe.sha(self.payload), 'drive_file_id': 'fixture_file_id_123'}])
        self.put('knowledge/publication.json', self.manifest)
        raw = self.put('knowledge-closure-new/source.json', {'public_fact': True})
        self.checkpoint = {'mission': probe.MISSION, 'schema': 'mission-knowledge-index/v1',
            'entries': [{'role': 'source_record', 'path': 'knowledge-closure-new/source.json',
                         'sha256': probe.sha(raw), 'recorded_at': '2026-09-20T00:00:00Z'}]}
        self.put('knowledge/delivery-checkpoint.json', self.checkpoint)
        self.proof = {'mission': probe.MISSION, 'canonical': False, 'readback_verified': True,
            'projection_revision': self.revision, 'documents': [{'key': 'latest_handoff',
            'file_id': 'fixture_file_id_123', 'sha256': probe.sha(self.payload),
            'revision': self.revision, 'readback_verified': True, 'outcome': 'DEDUP_NOOP'}]}
        self.put('knowledge/native-publication/publication-last-verified.json', self.proof)
        self.put('knowledge/native-publication/consumer-state.json', dict(self.proof,
            status='VERIFIED', revision=self.revision, observed_at=10, credential_generation=['SECRET'], token='SECRET'))
        self.entry = self.root / 'mirror.md'
        self.mirror = self.payload + b'\nManaged reconciliation footer\n'
        self.entry.write_bytes(self.mirror)
        self.state = {'remote_revision': self.revision, 'remote_sha256': probe.sha(self.payload),
                      'entry_sha256': probe.sha(self.mirror), 'last_verified_check': '2026-09-20T00:00:00Z'}
        self.put('knowledge/runtime/pull-state.json', self.state)
        self.put('knowledge/runtime/last-run.json', dict(self.state, status='UNCHANGED', token='SECRET'))
        self.put('knowledge/runtime/return-summary.json', {'ignored': 'SECRET'})
        self.put('knowledge/mac_handoff_pull.py', b'# fixture only\n')
        self.plist = self.root / 'Library/LaunchAgents' / (probe.LABEL + '.plist')
        self.plist.parent.mkdir(parents=True)
        self.plist.write_bytes(plistlib.dumps({'Label': probe.LABEL, 'RunAtLoad': True, 'StartInterval': 600,
            'ProgramArguments': ['/fixture/python', str(self.k / 'mac_handoff_pull.py')],
            'EnvironmentVariables': {'PRIVATE': 'SECRET'}}))

    def put(self, name, obj):
        raw = obj if isinstance(obj, bytes) else json.dumps(obj).encode()
        path = self.mission / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
        return raw

    def hub(self):
        return probe.hub_snapshot(self.mission, validate_payload, validate_meta)

    def launch(self, args, **kwargs):
        self.assertEqual(args[:2], ['/bin/launchctl', 'print'])
        self.assertNotIn('kickstart', args)
        return SimpleNamespace(returncode=0, stdout=' state = waiting\n runs = 30\n last exit code = 0\n secret = SECRET\n', stderr='SECRET')

    def mac(self, hub=None, runner=None):
        hub = hub or self.hub()
        return probe.mac_snapshot(self.mission, self.entry, self.root, self.payload, hub['bound'], runner or self.launch)

    def test_current_arbitrary_revision_exact_separate_binding(self):
        hub = self.hub()
        result = probe.assemble(hub, self.mac(hub), probe.anchors(self.k))
        self.assertEqual(hub['bound']['revision'], self.revision)
        self.assertTrue(result['recorded_cloud_and_current_mirror_match_bound_revision'])
        self.assertFalse(hub['cloud_native_readback']['new_google_get_performed'])
        self.assertEqual(hub['source_references'][0]['matches_declared'], True)

    def test_no_raw_payload_secrets_config_or_errors_in_saved_projection(self):
        result = probe.assemble(self.hub(), self.mac(), probe.anchors(self.k))
        raw = json.dumps(result)
        for forbidden in ('SECRET', 'CURRENT SANITIZED PAYLOAD', '_payload_b64', 'credential_generation', 'EnvironmentVariables'):
            self.assertNotIn(forbidden, raw)

    def test_cloud_old_revision_is_not_current_readback(self):
        self.proof['projection_revision'] -= 1
        self.proof['documents'][0]['revision'] -= 1
        self.put('knowledge/native-publication/publication-last-verified.json', self.proof)
        hub = self.hub()
        self.assertEqual(hub['cloud_native_readback']['status'], 'RECORDED_OTHER_REVISION')
        self.assertFalse(probe.assemble(hub, self.mac(), probe.anchors(self.k))['recorded_cloud_and_current_mirror_match_bound_revision'])

    def test_cloud_current_revision_wrong_hash_not_verified(self):
        self.proof['documents'][0]['sha256'] = '0' * 64
        self.put('knowledge/native-publication/publication-last-verified.json', self.proof)
        self.assertEqual(self.hub()['cloud_native_readback']['status'], 'STABLE_RECEIPT_HASH_MISMATCH')

    def test_wrong_destination_and_duplicate_rows_reject(self):
        hub = self.hub()
        self.proof['documents'][0]['file_id'] = 'foreign'
        self.assertEqual(probe.receipt_binding(self.proof, hub['bound']), 'RECEIPT_DESTINATION_MISMATCH')
        self.proof['documents'] *= 2
        self.assertEqual(probe.receipt_binding(self.proof, hub['bound']), 'RECEIPT_DOCUMENT_SCOPE_MISMATCH')

    def test_source_changes_during_load_are_bound_not_false_current(self):
        def advancing(raw):
            value = validate_payload(raw)
            self.manifest['revision'] += 1
            self.put('knowledge/publication.json', self.manifest)
            return value
        hub = probe.hub_snapshot(self.mission, advancing, validate_meta)
        result = probe.assemble(hub, self.mac(hub), probe.anchors(self.k))
        self.assertFalse(hub['source_scope_stable'])
        self.assertEqual(result['source_scope'], 'SOURCE_ADVANCED_OR_CHANGED_DURING_COLLECTION')
        self.assertFalse(result['recorded_cloud_and_current_mirror_match_bound_revision'])

    def test_checkpoint_changes_between_hub_and_mac_are_not_false_failure(self):
        hub = self.hub()
        self.checkpoint['entries'] = []
        self.put('knowledge/delivery-checkpoint.json', self.checkpoint)
        result = probe.assemble(hub, self.mac(hub), probe.anchors(self.k))
        self.assertEqual(result['source_scope'], 'SOURCE_ADVANCED_OR_CHANGED_DURING_COLLECTION')
        self.assertEqual(result['mac']['payload_parity'], 'BOUND_PAYLOAD_MATCHES_ONCE')

    def test_native_receipt_changes_during_read_are_reported(self):
        original = probe.source_refs
        def advance(*args):
            self.proof['projection_revision'] += 1
            self.put('knowledge/native-publication/publication-last-verified.json', self.proof)
            return original(*args)
        with patch.object(probe, 'source_refs', advance):
            self.assertEqual(self.hub()['cloud_native_readback']['status'], 'RECEIPT_CHANGED_DURING_READ')

    def test_mac_older_revision_is_lag_not_integrity_claim(self):
        self.state['remote_revision'] -= 1
        self.put('knowledge/runtime/pull-state.json', self.state)
        self.assertEqual(self.mac()['payload_parity'], 'MIRROR_OTHER_REVISION')

    def test_mac_changes_during_probe_are_reported_not_failure(self):
        def advance(args, **kwargs):
            self.put('knowledge/runtime/pull-state.json', dict(self.state, remote_revision=self.revision + 1))
            return self.launch(args, **kwargs)
        self.assertEqual(self.mac(runner=advance)['payload_parity'], 'MIRROR_CHANGED_DURING_READ')

    def test_mac_current_wrong_hash_and_duplicate_payload_fail(self):
        self.entry.write_bytes(self.payload + self.payload)
        self.state['entry_sha256'] = probe.sha(self.entry.read_bytes())
        self.put('knowledge/runtime/pull-state.json', self.state)
        self.assertEqual(self.mac()['payload_parity'], 'BOUND_PAYLOAD_MISMATCH')
        self.state['entry_sha256'] = '0' * 64
        self.put('knowledge/runtime/pull-state.json', self.state)
        self.assertEqual(self.mac()['payload_parity'], 'MANAGED_ENTRY_HASH_MISMATCH')

    def test_launchagent_state_not_equated_to_natural_trigger(self):
        mac = self.mac()
        self.assertTrue(mac['launchagent']['loaded'])
        self.assertTrue(mac['launchagent']['references_owned_pull_script'])
        self.assertEqual(mac['launchagent']['trigger_origin'], 'NOT_PROVEN')
        self.assertFalse(mac['continuous_unattended_sync_proven'])

    def test_missing_or_malformed_receipt_does_not_hide_other_scopes(self):
        self.put('knowledge/native-publication/publication-last-verified.json', b'{broken')
        hub = self.hub()
        self.assertEqual(hub['cloud_native_readback']['status'], 'NO_VERIFIED_RECEIPT')
        self.assertEqual(self.mac(hub)['payload_parity'], 'BOUND_PAYLOAD_MATCHES_ONCE')

    def test_symlink_large_file_and_out_of_scope_index_rejected(self):
        link = self.root / 'link'
        link.symlink_to(self.entry)
        self.assertEqual(probe.observation(link)[0]['status'], 'UNREADABLE')
        large = self.root / 'large'
        large.write_bytes(b'x' * (probe.LIMIT + 1))
        self.assertEqual(probe.observation(large)[0]['status'], 'UNREADABLE')
        self.checkpoint['entries'][0]['path'] = '../secrets.json'
        self.put('knowledge/delivery-checkpoint.json', self.checkpoint)
        self.assertEqual(self.hub()['source_references'][0]['status'], 'REFERENCE_SCOPE_REJECTED')

    def test_snapshot_does_not_mutate_any_input(self):
        paths = [p for p in self.root.rglob('*') if p.is_file()]
        before = {str(p): p.read_bytes() for p in paths}
        self.hub()
        self.mac()
        self.assertEqual(before, {str(p): p.read_bytes() for p in paths})


if __name__ == '__main__':
    unittest.main()
