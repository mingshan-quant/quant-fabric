import copy
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import observer_knowledge_projection as k
import publication_contract as c

HERE = Path(__file__).resolve().parent
NOW = datetime(2026, 9, 9, 7, 20, tzinfo=timezone.utc)


class ProjectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=HERE / 'runtime', prefix='projection-test-')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.out = self.root / k.OUTPUT_REL
        self.out.mkdir(parents=True)
        self.program = {'schema_version': 'governed_research_program_v1',
                        'program_id': 'carry-cashflow-development-20260909-v4', 'owner_contract': k.MISSION,
                        'sample_class': 'DEVELOPMENT_EXPOSED_NOT_INDEPENDENT_OOS', 'research_only': True,
                        'no_real_funds': True, 'no_automatic_promotion': True,
                        'expires_at': (NOW + timedelta(days=1)).isoformat()}
        self.state = {'schema_version': 'governed_research_program_v1', 'task_owner': 'observer_candidate_bridge',
                      'generated_at': NOW.isoformat(), 'programs': [{'program_id': self.program['program_id'],
                      'status': 'WAIT_RESULT_CUSTODY_OR_REPAIR', 'evidence': {}}]}
        self.release = {'worker_version': 'V1.1.23.103', 'package_hash': 'a' * 64, 'source_hash': 'b' * 64}
        self.save()
        content = (c.HEADER + json.dumps(k.base_meta(1)) + ' -->\n# Main approved WIP\n').encode()
        (self.out / 'latest_handoff.md').write_bytes(content)
        (self.out / 'publication.json').write_bytes(k.json_bytes(k.make_manifest(content)))

    def put(self, relative, value):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(k.json_bytes(value))

    def save(self):
        self.program_rel = '11_packages/research_programs/' + self.program['program_id'] + '/program.json'
        self.put(self.program_rel, self.program)
        self.registry = {'schema_version': 'governed_research_program_registry_v1', 'programs': [
            {'enabled': True, 'path': self.program_rel, 'sha256': c.digest((self.root / self.program_rel).read_bytes())}]}
        self.put(k.REGISTRY_REL, self.registry)
        self.put(k.STATE_REL, self.state)
        self.put(k.RELEASE_REL, self.release)

    def project(self):
        return k.project_status(self.root, NOW)

    def commit(self, **kwargs):
        return k.commit_projection(self.out, self.project(), **kwargs)

    def test_real_shapes_and_main_engineering_history(self):
        p = self.project()
        self.assertEqual(p['payload']['program_state_status'], 'WAIT_RESULT_CUSTODY_OR_REPAIR')
        result = self.commit()
        self.assertEqual(result['revision'], 2)
        raw = (self.out / 'latest_handoff.md').read_text()
        self.assertIn('07:12 UTC', raw)
        self.assertIn('pandas ms/us timestamp-unit compatibility, with no result export', raw)
        self.assertIn('fixed historical report', raw)
        self.assertIn('not the current queue', raw)
        self.assertEqual(c.load_projection(self.out / 'publication.json')[0]['revision'], 2)

    def test_registered_v5_and_v104_without_code_change(self):
        self.program['program_id'] = 'carry-cashflow-development-20260909-v5'
        self.state['programs'][0]['program_id'] = self.program['program_id']
        self.release['worker_version'] = 'V1.1.23.104'
        self.save()
        p = self.project()['payload']
        self.assertTrue(p['program_id'].endswith('-v5'))
        self.assertEqual(p['release_manifest_identity']['worker_version'], 'V1.1.23.104')

    def test_registry_v5_stale_v4_is_not_relabelled(self):
        self.program['program_id'] = 'carry-cashflow-development-20260909-v5'
        self.save()
        p = self.project()['payload']
        self.assertEqual(p['program_state_status'], 'WAIT_FOR_MATCHING_PROGRAM_STATE')
        self.assertIsNone(p['evidence_reference_count'])
        self.assertTrue(p['program_state_stale'])
        self.commit()

    def test_fresh_registry_v5_then_v6_and_old_cache_boundary(self):
        self.program['program_id'] = 'carry-cashflow-development-20260909-v5'
        self.state['programs'][0]['program_id'] = self.program['program_id']
        self.release['worker_version'] = 'V1.1.23.104'
        self.save()
        first = self.commit()
        self.assertEqual(first['revision'], 2)
        self.program['program_id'] = 'carry-cashflow-development-20260909-v6'
        self.save()
        self.assertEqual(self.project()['payload']['program_state_status'], 'WAIT_FOR_MATCHING_PROGRAM_STATE')
        second = self.commit()
        self.assertEqual(second['revision'], 3)
        self.state['programs'][0].update(program_id=self.program['program_id'], status='READY')
        self.put(k.STATE_REL, self.state)
        projection = self.project()
        self.assertTrue(projection['payload']['program_id'].endswith('-v6'))
        self.assertEqual(projection['payload']['program_state_status'], 'READY')
        self.assertEqual(self.commit()['revision'], 4)
        self.assertEqual(self.commit()['status'], 'DEDUP_NOOP')

    def test_same_program_spec_rebinding_read_fresh(self):
        old = self.project()['payload']['program_spec_sha256']
        self.program['unpublished_review_note'] = 'PRIVATE_SENTINEL'
        self.save()
        new = self.project()
        self.assertNotEqual(new['payload']['program_spec_sha256'], old)
        self.assertNotIn('PRIVATE_SENTINEL', json.dumps(new))

    def test_old_context_transaction_recovers_before_new_context(self):
        old = self.project()
        old['payload']['schema'] = 'quant-knowledge-status-projection/v1'
        for key in k.V2_KEYS:
            old['payload'].pop(key)
        old['payload']['main_context_version'] = '20260909-carry-pre-engine-failure-v1'
        old['semantic_sha256'] = k.semantic_sha(old['payload'])
        def fault(stage):
            if stage == 'after_document': raise RuntimeError('old renderer interrupted')
        with self.assertRaises(RuntimeError): k.commit_projection(self.out, old, fault)
        result = self.commit()
        self.assertTrue(result['recovered_transaction'])
        self.assertEqual(result['revision'], 3)
        self.assertIn('pandas ms/us', (self.out / 'latest_handoff.md').read_text())
        self.assertEqual(self.commit()['status'], 'DEDUP_NOOP')

    def test_unapproved_history_rejected(self):
        value = self.project()
        value['payload']['main_context_version'] = 'PRIVATE_SENTINEL'
        value['semantic_sha256'] = k.semantic_sha(value['payload'])
        with self.assertRaisesRegex(c.ContractError, '^MAIN_CONTEXT_NOT_APPROVED$'): k.render(value, 2)

    def test_missing_state_visible(self):
        (self.root / k.STATE_REL).unlink()
        self.assertEqual(self.project()['payload']['program_state_status'], 'MISSING_PROGRAM_STATE')

    def test_exact_mission_owner_required(self):
        self.program['owner_contract'] = 'other'
        self.save()
        with self.assertRaisesRegex(c.ContractError, 'PROGRAM_OWNER'): self.project()

    def test_other_program_family_same_mission_is_authorized_by_registry(self):
        self.program['program_id'] = 'typed-development-route-v1'
        self.state['programs'][0]['program_id'] = self.program['program_id']
        self.save()
        p = self.project()
        self.assertEqual(p['payload']['program_id'], 'typed-development-route-v1')
        self.assertEqual(self.commit()['status'], 'UPDATED')
        self.assertEqual(self.commit()['status'], 'DEDUP_NOOP')

    def test_safe_id_does_not_authorize_foreign_mission(self):
        self.program['program_id'] = 'typed-development-route-v1'
        self.program['owner_contract'] = 'OTHER-MISSION'
        self.save()
        with self.assertRaisesRegex(c.ContractError, 'PROGRAM_OWNER'): self.project()

    def test_id_format_does_not_allow_paths_or_unbounded_text(self):
        for name in ('../escape', 'a/b', 'a.b', 'x' * 97, 'PRIVATE SENTINEL'):
            self.registry['programs'][0]['path'] = '11_packages/research_programs/' + name + '/program.json'
            self.put(k.REGISTRY_REL, self.registry)
            with self.assertRaisesRegex(c.ContractError, 'REFERENCE_SCOPE'): self.project()

    def test_same_mission_still_requires_schema_and_research_boundaries(self):
        for key, value in [('schema_version', 'other'), ('research_only', False),
                           ('no_real_funds', False), ('no_automatic_promotion', False),
                           ('sample_class', 'CANONICAL_ACCEPTED')]:
            with self.subTest(key=key):
                original = self.program[key]
                self.program[key] = value
                self.save()
                with self.assertRaisesRegex(c.ContractError, 'PROGRAM_OWNER'): self.project()
                self.program[key] = original

    def test_registry_hash_binding(self):
        (self.root / self.program_rel).write_bytes(k.json_bytes(dict(self.program, research_only=False)))
        with self.assertRaisesRegex(c.ContractError, 'SPEC_HASH'): self.project()

    def test_two_active_programs_rejected(self):
        self.registry['programs'] *= 2
        self.put(k.REGISTRY_REL, self.registry)
        with self.assertRaisesRegex(c.ContractError, 'ONE_ACTIVE'): self.project()

    def test_registry_traversal_rejected(self):
        self.registry['programs'][0]['path'] = '../program.json'
        self.put(k.REGISTRY_REL, self.registry)
        with self.assertRaisesRegex(c.ContractError, 'REFERENCE_SCOPE'): self.project()

    def test_private_unknown_fields_and_evidence_paths_omitted(self):
        self.state['programs'][0]['evidence'] = {'PRIVATE_PATH': {'raw': 'PRIVATE_SENTINEL'}}
        self.state['programs'][0]['next_consumer'] = 'PRIVATE_SENTINEL'
        self.release.update(download_url='PRIVATE_SENTINEL', credential_delivery_contract='PRIVATE_SENTINEL')
        self.save()
        p = self.project()
        self.assertNotIn('PRIVATE', json.dumps(p))
        self.assertNotIn('PRIVATE', k.render(p, 2).decode())
        self.assertEqual(p['payload']['evidence_reference_count'], 1)

    def test_clock_only_dedup_preserves_body_and_manifest_mtime(self):
        self.commit()
        paths = [self.out / 'latest_handoff.md', self.out / 'publication.json']
        before = [(p.read_bytes(), p.stat().st_mtime_ns) for p in paths]
        self.state['generated_at'] = (NOW - timedelta(seconds=20)).isoformat()
        self.put(k.STATE_REL, self.state)
        self.assertEqual(self.commit()['status'], 'DEDUP_NOOP')
        self.assertEqual(before, [(p.read_bytes(), p.stat().st_mtime_ns) for p in paths])

    def test_semantic_change_increments_once(self):
        self.commit()
        self.state['programs'][0]['status'] = 'WAIT_IN_FLIGHT'
        self.put(k.STATE_REL, self.state)
        self.assertEqual(self.commit()['revision'], 3)
        self.assertEqual(self.commit()['revision'], 3)

    def test_stale_transition_is_semantic(self):
        self.commit()
        self.state['generated_at'] = (NOW - timedelta(seconds=1801)).isoformat()
        self.put(k.STATE_REL, self.state)
        self.assertEqual(self.commit()['revision'], 3)

    def test_future_timestamp_publishes_invalid_cache(self):
        self.state['generated_at'] = (NOW + timedelta(seconds=61)).isoformat()
        self.put(k.STATE_REL, self.state)
        self.assertEqual(self.project()['payload']['program_state_status'], 'CACHE_RECORD_INVALID')
        self.assertTrue(self.commit()['readback_verified'])

    def test_invalid_version_or_hash_rejected(self):
        self.release['worker_version'] = 'PRIVATE_SENTINEL'
        self.put(k.RELEASE_REL, self.release)
        with self.assertRaisesRegex(c.ContractError, 'VERSION_INVALID'): self.project()

    def test_version_output_size_bounded(self):
        self.release['worker_version'] = 'V1.' + '1' * 10000
        self.put(k.RELEASE_REL, self.release)
        with self.assertRaisesRegex(c.ContractError, 'VERSION_INVALID'): self.project()

    def test_unknown_status_not_echoed(self):
        self.state['programs'][0]['status'] = 'PRIVATE_SENTINEL'
        self.put(k.STATE_REL, self.state)
        projection = self.project()
        self.assertEqual(projection['payload']['program_state_status'], 'UNKNOWN_CACHED_SELECTOR_STATE')
        self.assertNotIn('PRIVATE_SENTINEL', k.render(projection, 2).decode())
        self.assertTrue(self.commit()['readback_verified'])

    def test_legitimate_cooldown_terminal_and_recovery_states(self):
        for status in ('WAIT_TRANSPORT_RETRY_COOLDOWN', 'RECOVERY_UNKNOWN', 'expired',
                       'completed', 'success', 'failed', 'partial', 'rejected',
                       'cancelled', 'superseded', 'archived', 'PROGRAM_COMPLETE', 'BUDGET_COMPLETE'):
            with self.subTest(status=status):
                self.state['programs'][0]['status'] = status
                self.put(k.STATE_REL, self.state)
                self.assertEqual(self.project()['payload']['program_state_status'], status.upper())
                self.assertTrue(self.commit()['readback_verified'])
                self.assertEqual(self.commit()['status'], 'DEDUP_NOOP')

    def test_cached_ready_does_not_override_expiry(self):
        self.state['programs'][0]['status'] = 'READY'
        self.program['expires_at'] = (NOW + timedelta(seconds=1)).isoformat()
        self.save()
        before = self.project()
        self.assertEqual(before['payload']['program_expiry_status'], 'VALID_AT_PROJECTION')
        k.commit_projection(self.out, before)
        after = k.project_status(self.root, NOW + timedelta(seconds=1))
        self.assertEqual(after['payload']['program_state_status'], 'READY')
        self.assertFalse(after['payload']['program_state_stale'])
        self.assertEqual(after['payload']['program_expiry_status'], 'EXPIRED')
        self.assertEqual(k.commit_projection(self.out, after)['revision'], 3)
        self.assertIn('does not\noverride EXPIRED', k.render(after, 3).decode())

    def test_unknown_expiry_no_source_text(self):
        for expiry in (None, 'PRIVATE_SENTINEL', '2026-09-09T08:00:00'):
            self.program['expires_at'] = expiry
            self.save()
            p = self.project()
            self.assertEqual(p['payload']['program_expiry_status'], 'EXPIRY_UNKNOWN')
            self.assertIsNone(p['payload']['program_expires_at'])
            self.assertNotIn('PRIVATE_SENTINEL', k.render(p, 2).decode())

    def test_no_active_registry_does_not_reuse_old_ready(self):
        for refs in ([], [dict(self.registry['programs'][0], enabled=False)]):
            self.registry['programs'] = refs
            self.put(k.REGISTRY_REL, self.registry)
            p = self.project()['payload']
            self.assertEqual(p['program_state_status'], 'NO_ACTIVE_PROGRAM')
            self.assertEqual(p['program_expiry_status'], 'NOT_APPLICABLE')
            self.assertIsNone(p['program_id'])
            self.assertTrue(self.commit()['readback_verified'])

    def test_unknown_cache_missing_evidence_or_time_is_visible(self):
        for row in ({'status': 'recovery-future-PRIVATE_SENTINEL'}, {'status': ['PRIVATE_SENTINEL']}):
            self.state['programs'][0] = dict(row, program_id=self.program['program_id'])
            self.put(k.STATE_REL, self.state)
            p = self.project()
            self.assertEqual(p['payload']['program_state_status'], 'CACHE_RECORD_INVALID')
            self.assertIsNone(p['source_generated_at'])
            self.assertNotIn('PRIVATE_SENTINEL', k.render(p, 2).decode())
            self.assertTrue(self.commit()['readback_verified'])

    def test_invalid_state_json_or_schema_is_visible(self):
        for content in (b'{bad PRIVATE_SENTINEL', b'{"schema_version":"PRIVATE_SENTINEL"}',
                        b'{"programs":[],"programs":[]}'):
            (self.root / k.STATE_REL).write_bytes(content)
            self.assertEqual(self.project()['payload']['program_state_status'], 'CACHE_INPUT_INVALID')
            self.assertTrue(self.commit()['readback_verified'])

    def test_scope_explicit_not_all_future_programs(self):
        p = self.project()
        self.assertEqual(p['payload']['coverage'], 'CURRENT_MISSION_REGISTRY_PROGRAMS_ONLY')
        self.assertIn('not all future missions', k.render(p, 2).decode())
        self.assertIn('ID syntax is not authorization', k.render(p, 2).decode())

    def test_frozen_v1_revision_three_render_unchanged(self):
        receipt = json.loads((HERE / 'runtime/final-observer-stage.json').read_text())
        self.assertEqual(c.digest(k.render(receipt['projection'], 3)),
                         'ff6fc5f4a0fe2bd8a30c596525971eafe3e33f3df06f24295aab8d5e02e4f73f')

    def test_previous_v2_coverage_pending_transaction_recovers(self):
        old = self.project()
        old['payload']['coverage'] = 'CURRENT_MISSION_CARRY_FAMILY_ONLY'
        old['semantic_sha256'] = k.semantic_sha(old['payload'])
        def fault(stage):
            if stage == 'after_document': raise RuntimeError('old coverage interrupted')
        with self.assertRaises(RuntimeError): k.commit_projection(self.out, old, fault)
        result = self.commit()
        self.assertEqual(result['revision'], 3)
        self.assertTrue(result['recovered_transaction'])
        self.assertIn('ID syntax is not authorization', (self.out / 'latest_handoff.md').read_text())

    def test_oversize_fifo_and_symlink(self):
        path = self.root / k.STATE_REL
        path.write_bytes(b'x' * 65537)
        with self.assertRaises(c.ContractError): self.project()
        path.unlink(); os.mkfifo(path)
        with self.assertRaises(c.ContractError): self.project()
        path.unlink(); path.symlink_to(self.root / k.RELEASE_REL)
        with self.assertRaises(c.ContractError): self.project()

    def test_duplicate_json_keys(self):
        (self.root / k.REGISTRY_REL).write_text('{"programs":[],"programs":[]}')
        with self.assertRaisesRegex(c.ContractError, 'DUPLICATE_JSON_KEY'): self.project()

    def test_input_replaced_during_read_rejected(self):
        original = k.read_bytes
        calls = []
        def read(path, limit=65536):
            raw = original(path, limit)
            if Path(path) == self.root / k.RELEASE_REL and not calls:
                calls.append(1)
                self.state['programs'][0]['status'] = 'READY'
                self.put(k.STATE_REL, self.state)
            return raw
        with patch.object(k, 'read_bytes', read):
            with self.assertRaisesRegex(c.ContractError, 'INPUT_CHANGED'): self.project()

    def test_recovery_each_persisted_boundary(self):
        for stage in ('after_journal', 'after_document', 'after_manifest', 'before_journal_remove'):
            with self.subTest(stage=stage):
                self.state['programs'][0]['status'] = ('READY' if self.state['programs'][0]['status'] != 'READY' else 'WAIT_IN_FLIGHT')
                self.put(k.STATE_REL, self.state)
                before_rev = k.current_publication(self.out)[1]['revision']
                def fault(actual):
                    if actual == stage: raise RuntimeError('injected interruption')
                with self.assertRaises(RuntimeError): self.commit(fault=fault)
                result = self.commit()
                self.assertEqual(result['revision'], before_rev + 1)
                self.assertTrue(result['recovered_transaction'])
                self.assertFalse((self.out / 'runtime/observer-publication-pending.json').exists())
                c.load_projection(self.out / 'publication.json')

    def test_mixed_pair_fails_closed_until_reconciled(self):
        def fault(stage):
            if stage == 'after_document': raise RuntimeError('stop')
        with self.assertRaises(RuntimeError): self.commit(fault=fault)
        with self.assertRaises(c.ContractError): c.load_projection(self.out / 'publication.json')
        self.assertEqual(self.commit()['revision'], 2)

    def test_recovery_finishes_even_if_new_registry_missing(self):
        def fault(stage):
            if stage == 'after_document': raise RuntimeError('stop')
        with self.assertRaises(RuntimeError): self.commit(fault=fault)
        (self.root / k.REGISTRY_REL).unlink()
        with self.assertRaises(FileNotFoundError): k.run(self.root, self.out, True)
        self.assertEqual(c.load_projection(self.out / 'publication.json')[0]['revision'], 2)
        self.assertFalse((self.out / 'runtime/observer-publication-pending.json').exists())

    def test_external_edit_not_overwritten_by_recovery(self):
        def fault(stage):
            if stage == 'after_journal': raise RuntimeError('stop')
        with self.assertRaises(RuntimeError): self.commit(fault=fault)
        path = self.out / 'latest_handoff.md'
        changed = path.read_bytes() + b'Main changed this.\n'
        path.write_bytes(changed)
        with self.assertRaisesRegex(c.ContractError, 'DOCUMENT_CONFLICT'): self.commit()
        self.assertEqual(path.read_bytes(), changed)

    def test_foreign_journal_and_extra_payload_refused(self):
        def fault(stage):
            if stage == 'after_journal': raise RuntimeError('stop')
        with self.assertRaises(RuntimeError): self.commit(fault=fault)
        path = self.out / 'runtime/observer-publication-pending.json'
        journal = json.loads(path.read_text()); journal['mission'] = 'other'
        path.write_bytes(k.json_bytes(journal))
        with self.assertRaisesRegex(c.ContractError, 'TRANSACTION_REJECTED'): self.commit()
        p = self.project(); p['payload']['raw'] = 'PRIVATE'
        with self.assertRaisesRegex(c.ContractError, 'ALLOWLIST'): k.render(p, 2)

    def test_unknown_manifest_ref_cannot_expand_writer(self):
        path = self.out / 'publication.json'
        manifest = json.loads(path.read_text())
        manifest['documents'][0]['path'] = 'other.md'
        path.write_bytes(k.json_bytes(manifest))
        with self.assertRaisesRegex(c.ContractError, 'EXACT_HANDOFF'): self.commit()

    def test_writer_lock_and_symlink_output(self):
        with k.writer(self.out):
            with self.assertRaisesRegex(c.ContractError, 'WRITER_BUSY'): self.commit()
        link = self.root / 'output-link'; link.symlink_to(self.out)
        with self.assertRaises(c.ContractError): k.commit_projection(link, self.project())

    def test_cli_real_local_apply_and_noop(self):
        command = [sys.executable, '-B', str(HERE / 'observer_knowledge_projection.py'), '--root', str(self.root), '--apply']
        first = subprocess.run(command, capture_output=True, text=True, timeout=8)
        second = subprocess.run(command, capture_output=True, text=True, timeout=8)
        self.assertEqual(first.returncode, 0, first.stdout)
        self.assertEqual(second.returncode, 0, second.stdout)
        self.assertEqual(json.loads(first.stdout)['status'], 'UPDATED')
        self.assertEqual(json.loads(second.stdout)['status'], 'DEDUP_NOOP')

    def test_default_inspect_does_not_write(self):
        before = sorted((str(p.relative_to(self.root)), p.read_bytes()) for p in self.root.rglob('*') if p.is_file())
        result = k.run(self.root, self.out)
        after = sorted((str(p.relative_to(self.root)), p.read_bytes()) for p in self.root.rglob('*') if p.is_file())
        self.assertEqual(result['status'], 'INSPECTED_READ_ONLY')
        self.assertEqual(before, after)

    def test_actual_process_exit_then_new_process_reconciliation(self):
        self.state['generated_at'] = datetime.now(timezone.utc).isoformat()
        self.put(k.STATE_REL, self.state)
        code = ('import os,sys; from pathlib import Path; import observer_knowledge_projection as k; '
                'root=Path(sys.argv[1]); out=root/k.OUTPUT_REL; '
                'k.commit_projection(out,k.project_status(root),'
                'fault=lambda stage: os._exit(77) if stage=="after_document" else None)')
        crashed = subprocess.run([sys.executable, '-B', '-c', code, str(self.root)],
                                 cwd=HERE, capture_output=True, timeout=8)
        self.assertEqual(crashed.returncode, 77)
        with self.assertRaises(c.ContractError): c.load_projection(self.out / 'publication.json')
        command = [sys.executable, '-B', str(HERE / 'observer_knowledge_projection.py'), '--root', str(self.root), '--apply']
        recovered = subprocess.run(command, capture_output=True, text=True, timeout=8)
        self.assertEqual(recovered.returncode, 0, recovered.stdout)
        result = json.loads(recovered.stdout)
        self.assertTrue(result['recovered_transaction'])
        self.assertEqual(result['revision'], 2)
        self.assertFalse((self.out / 'runtime/observer-publication-pending.json').exists())


if __name__ == '__main__':
    unittest.main()
