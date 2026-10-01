"""No sockets: actual mux coroutines, StreamReaders and controlled writer ports."""
import asyncio
import hashlib
import importlib.util
import io
import json
import os
import re
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch
from datetime import datetime, timezone

HERE = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
PROOF = []


def identity(path):
    return {'path': str(path), 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(), 'bytes': path.stat().st_size}


class Log:
    def __init__(self): self.messages = []
    def info(self, fmt, *args): self.messages.append(('info', fmt % args))
    def warning(self, fmt, *args): self.messages.append(('warning', fmt % args))


class Writer:
    def __init__(self, *, close_error=None, close_hang=False, drain_fail_at=None, drain_hang=False):
        self.data = bytearray(); self.closed = False; self.aborted = False
        self.eof = False; self.drains = 0; self.transport = self
        self.peer = ('192.0.2.1', 12345)
        self.sockname = ('127.0.0.1', 53124)
        self.close_error, self.close_hang = close_error, close_hang
        self.drain_fail_at, self.drain_hang = drain_fail_at, drain_hang
    def write(self, data): self.data.extend(data)
    async def drain(self):
        self.drains += 1
        if self.drains == self.drain_fail_at: raise TimeoutError(110, 'SYNTHETIC_SECRET_MUST_NOT_LOG')
        if self.drain_hang: await asyncio.Event().wait()
    def write_eof(self): self.eof = True
    def close(self): self.closed = True
    async def wait_closed(self):
        if self.close_error: raise self.close_error
        if self.close_hang: await asyncio.Event().wait()
    def abort(self): self.aborted = True
    def get_extra_info(self, name): return self.sockname if name == 'sockname' else self.peer


def reader(data=b'', eof=False):
    result = asyncio.StreamReader()
    if data: result.feed_data(data)
    if eof: result.feed_eof()
    return result


