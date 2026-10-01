import copy
import os
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import report_render_context as context
from support import LocalCase, freeze, load, rehash, sha, source_path, write


class ContextTests(LocalCase):
    def test_capture_binds_full_source_hashes_refs_and_observation(self):
        report = freeze(self.root, self.report)
        value = context.validate_render_context(report)
        self.assertEqual(value['schema'], context.SCHEMA)
        for key in ('consumer', 'lifecycle', 'pending', 'dispositions'):
            row = value['sources'][key]
            self.assertEqual(row['sha256'], sha(source_path(self.root, key).read_bytes()))
            self.assertEqual(row['path'], context.SOURCE_PATHS[key])
            self.assertEqual(row['observed_at'], self.report['generated_at'])
        self.assertEqual(value['sources']['token_metadata']['status'], 'NOT_NEEDED')
        self.assertEqual(context.publication_values(value)['credential_age_days'], 1.4)

    def test_utf8_notes_not_display_clipped_in_context(self):
        note = '\u5904\u7f6e\U0001f30d' * 1500
        write(source_path(self.root, 'dispositions'), {
            'schema': 'development_result_dispositions_v1', 'entries': {'task': {'note': note}}})
        report = freeze(self.root)
        self.assertEqual(report['render_context']['sources']['dispositions']['values']['entries']['task']['note'], note)

    def test_legacy_absence_is_distinct_from_malformed_context(self):
        self.assertIsNone(context.validate_render_context(self.report))
        for invalid in (None, {}, [], 'legacy', 1):
            with self.subTest(value=invalid), self.assertRaises(context.RenderContextError):
                context.validate_render_context(dict(self.report, render_context=invalid))

    def test_context_mutation_without_rehash_fails(self):
        report = freeze(self.root)
        report['render_context']['sources']['consumer']['values']['status'] = 'NOT_VERIFIED'
        with self.assertRaisesRegex(context.RenderContextError, 'HASH_MISMATCH'):
            context.validate_render_context(report)

    def test_rehashed_context_cannot_change_report_binding_or_version(self):
        for field, value in (('schema', 'operating_render_context_v999'), ('observed_at', '2020-01-01T00:00:00Z'),
                             ('scope', 'DELIVERY_RECEIPT'), ('binding', {})):
            report = freeze(self.root)
            report['render_context'][field] = value
            rehash(report)
            with self.subTest(field=field), self.assertRaises(context.RenderContextError):
                context.validate_render_context(report)

    def test_rehashed_malformed_values_fail_closed(self):
        for key, field, value in (('consumer', 'values', []), ('consumer', 'sha256', 'wrong'),
                                  ('pending', 'values', {'count': True, 'bytes': 0, 'oldest_age_days': None}),
                                  ('dispositions', 'path', '/opt/quant-fabric/arbitrary'),
                                  ('pending', 'observed_at', '2020-01-01T00:00:00Z'),
                                  ('consumer', 'status', 'MAYBE')):
            report = freeze(self.root)
            report['render_context']['sources'][key][field] = value
            rehash(report)
            with self.subTest(key=key, field=field), self.assertRaises(context.RenderContextError):
                context.validate_render_context(report)

    def test_source_missing_is_explicit_unknown(self):
        source_path(self.root, 'consumer').unlink()
        report = freeze(self.root)
        self.assertEqual(context.publication_values(report['render_context']), {'error': 'consumer:MISSING'})

    def test_pending_missing_is_not_zero(self):
        source_path(self.root, 'pending').unlink()
        values = context.publication_values(freeze(self.root)['render_context'])
        self.assertIsNone(values['pending'])
        self.assertEqual(values['pending_reason'], 'MISSING')

    def test_malformed_duplicate_nonfinite_and_partial_sources(self):
        for raw in (b'{', b'[]', b'{"status":"ok","status":"bad"}', b'{"status":NaN}',
                    b'{"status":true}', b'{"readback_verified":"true"}', b'\xff'):
            write(source_path(self.root, 'consumer'), raw)
            row = freeze(self.root)['render_context']['sources']['consumer']
            with self.subTest(raw=raw):
                self.assertEqual(row['status'], 'UNKNOWN')
                self.assertEqual(row['reason'], 'MALFORMED_SOURCE')
                self.assertEqual(row['sha256'], sha(raw))
                self.assertIsNone(row['values'])

    def test_source_resource_cap_no_partial_hash_or_facts(self):
        write(source_path(self.root, 'consumer'), b' ' * (context.MAX_SOURCE_BYTES + 1))
        row = freeze(self.root)['render_context']['sources']['consumer']
        self.assertEqual(row['reason'], 'SOURCE_BYTE_LIMIT')
        self.assertIsNone(row['sha256'])
        self.assertIsNone(row['values'])

    def test_exact_source_cap_reads_complete_json(self):
        raw = b'{"status":"OK"}'
        raw += b' ' * (context.MAX_SOURCE_BYTES - len(raw))
        write(source_path(self.root, 'consumer'), raw)
        row = freeze(self.root)['render_context']['sources']['consumer']
        self.assertEqual(row['status'], 'READ')
        self.assertEqual(row['byte_count'], context.MAX_SOURCE_BYTES)
        self.assertEqual(row['sha256'], sha(raw))

    def test_total_context_cap(self):
        report = freeze(self.root)
        report['render_context']['sources']['consumer']['values']['status'] = 'x' * context.MAX_CONTEXT_BYTES
        rehash(report)
        with self.assertRaisesRegex(context.RenderContextError, 'BYTE_LIMIT'):
            context.validate_render_context(report)

    def test_reader_requests_only_cap_plus_one(self):
        original = os.fdopen
        sizes = []
        class Reader:
            def __init__(self, fd, mode):
                self.stream = original(fd, mode)
            def __enter__(self):
                return self
            def __exit__(self, *args):
                self.stream.close()
            def fileno(self):
                return self.stream.fileno()
            def read(self, size):
                sizes.append(size)
                return self.stream.read(size)
        with patch.object(os, 'fdopen', Reader):
            freeze(self.root)
        self.assertEqual(sizes, [context.MAX_SOURCE_BYTES + 1] * 4)

    def test_rotation_during_read_is_unknown(self):
        path = source_path(self.root, 'consumer')
        alternate = path.with_suffix('.next')
        write(alternate, {'status': 'REPLACED'})
        original = os.fdopen
        class RotatingReader:
            def __init__(self, fd, mode):
                self.stream = original(fd, mode)
            def __enter__(self):
                return self
            def __exit__(self, *args):
                self.stream.close()
            def fileno(self):
                return self.stream.fileno()
            def read(self, size):
                raw = self.stream.read(size)
                os.replace(alternate, path)
                return raw
        with patch.object(os, 'fdopen', RotatingReader):
            row = context._capture_source(self.root, 'consumer', self.report['generated_at'])
        self.assertEqual(row['reason'], 'SOURCE_CHANGED')
        self.assertIsNone(row['sha256'])

    def test_nonseekable_fifo_fails_without_blocking(self):
        path = source_path(self.root, 'consumer')
        path.unlink()
        os.mkfifo(path)
        row = freeze(self.root)['render_context']['sources']['consumer']
        self.assertEqual(row['reason'], 'NON_REGULAR')

    def test_symlink_outside_capture_root_rejected(self):
        path = source_path(self.root, 'consumer')
        path.unlink()
        path.symlink_to(Path(__file__))
        row = freeze(self.root)['render_context']['sources']['consumer']
        self.assertEqual(row['reason'], 'PATH_OUTSIDE_ROOT')

    def test_token_mtime_fallback_never_reads_secret_bytes(self):
        write(source_path(self.root, 'lifecycle'), {'token_lifecycle': {}})
        token = source_path(self.root, 'token_metadata')
        anchor = context._time(self.report['generated_at']) - timedelta(days=2)
        os.utime(token, (anchor.timestamp(), anchor.timestamp()))
        original = context._read_bytes
        def checked(path):
            self.assertNotEqual(path, token)
            return original(path)
        with patch.object(context, '_read_bytes', checked):
            report = freeze(self.root)
        row = report['render_context']['sources']['token_metadata']
        self.assertEqual(row['kind'], 'stat_metadata')
        self.assertEqual(row['sha256'], sha(context._bytes(row['values'])))
        self.assertNotIn(b'SYNTHETIC_TOKEN', context._bytes(report['render_context']))
        self.assertAlmostEqual(context.publication_values(report['render_context'])['credential_age_days'], 2.0)

    def test_metadata_hash_mismatch_even_with_new_envelope_hash(self):
        write(source_path(self.root, 'lifecycle'), {})
        report = freeze(self.root)
        report['render_context']['sources']['token_metadata']['values']['mtime_ns'] += 1
        rehash(report)
        with self.assertRaisesRegex(context.RenderContextError, 'METADATA'):
            context.validate_render_context(report)

    def test_future_credential_anchor_is_not_negative_age_fact(self):
        write(source_path(self.root, 'lifecycle'), {'token_lifecycle': {'issued_at': '2099-01-01T00:00:00Z'}})
        self.assertEqual(context.publication_values(freeze(self.root)['render_context']),
                         {'error': 'CREDENTIAL_ANCHOR_AFTER_OBSERVATION'})

    def test_context_rebinding_revision_fails(self):
        report = freeze(self.root)
        report['revision'] += 1
        with self.assertRaisesRegex(context.RenderContextError, 'REPORT_BINDING'):
            context.validate_render_context(report)
