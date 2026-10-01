import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import authorize_google as a


class Tests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parent)
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'client.json'
        self.data = {'installed': {'client_id': 'fixture.apps.googleusercontent.com',
            'client_secret': 'synthetic-not-a-credential',
            'auth_uri': 'https://accounts.google.com/o/oauth2/auth',
            'token_uri': 'https://oauth2.googleapis.com/token'}}
        self.save()

    def save(self):
        self.path.write_text(json.dumps(self.data)); self.path.chmod(0o600)

    def test_private_desktop_shape(self):
        self.assertEqual(a.client_config(self.path), self.data)

    def test_public_permissions_rejected(self):
        self.path.chmod(0o644)
        with self.assertRaises(a.ContractError): a.client_config(self.path)

    def test_symlink_rejected(self):
        link = self.path.with_name('link.json'); link.symlink_to(self.path)
        with self.assertRaises(a.ContractError): a.client_config(link)

    def test_endpoint_or_client_type_rejected(self):
        for key in ['auth_uri', 'token_uri', 'client_id']:
            old = self.data['installed'][key]; self.data['installed'][key] = 'untrusted'; self.save()
            with self.assertRaises(a.ContractError): a.client_config(self.path)
            self.data['installed'][key] = old

    def test_default_never_starts_listener(self):
        with patch.object(a, 'identity'), patch.object(a.native, 'CLIENT', self.path), \
             patch('sys.argv', ['authorize_google.py']), patch('builtins.print'):
            self.assertEqual(a.main(), 0)

    def test_missing_client_does_not_fabricate_url(self):
        self.path.unlink()
        with patch.object(a, 'identity'), patch.object(a.native, 'CLIENT', self.path), \
             patch('sys.argv', ['authorize_google.py']), patch('builtins.print') as out:
            self.assertEqual(a.main(), 3)
            self.assertFalse(json.loads(out.call_args.args[0])['consent_url_ready'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
