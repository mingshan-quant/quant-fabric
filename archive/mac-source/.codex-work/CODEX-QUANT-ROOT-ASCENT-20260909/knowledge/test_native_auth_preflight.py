import copy
import unittest

import marker_candidate as n
import projection_publisher as p
from publication_contract import ContractError
from test_publication import FakePublicationDrive, content_for


class AuthDrive(FakePublicationDrive):
    def __init__(self):
        super().__init__()
        self.refreshes = 0
        self.refresh_failure = False
        self.doc = {'key': 'latest_handoff', 'name': 'latest_handoff.md',
                    'drive_file_id': 'bound-file-id-0001', 'revision': 1,
                    'content': content_for(1), 'sha256': 'not used for auth acceptance'}
        self.objects[self.doc['drive_file_id']] = copy.deepcopy(self.doc)

    def refresh_readonly(self):
        self.refreshes += 1
        if self.refresh_failure:
            raise n.Gap('NATIVE_OFFLINE_REFRESH_FAILED')


class AuthPreflightTests(unittest.TestCase):
    def test_actual_refresh_called_and_zero_writes(self):
        api = AuthDrive()
        out = p.authenticated_preflight(api, [api.doc], sleep=lambda _: None)
        self.assertEqual(api.refreshes, 1)
        self.assertEqual(api.writes, 0)
        self.assertEqual(api.reservations, 0)
        self.assertTrue(out['offline_refresh_verified'])
        self.assertFalse(out['drive_write_tested'])
        self.assertFalse(out['published'])

    def test_refresh_failure_not_treated_as_account_auth(self):
        api = AuthDrive(); api.refresh_failure = True
        with self.assertRaises(n.Gap): p.authenticated_preflight(api, [api.doc])
        self.assertEqual(api.writes, 0)

    def test_shared_rejected(self):
        api = AuthDrive(); api.shared = True
        with self.assertRaises(n.Gap): p.authenticated_preflight(api, [api.doc])

    def test_wrong_account_rejected(self):
        api = AuthDrive(); api.account = lambda: 'wrong@example.invalid'
        with self.assertRaisesRegex(ContractError, 'ACCOUNT_IDENTITY'): p.authenticated_preflight(api, [api.doc])

    def test_missing_binding_rejected_without_reserving(self):
        api = AuthDrive(); api.doc['drive_file_id'] = None
        with self.assertRaisesRegex(ContractError, 'EXPLICIT_PREFLIGHT'): p.authenticated_preflight(api, [api.doc])
        self.assertEqual(api.reservations, 0)

    def test_pagination_rejected(self):
        api = AuthDrive(); api.pages = 'next'
        with self.assertRaisesRegex(ContractError, 'DUPLICATE'): p.authenticated_preflight(api, [api.doc])

    def test_readback_change_rejected(self):
        api = AuthDrive()
        reads = []
        def read(_):
            reads.append(1)
            return content_for(len(reads))
        api.read = read
        with self.assertRaisesRegex(ContractError, 'READBACK_CHANGED'): p.authenticated_preflight(api, [api.doc])


if __name__ == '__main__':
    unittest.main()
