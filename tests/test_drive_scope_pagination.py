"""Selected offline module: only the verifier and its inert contract are loaded.

The production backend/package and all send entrypoints are replaced, never
imported. Every API operation is scripted; even socket creation is forbidden.
"""
import importlib.util
import io
import json
from pathlib import Path
import signal
import socket
import sys
import time
import types
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]


def load_verifier():
    def load(name, path):
        spec = importlib.util.spec_from_file_location(name, path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    contract = load('offline_drive_contract', ROOT / 'runtime/hub/qf_knowledge_publication/contract.py')
    package = types.ModuleType('qf_knowledge_publication')
    package.__path__ = []
    native = types.ModuleType('qf_knowledge_publication.native_backend')
    native.Gap = type('Gap', (Exception,), {})
    native.ApiFailure = type('ApiFailure', (Exception,), {})

    def forbidden_backend():
        raise AssertionError('Production backend must never be constructed')

    native.HermesDrive = forbidden_backend
    package.native_backend = native
    modules = {'qf_knowledge_publication': package,
               'qf_knowledge_publication.native_backend': native,
               'qf_knowledge_publication.contract': contract}
    original_path = sys.path[:]
    try:
        with patch.dict(sys.modules, modules), patch.object(
                socket, 'socket', side_effect=AssertionError('No network')):
            return load('offline_drive_scope', ROOT / 'runtime/hub/verify_drive_knowledge_scope.py')
    finally:
        sys.path[:] = original_path


VERIFY = load_verifier()


def child(index, name=None, mime=None):
    return {'id': 'source-' + str(index), 'name': name or 'document-' + str(index),
            'mimeType': mime or 'text/plain'}


def paginated(rows):
    pages = []
    for start in range(0, len(rows), VERIFY.PAGE_SIZE):
        page = {'files': rows[start:start + VERIFY.PAGE_SIZE]}
        if start + VERIFY.PAGE_SIZE < len(rows):
            page['nextPageToken'] = 'page-' + str(len(pages) + 1)
        pages.append(page)
    return pages or [{'files': []}]


class Request:
    def __init__(self, result):
        self.result = result

    def execute(self, *, num_retries):
        if num_retries != 0:
            raise AssertionError('No hidden retries')
        if isinstance(self.result, Exception):
            raise self.result
        return self.result() if callable(self.result) else self.result


class FakeFiles:
    def __init__(self, pages, parents=None):
        self.pages = iter(pages)
        self.calls = []
        self.parents = ['parent-source'] if parents is None else parents

    def get(self, **kwargs):
        self.calls.append(('get', kwargs))
        if kwargs['fileId'] == VERIFY.SOP_FILE_ID:
            return Request({'id': VERIFY.SOP_FILE_ID, 'name': 'fixed-sop',
                            'parents': self.parents, 'version': '7',
                            'modifiedTime': '2026-10-02T00:00:00Z'})
        if kwargs['fileId'] != 'parent-source':
            raise AssertionError('Unexpected source')
        return Request({'id': 'parent-source', 'name': 'knowledge', 'mimeType': VERIFY.FOLDER_MIME})

    def get_media(self, **kwargs):
        self.calls.append(('get_media', kwargs))
        if kwargs != {'fileId': VERIFY.SOP_FILE_ID}:
            raise AssertionError('Unexpected media source')
        return Request(b'fixed SOP\nread-only content')

    def list(self, **kwargs):
        self.calls.append(('list', kwargs))
        return Request(next(self.pages))


class FakeAPI:
    def __init__(self, pages, parents=None):
        self.files = FakeFiles(pages, parents)
        self.service = types.SimpleNamespace(files=lambda: self.files)
        self.refreshes = 0

    def refresh_readonly(self):
        self.refreshes += 1


class PaginationTests(unittest.TestCase):
    def setUp(self):
        self.network = patch.object(socket, 'socket', side_effect=AssertionError('No network'))
        self.network.start()
        self.addCleanup(self.network.stop)

    def run_pages(self, pages, **limits):
        api = FakeAPI(pages)
        with patch.multiple(VERIFY, **limits) if limits else patch.object(VERIFY, 'PAGE_SIZE', 100):
            result = VERIFY.run(api)
        return result, api

    def rejected(self, pages, reason, **limits):
        with self.assertRaisesRegex(VERIFY.ContractError, '^PARENT_LISTING_' + reason + '$'):
            self.run_pages(pages, **limits)

    def test_more_than_100_preserves_sources_and_readonly_contract(self):
        rows = [child(i) for i in range(235)]
        rows[0] = child(0, '01 document, not a folder')
        rows[101] = child(101, ' 01 Sources', VERIFY.FOLDER_MIME)
        rows[201] = child(201, '02 Notes', VERIFY.FOLDER_MIME)
        rows[234] = child(234, '03 Decisions', VERIFY.FOLDER_MIME)
        result, api = self.run_pages(paginated(rows))
        self.assertEqual(result['status'], 'DRIVE_SCOPE_VERIFIED')
        self.assertIs(result['read_verified'], True)
        self.assertEqual(result['children_count'], 235)
        self.assertEqual(result['layer_folders'], [rows[101], rows[201], rows[234]])
        self.assertEqual(result['sop']['file_id'], VERIFY.SOP_FILE_ID)
        self.assertEqual(result['parent']['id'], 'parent-source')
        self.assertEqual(result['sop']['first_line'], 'fixed SOP')
        self.assertEqual(api.refreshes, 1)
        self.assertEqual(result['parent_listing']['pages'], 3)
        self.assertIs(result['parent_listing']['complete'], True)
        self.assertNotIn('children', result)
        calls = [kw for op, kw in api.files.calls if op == 'list']
        self.assertNotIn('pageToken', calls[0])
        self.assertEqual([kw.get('pageToken') for kw in calls], [None, 'page-1', 'page-2'])
        for kw in calls:
            self.assertEqual(kw['q'], "'parent-source' in parents and trashed = false")
            self.assertEqual(kw['pageSize'], 100)
            self.assertEqual(kw['fields'], 'files(id,name,mimeType),nextPageToken,incompleteSearch')
        self.assertEqual(set(op for op, kw in api.files.calls), {'get', 'get_media', 'list'})

    def test_normal_more_than_1000(self):
        result, _ = self.run_pages(paginated([child(i) for i in range(1207)]))
        self.assertEqual(result['children_count'], 1207)
        self.assertEqual(result['parent_listing']['pages'], 13)
        self.assertEqual(result['layer_folders'], [])

    def test_empty_pages_with_next_token_continue(self):
        result, _ = self.run_pages([
            {'files': [], 'nextPageToken': 'a'},
            {'files': [child(1)], 'nextPageToken': 'b'},
            {'files': [], 'nextPageToken': 'c'}, {'files': [child(2)]}])
        self.assertEqual(result['children_count'], 2)
        self.assertEqual(result['parent_listing']['pages'], 4)

    def test_empty_terminal_page_and_no_parent(self):
        result, _ = self.run_pages([{'files': []}])
        self.assertEqual(result['children_count'], 0)
        api = FakeAPI([], parents=[])
        result = VERIFY.run(api)
        self.assertIsNone(result['parent'])
        self.assertEqual(result['parent_listing']['pages'], 0)
        self.assertFalse(any(op == 'list' for op, kw in api.files.calls))

    def test_repeated_and_cyclic_tokens(self):
        for tokens in (['a', 'a'], ['a', 'b', 'a']):
            with self.subTest(tokens=tokens):
                self.rejected([{'files': [], 'nextPageToken': t} for t in tokens], 'REPEATED_TOKEN')

    def test_duplicate_and_conflicting_ids_within_and_across_pages(self):
        for other, reason in ((child(1), 'DUPLICATE_ID'),
                              (child(1, 'changed'), 'CONFLICTING_ID'),
                              (child(1, mime=VERIFY.FOLDER_MIME), 'CONFLICTING_ID')):
            for pages in ([{'files': [child(1), other]}],
                          [{'files': [child(1)], 'nextPageToken': 'a'}, {'files': [other]}]):
                with self.subTest(reason=reason, pages=len(pages)):
                    self.rejected(pages, reason)

    def test_bad_response_shapes(self):
        bad = [None, [], {}, {'files': None}, {'files': {}}, {'files': [None]},
               {'files': [{}]}, {'files': [child(1)] * 101},
               {'files': [], 'extra': 'unrequested'},
               {'files': [], 'incompleteSearch': 'false'}]
        for value in ('', None, 123, [], 't' * 4097, '\ud800'):
            bad.append({'files': [], 'nextPageToken': value})
        for key in ('id', 'name', 'mimeType'):
            for value in ('', None, 3, '\x00', '\ud800', 'x' * 5000):
                row = child(1)
                row[key] = value
                bad.append({'files': [row]})
            row = child(1)
            del row[key]
            bad.append({'files': [row]})
        row = child(1)
        row['unrequested'] = 'large payload'
        bad.append({'files': [row]})
        for page in bad:
            with self.subTest(page_type=type(page).__name__):
                self.rejected([page], 'BAD_RESPONSE')

    def test_unicode_byte_limits_not_character_limits(self):
        row = child(1, '\u4e2d' * 1500)
        self.rejected([{'files': [row]}], 'BAD_RESPONSE')

    def test_incomplete_search_is_not_verified(self):
        self.rejected([{'files': [], 'incompleteSearch': True}], 'INCOMPLETE_SEARCH')
        result, _ = self.run_pages([{'files': [], 'incompleteSearch': False}])
        self.assertTrue(result['read_verified'])

    def test_item_budget_and_exact_terminal_boundary(self):
        self.rejected([{'files': [child(i) for i in range(3)]}], 'BUDGET_ITEMS', MAX_LISTING_ITEMS=2)
        self.rejected([{'files': [child(1), child(2)], 'nextPageToken': 'a'}],
                      'BUDGET_ITEMS', MAX_LISTING_ITEMS=2)
        result, _ = self.run_pages([{'files': [child(1), child(2)]}], MAX_LISTING_ITEMS=2)
        self.assertTrue(result['parent_listing']['complete'])

    def test_empty_page_loop_exhausts_page_budget(self):
        pages = [{'files': [], 'nextPageToken': str(i)} for i in range(3)]
        self.rejected(pages, 'BUDGET_PAGES', MAX_LISTING_PAGES=3)
        pages[-1] = {'files': []}
        result, _ = self.run_pages(pages, MAX_LISTING_PAGES=3)
        self.assertEqual(result['parent_listing']['pages'], 3)

    def test_page_response_bytes_budget(self):
        self.rejected([{'files': [child(1, 'x' * 4096)]}], 'BUDGET_PAGE_BYTES', MAX_PAGE_BYTES=1000)
        self.rejected([{'files': [child(i, 'x' * 3000) for i in range(100)]}], 'BUDGET_PAGE_BYTES')

    def test_total_response_budget_and_exact_boundary(self):
        pages = [{'files': [child(1)], 'nextPageToken': 'a'}, {'files': [child(2)]}]
        size = sum(len(json.dumps(page, ensure_ascii=False).encode('utf-8')) for page in pages)
        self.rejected(pages, 'BUDGET_RESPONSE_BYTES', MAX_LISTING_BYTES=size - 1)
        result, _ = self.run_pages(pages, MAX_LISTING_BYTES=size)
        self.assertEqual(result['parent_listing']['response_bytes'], size)

    def test_elapsed_budget_discards_terminal_or_partial_page(self):
        for page in ({'files': [child(1)]}, {'files': [], 'nextPageToken': 'a'}):
            with self.subTest(terminal='nextPageToken' not in page):
                with patch.object(VERIFY.time, 'monotonic', side_effect=[0, 0, 61]):
                    self.rejected([page], 'BUDGET_TIME')

    def test_hard_deadline_interrupts_stalled_fake_and_restores_signal(self):
        previous = signal.getsignal(signal.SIGALRM)

        def stalled():
            time.sleep(0.2)
            return {'files': []}

        self.rejected([stalled], 'BUDGET_TIME', MAX_LISTING_SECONDS=0.02)
        self.assertEqual(signal.getsignal(signal.SIGALRM), previous)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0.0, 0.0))

    def test_existing_alarm_and_non_main_thread_fail_closed(self):
        with patch.object(VERIFY.signal, 'getitimer', return_value=(10.0, 0.0)):
            self.rejected([{'files': []}], 'TIME_BOUND_UNAVAILABLE')
        with patch.object(VERIFY.threading, 'current_thread', return_value=object()):
            self.rejected([{'files': []}], 'TIME_BOUND_UNAVAILABLE')

    def test_exception_mid_listing_never_returns_partial_verification(self):
        with self.assertRaisesRegex(RuntimeError, 'fake failure'):
            self.run_pages([{'files': [child(1)], 'nextPageToken': 'a'}, RuntimeError('fake failure')])
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0.0, 0.0))

    def cli(self, pages, **limits):
        api = FakeAPI(pages)
        output = io.StringIO()
        with patch.object(VERIFY.native, 'HermesDrive', return_value=api), \
                patch.object(sys, 'argv', ['verify_drive_knowledge_scope.py']), \
                patch.multiple(VERIFY, **limits) if limits else patch.object(VERIFY, 'PAGE_SIZE', 100), \
                redirect_stdout(output):
            code = VERIFY.main()
        return code, json.loads(output.getvalue())

    def test_cli_budget_and_bad_response_are_explicit_not_verified(self):
        for pages, limits, status in (
                ([{'files': [child(1), child(2)]}], {'MAX_LISTING_ITEMS': 1}, 'BUDGET_ITEMS'),
                ([{'files': []},], {}, None),
                ([None], {}, 'BAD_RESPONSE')):
            code, result = self.cli(pages, **limits)
            if status is None:
                self.assertEqual(code, 0)
                self.assertTrue(result['read_verified'])
            else:
                self.assertEqual(code, 3)
                self.assertEqual(result, {'status': 'PARENT_LISTING_' + status, 'read_verified': False})

    def test_cli_exception_redacts_response_and_no_partial_output(self):
        code, result = self.cli([{'files': [child(1)], 'nextPageToken': 'a'},
                                 RuntimeError('fake-private-response')])
        self.assertEqual(code, 4)
        self.assertEqual(result, {'status': 'DRIVE_SCOPE_VERIFY_FAILED_REDACTED', 'read_verified': False})


if __name__ == '__main__':
    unittest.main()
