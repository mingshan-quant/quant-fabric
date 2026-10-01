"""Isolated actual Response behavior; no production credentials or HTTP calls."""
import ast
import asyncio
import hashlib
import json
import logging
from pathlib import Path
import sys
import time
import unittest
import uuid
from fastapi import Depends, HTTPException
from fastapi.responses import Response

BASE = Path(__file__).resolve().parent
SOURCE = BASE / 'candidate/06_services/cloud-hub-api/main.py'
TEXT = SOURCE.read_text()
API_SHA = hashlib.sha256(SOURCE.read_bytes()).hexdigest()
tree = ast.parse(TEXT)
names = {'PrivateArtifactResponse', 'private_research_artifact_download'}
nodes = [n for n in tree.body if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names]
for n in nodes:
    n.decorator_list = []
namespace = {'Response': Response, 'time': time, 'logging': logging, 'json': json,
             'API_LOADED_SOURCE_SHA256': API_SHA, 'uuid': uuid, 'hashlib': hashlib,
             'Depends': Depends, 'HTTPException': HTTPException, 'auth_required': lambda: None,
             'require_node_auth': lambda auth, node: None, 'RESEARCH_ARTIFACT_DIR': Path('/not-used')}
exec(compile(ast.Module(body=nodes, type_ignores=[]), str(SOURCE), 'exec'), namespace)
PrivateResponse = namespace['PrivateArtifactResponse']
route = namespace['private_research_artifact_download']


class Receipts(unittest.IsolatedAsyncioTestCase):
    def response(self, body=b'not-economic-data'):
        return PrivateResponse(body, headers={'X-QF-Transfer-ID': 'a' * 32,
            'X-QF-API-Source-SHA256': API_SHA, 'X-Content-SHA256': hashlib.sha256(body).hexdigest()})

    async def exercise(self, fail=None):
        emitted = []
        async def send(message):
            if message['type'] == fail:
                raise ConnectionResetError('do not export credential SECRET')
            emitted.append(message)
        async def receive():
            return {'type': 'http.disconnect'}
        with self.assertLogs('uvicorn.error.private_artifact', level='INFO') as logs:
            if fail:
                with self.assertRaises(ConnectionResetError):
                    await self.response()({'type': 'http'}, receive, send)
            else:
                await self.response()({'type': 'http'}, receive, send)
        text = logs.output[-1]
        self.assertNotIn('SECRET', text)
        receipt = json.loads(text.split('private_artifact_transfer ', 1)[1])
        self.assertIs(receipt['receiver_completion_proven'], False)
        self.assertEqual(receipt['api_loaded_source_sha256'], API_SHA)
        return emitted, receipt

    async def test_body_sent_does_not_claim_receiver(self):
        messages, receipt = await self.exercise()
        self.assertEqual(receipt['stage'], 'body_sent_to_asgi')
        self.assertEqual(messages[-1]['body'], b'not-economic-data')
        self.assertEqual(dict(messages[0]['headers'])[b'content-length'], b'17')

    async def test_header_send_failure(self):
        _, receipt = await self.exercise('http.response.start')
        self.assertEqual(receipt['stage'], 'response_ready')

    async def test_body_send_failure(self):
        _, receipt = await self.exercise('http.response.body')
        self.assertEqual(receipt['stage'], 'headers_sent_to_asgi')

    def test_admin_or_missing_node_remains_forbidden(self):
        for auth in ({}, {'scope': 'admin', 'node_id': 'local-01'}, {'scope': 'node_bound'}):
            with self.assertRaises(HTTPException) as error:
                route('a' * 64, 'qf_research_artifact_test.json', auth)
            self.assertEqual(error.exception.status_code, 403)

    def test_route_auth_and_custody_unchanged(self):
        old = ast.parse((BASE.parent / 'source/06_services/cloud-hub-api/main.py').read_text())
        before = next(n for n in old.body if isinstance(n, ast.FunctionDef) and n.name == 'private_research_artifact_download')
        after = next(n for n in nodes if isinstance(n, ast.FunctionDef))
        self.assertEqual(ast.dump(ast.Module(body=before.body[:-1], type_ignores=[])),
                         ast.dump(ast.Module(body=after.body[:-1], type_ignores=[])))
        self.assertNotIn('Access-Control-Allow', ast.unparse(after))


if __name__ == '__main__':
    sys.path.insert(0, str(BASE.parent / 'source/10_scripts'))
    unittest.main(verbosity=2)
