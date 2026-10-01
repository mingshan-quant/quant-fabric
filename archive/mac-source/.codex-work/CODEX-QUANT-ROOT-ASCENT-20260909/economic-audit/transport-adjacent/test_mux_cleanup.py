"""Local synthetic mux repro; neither Hub nor Windows is contacted."""
import ast
import asyncio
import hashlib
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
BASE_SHA = '290d41cc4df55938993d487e9715a04de53cc8817e21b7a81d79954070a42d55'


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result


old = module('original_mux', HERE / 'source/worker_transport_mux.py')
new = module('candidate_mux', HERE / 'candidate/worker_transport_mux.py')


class Writer:
    def __init__(self, fail=None):
        self.data = bytearray()
        self.eof = False
        self.closed = False
        self.fail = fail

    def write(self, data):
        self.data.extend(data)

    async def drain(self):
        await asyncio.sleep(0)

    def write_eof(self):
        self.eof = True

    def close(self):
        self.closed = True

    async def wait_closed(self):
        if self.fail:
            raise self.fail

    def get_extra_info(self, key):
        return ('synthetic', 1)


class MuxTests(unittest.IsolatedAsyncioTestCase):
    def test_exact_live_source_and_narrow_ast_changes(self):
        before = (HERE / 'source/worker_transport_mux.py').read_bytes()
        self.assertEqual(hashlib.sha256(before).hexdigest(), BASE_SHA)
        a = ast.parse(before)
        b = ast.parse((HERE / 'candidate/worker_transport_mux.py').read_bytes())
        allowed = {'relay', 'handle_client'}
        self.assertEqual(
            [ast.dump(n, include_attributes=False) for n in a.body if getattr(n, 'name', None) not in allowed],
            [ast.dump(n, include_attributes=False) for n in b.body if getattr(n, 'name', None) not in allowed])

    def test_route_and_buffer_contract_unchanged(self):
        for first in (b'\x16', b'\x80', b'G', b'P', b'\x17', b''):
            self.assertEqual(old.backend_for(first), new.backend_for(first))
        self.assertEqual(new.BUFFER_BYTES, 65536)
        self.assertEqual(new.PROBE_TIMEOUT_SECONDS, old.PROBE_TIMEOUT_SECONDS)

    async def synthetic(self, target, *, client_eof=False, failure=None, side='client'):
        incoming, backend = asyncio.StreamReader(), asyncio.StreamReader()
        incoming.feed_data(b'GET /synthetic HTTP/1.1\r\n\r\n')
        if client_eof:
            incoming.feed_eof()
        payload = bytes(range(256)) * 1024 + b'last-byte'
        backend.feed_data(payload)
        backend.feed_eof()
        client_writer = Writer(failure if side == 'client' else None)
        backend_writer = Writer(failure if side == 'backend' else None)
        async def connect(*args):
            return backend, backend_writer
        with patch.object(target.asyncio, 'open_connection', side_effect=connect):
            task = asyncio.create_task(target.handle_client(incoming, client_writer))
            try:
                await asyncio.wait_for(asyncio.shield(task), .15)
                blocked = False
            except asyncio.TimeoutError:
                # A real wait_closed TimeoutError is distinguished from timeout
                # of this test's observation window by the task's completion.
                if task.done():
                    raise
                blocked = True
            if blocked:
                incoming.feed_eof()
                await asyncio.wait_for(task, 1)
        self.assertEqual(bytes(client_writer.data), payload)
        self.assertTrue(client_writer.closed)
        self.assertTrue(backend_writer.closed)
        return blocked

    async def test_old_backend_eof_leaves_client_open_until_client_fin(self):
        self.assertTrue(await self.synthetic(old))

    async def test_candidate_backend_eof_releases_without_client_fin(self):
        self.assertFalse(await self.synthetic(new))

    async def test_old_exact_errno110_cleanup_exception_reproduced(self):
        with self.assertRaisesRegex(TimeoutError, 'Connection timed out'):
            await self.synthetic(old, client_eof=True, failure=TimeoutError(110, 'Connection timed out'))

    async def test_candidate_errno110_client_close_visible_without_unhandled_exception(self):
        with self.assertLogs(new.LOGGER, level='WARNING') as logs:
            self.assertFalse(await self.synthetic(new, failure=TimeoutError(110, 'Connection timed out')))
        self.assertTrue(any('endpoint=client' in line and 'errno=110' in line for line in logs.output))

    async def test_candidate_errno110_backend_close_still_closes_client(self):
        with self.assertLogs(new.LOGGER, level='WARNING') as logs:
            self.assertFalse(await self.synthetic(new, failure=TimeoutError(110, 'Connection timed out'), side='backend'))
        self.assertTrue(any('endpoint=backend' in line for line in logs.output))

    async def test_client_half_close_preserves_delayed_complete_backend_reply(self):
        incoming, backend = asyncio.StreamReader(), asyncio.StreamReader()
        incoming.feed_data(b'POST /fixture\r\n\r\nbody')
        incoming.feed_eof()
        up, down = Writer(), Writer()
        async def connect(*args):
            return backend, up
        with patch.object(new.asyncio, 'open_connection', side_effect=connect):
            task = asyncio.create_task(new.handle_client(incoming, down))
            await asyncio.sleep(.02)
            self.assertFalse(task.done())
            backend.feed_data(b'reply-after-upload-half-close')
            backend.feed_eof()
            await asyncio.wait_for(task, 1)
        self.assertEqual(down.data, b'reply-after-upload-half-close')
        self.assertEqual(up.data, b'POST /fixture\r\n\r\nbody')

    async def test_relay_timeout_is_cleaned_without_escaping(self):
        class Reader:
            async def read(self, n):
                raise TimeoutError(110, 'Connection timed out')
        writer = Writer()
        with self.assertLogs(new.LOGGER, level='WARNING') as logs:
            await new.relay(Reader(), writer)
        self.assertTrue(writer.eof)
        self.assertTrue(any('relay_failed' in line and 'errno=110' in line for line in logs.output))

    async def test_empty_connection_does_not_open_backend(self):
        reader = asyncio.StreamReader()
        reader.feed_eof()
        writer = Writer()
        with patch.object(new.asyncio, 'open_connection') as connect:
            await new.handle_client(reader, writer)
        connect.assert_not_called()
        self.assertTrue(writer.closed)

    async def test_real_loopback_multiple_replies_and_final_eof_no_truncation(self):
        # Two framed responses on one connection, crossing the native 64-KiB
        # buffer several times. The client intentionally never sends FIN.
        body = bytes(range(256)) * 1024
        handlers = []
        async def backend(reader, writer):
            try:
                for _ in range(2):
                    await reader.readuntil(b'\r\n\r\n')
                    writer.write(b'HTTP/1.1 200 OK\r\nContent-Length: 262144\r\n\r\n')
                    for start in range(0, len(body), 17003):
                        writer.write(body[start:start + 17003])
                        await writer.drain()
                        await asyncio.sleep(0)
            finally:
                writer.close()
                await writer.wait_closed()
        async def front(reader, writer):
            task = asyncio.current_task()
            handlers.append(task)
            await new.handle_client(reader, writer)
        upstream = await asyncio.start_server(backend, '127.0.0.1', 0)
        port = upstream.sockets[0].getsockname()[1]
        frontend = None
        writer = None
        try:
            with patch.object(new, 'HTTP_BACKEND', ('127.0.0.1', port)):
                frontend = await asyncio.start_server(front, '127.0.0.1', 0)
                reader, writer = await asyncio.open_connection('127.0.0.1', frontend.sockets[0].getsockname()[1])
                for _ in range(2):
                    writer.write(b'GET /synthetic HTTP/1.1\r\nHost: fixture\r\n\r\n')
                    await writer.drain()
                    headers = await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'), 2)
                    self.assertIn(b'Content-Length: 262144', headers)
                    self.assertEqual(await asyncio.wait_for(reader.readexactly(len(body)), 2), body)
                self.assertEqual(await asyncio.wait_for(reader.read(1), 2), b'')
                await asyncio.wait_for(asyncio.gather(*handlers), 1)
        finally:
            if writer:
                writer.close()
                await writer.wait_closed()
            if frontend:
                frontend.close()
                await frontend.wait_closed()
            upstream.close()
            await upstream.wait_closed()
            for task in handlers:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*handlers, return_exceptions=True)


if __name__ == '__main__':
    unittest.main(verbosity=2)