def load(role):
    path = HERE / role / 'worker_transport_mux.py'
    spec = importlib.util.spec_from_file_location('mux_' + role, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    module.LOGGER = Log()
    if role == 'candidate':
        module.CONNECT_TIMEOUT_SECONDS = .025
        module.DRAIN_TIMEOUT_SECONDS = .025
        module.CLOSE_TIMEOUT_SECONDS = .025
        module.HALF_CLOSE_IDLE_SECONDS = .03
    return module


class MuxTests(unittest.IsolatedAsyncioTestCase):
    async def test_success_log_binds_backend_port_to_connection_id(self):
        module = load('candidate'); cw, bw = Writer(), Writer()
        await self.run_client(module, reader(b'\x16request', True), cw, reader(b'response', True), bw)
        ended = next(text for level, text in module.LOGGER.messages if text.startswith('connection_end'))
        self.assertIn("backend_sockname=('127.0.0.1', 53124)", ended)
        self.assertRegex(ended, r'id=[0-9a-f]{32} ')
        self.assertIn('opaque_transport_not_artifact_or_peer_ack', ended)

    async def test_failure_and_end_share_backend_port_and_connection_id(self):
        module = load('candidate'); cw, bw = Writer(), Writer(drain_fail_at=2)
        await self.run_client(module, reader(b'\x16request'), cw, reader(), bw)
        rows = [text for _, text in module.LOGGER.messages if text.startswith(('connection_failed', 'connection_end'))]
        self.assertEqual(len(rows), 2)
        ids = {re.search(r'id=([0-9a-f]{32}) ', row).group(1) for row in rows}
        self.assertEqual(len(ids), 1)
        self.assertTrue(all("backend_sockname=('127.0.0.1', 53124)" in row for row in rows))
        self.assertFalse(any('SYNTHETIC_SECRET' in row for row in rows))

    async def test_address_log_is_bounded_and_rejects_non_ip_payload(self):
        module = load('candidate')
        self.assertEqual(module.bounded_address(('::1', 123, 0, 0)), ('::1', 123))
        for value in (None, ['127.0.0.1', 4], ('secret\nheader', 2), ('x' * 1000, 2),
                      ('127.0.0.1', True), ('127.0.0.1', -1), ('127.0.0.1', 65536)):
            self.assertIsNone(module.bounded_address(value))

    async def run_client(self, module, cr, cw, br, bw):
        async def connect(*args): return br, bw
        with patch.object(module.asyncio, 'open_connection', connect):
            await module.handle_client(cr, cw)

    async def test_route_classification_preserved(self):
        old, new = load('preimage'), load('candidate')
        for first in (b'\x16', b'\x80', b'G', b'P'):
            self.assertEqual(old.backend_for(first), new.backend_for(first))

    async def test_old_cleanup_timeout_skips_client_close_reproduced(self):
        module = load('preimage'); cw = Writer()
        bw = Writer(close_error=TimeoutError(110, 'synthetic close failure'))
        with self.assertRaises(TimeoutError):
            await self.run_client(module, reader(b'\x16', True), cw, reader(eof=True), bw)
        self.assertTrue(bw.closed); self.assertFalse(cw.closed)
        PROOF.append({'case': self.id(), 'known_old_defect': 'backend close error skips client close'})

    async def test_candidate_close_error_closes_both_and_remains_visible(self):
        module = load('candidate'); cw = Writer()
        bw = Writer(close_error=TimeoutError(110, 'SYNTHETIC_SECRET_MUST_NOT_LOG'))
        await self.run_client(module, reader(b'\x16', True), cw, reader(eof=True), bw)
        self.assertTrue(cw.closed and bw.closed and bw.aborted)
        logs = str(module.LOGGER.messages)
        self.assertIn('relay_completed_cleanup_failed', logs)
        self.assertIn('errno=110', logs)
        self.assertNotIn('SYNTHETIC_SECRET', logs)

    async def test_candidate_both_close_waiters_bounded_and_aborted(self):
        module = load('candidate'); cw, bw = Writer(close_hang=True), Writer(close_hang=True)
        started = time.monotonic()
        await asyncio.wait_for(self.run_client(module, reader(b'\x16', True), cw, reader(eof=True), bw), .5)
        self.assertTrue(cw.closed and bw.closed and cw.aborted and bw.aborted)
        PROOF.append({'case': self.id(), 'elapsed': time.monotonic() - started, 'both_aborted': True})

    async def test_old_exception_leaves_sibling_relay_reproduced(self):
        module = load('preimage'); before = asyncio.all_tasks()
        cw, bw = Writer(), Writer(drain_fail_at=2)
        try:
            await self.run_client(module, reader(b'\x16request'), cw, reader(), bw)
            pending = [task for task in asyncio.all_tasks() - before if task.get_coro().__name__ == 'relay']
            self.assertTrue(pending)
            PROOF.append({'case': self.id(), 'orphan_relays_after_callback': len(pending)})
        finally:
            pending = list(asyncio.all_tasks() - before)
            for task in pending: task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)

    async def test_candidate_relay_failure_joins_sibling(self):
        module = load('candidate'); before = asyncio.all_tasks()
        cw, bw = Writer(), Writer(drain_fail_at=2)
        await self.run_client(module, reader(b'\x16request'), cw, reader(), bw)
        self.assertFalse(asyncio.all_tasks() - before)
        self.assertTrue(cw.closed and bw.closed)
        self.assertIn('outcome=failed', str(module.LOGGER.messages))
        self.assertNotIn('SYNTHETIC_SECRET', str(module.LOGGER.messages))

    async def test_backpressure_timeout_cleans_both_without_false_delivered_claim(self):
        module = load('candidate'); before = asyncio.all_tasks()
        cw, bw = Writer(drain_hang=True), Writer()
        await asyncio.wait_for(self.run_client(module, reader(b'\x16request'), cw,
                              reader(b'x' * 268972, True), bw), .5)
        self.assertTrue(cw.closed and bw.closed)
        self.assertFalse(asyncio.all_tasks() - before)
        self.assertEqual(len(cw.data), module.BUFFER_BYTES)
        logs = str(module.LOGGER.messages)
        self.assertIn("'drained_bytes': 0", logs)
        self.assertIn('opaque_transport_not_artifact_or_peer_ack', logs)

    async def test_clean_halfclose_full_response_both_versions(self):
        payload = b'synthetic-not-economic\0' * 12000
        for role in ('preimage', 'candidate'):
            module = load(role); cw, bw = Writer(), Writer()
            br = reader()
            async def feed():
                await asyncio.sleep(.005)
                br.feed_data(payload); br.feed_eof()
            feeder = asyncio.create_task(feed())
            await self.run_client(module, reader(b'\x16request', True), cw, br, bw)
            await feeder
            self.assertEqual(bytes(cw.data), payload)
            self.assertEqual(bytes(bw.data), b'\x16request')
            self.assertTrue(cw.closed and bw.closed and bw.eof)

    async def test_old_halfclose_idle_never_finishes_without_external_cancel(self):
        module = load('preimage'); cw, bw = Writer(), Writer()
        task = asyncio.create_task(self.run_client(module, reader(b'\x16request', True), cw, reader(), bw))
        await asyncio.sleep(.05)
        self.assertFalse(task.done())
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        PROOF.append({'case': self.id(), 'external_harness_cancel_required': True,
                      'scope': 'Stream coroutine lifetime, not a kernel FIN_WAIT2 measurement'})

    async def test_candidate_halfclose_idle_is_bounded(self):
        module = load('candidate'); cw, bw = Writer(), Writer()
        started = time.monotonic()
        await asyncio.wait_for(self.run_client(module, reader(b'\x16request', True), cw, reader(), bw), .5)
        self.assertTrue(cw.closed and bw.closed)
        self.assertIn('phase=half_close_idle code=timeout', str(module.LOGGER.messages))
        PROOF.append({'case': self.id(), 'elapsed': time.monotonic() - started,
                      'idle_budget': module.HALF_CLOSE_IDLE_SECONDS})

    async def test_candidate_halfclose_active_progress_outlives_idle_budget(self):
        module = load('candidate'); cw, bw = Writer(), Writer(); br = reader()
        payloads = [bytes([number]) * 1024 for number in range(10)]
        async def feed():
            for payload in payloads:
                await asyncio.sleep(.012)
                br.feed_data(payload)
            br.feed_eof()
        feeder = asyncio.create_task(feed()); started = time.monotonic()
        await self.run_client(module, reader(b'\x16request', True), cw, br, bw)
        await feeder
        self.assertGreater(time.monotonic() - started, module.HALF_CLOSE_IDLE_SECONDS * 2)
        self.assertEqual(bytes(cw.data), b''.join(payloads))
        self.assertFalse([item for item in module.LOGGER.messages if item[0] == 'warning'])

    async def test_connect_timeout_is_bounded_and_client_closed(self):
        module = load('candidate'); cw = Writer()
        async def connect(*args): await asyncio.Event().wait()
        with patch.object(module.asyncio, 'open_connection', connect):
            await asyncio.wait_for(module.handle_client(reader(b'\x16'), cw), .5)
        self.assertTrue(cw.closed)
        self.assertIn('phase=connect code=timeout', str(module.LOGGER.messages))

    async def test_parent_cancellation_propagates_and_joins_relays(self):
        module = load('candidate'); cw, bw = Writer(), Writer(); before = asyncio.all_tasks()
        task = asyncio.create_task(self.run_client(module, reader(b'\x16request'), cw, reader(), bw))
        await asyncio.sleep(.01); task.cancel()
        with self.assertRaises(asyncio.CancelledError): await task
        self.assertTrue(cw.closed and bw.closed)
        self.assertFalse(asyncio.all_tasks() - before)


def local_only(event, args):
    if event in {'socket.connect', 'socket.bind', 'subprocess.Popen', 'os.system'}:
        raise RuntimeError('network/remote forbidden in mux tests')
    if event == 'open':
        path, mode, flags = args
        writing = (isinstance(mode, str) and any(c in mode for c in 'wax+')) or (
            isinstance(flags, int) and flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))
        if writing and isinstance(path, (str, bytes, os.PathLike)):
            assert Path(os.fsdecode(path)).resolve().is_relative_to(HERE)


if __name__ == '__main__':
    sys.addaudithook(local_only)
    sources = [HERE / role / 'worker_transport_mux.py' for role in ('preimage', 'candidate')]
    before = [identity(path) for path in sources]
    stream = io.StringIO()
    result = unittest.TextTestRunner(stream=stream, verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(MuxTests))
    receipt = {'at': datetime.now(timezone.utc).isoformat(), 'tests': result.testsRun,
               'pass': result.wasSuccessful(), 'failures': len(result.failures), 'errors': len(result.errors),
               'raw_output': stream.getvalue(), 'proof': PROOF, 'sources': before,
               'sources_unchanged': before == [identity(path) for path in sources],
               'synthetic_writer_ports': True, 'real_asyncio_streamreaders_and_mux_coroutines': True,
               'kernel_socket_states_tested': False, 'historical_timeout_cause_proven': False,
               'hub_writes': False, 'network_calls': 0, 'independent_acceptance': False}
    path = HERE / ('test-receipt-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') + '.json')
    with path.open('x') as handle: json.dump(receipt, handle, indent=2)
    print(stream.getvalue()); print(json.dumps(identity(path)))
    raise SystemExit(0 if receipt['pass'] and receipt['sources_unchanged'] else 1)
