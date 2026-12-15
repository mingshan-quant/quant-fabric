"""Framing, name lookup and claim checks of the public closed-candle fetch.

The prefetch reads old public candles over its own HTTP/1.1 connection. Three
pieces of it never ran in a test: the chunked-body decoder that must refuse any
framing it cannot prove, the cached name lookup with its two outstanding
lookups, and the check that skips a pair already attempted for this boundary.
Each refusal and each edge is pinned here. Pure bytes, a fake lookup and a
temporary directory only; no socket, network, key or order.
"""
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time as real_time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import executor.account_native_ordinary as L
from executor.account_native_client import h


HOUR = 3_600_000
PAIR = 'BTC/USDT:USDT'


def chunks(wire, limit=1000):
    return L._history_strict_chunks(io.BufferedReader(io.BytesIO(wire)), limit)


class StrictChunks(unittest.TestCase):
    def refused(self, wire, why, limit=1000, error=ValueError):
        with self.assertRaises(error) as caught:
            chunks(wire, limit)
        self.assertEqual(str(caught.exception), why)

    def test_well_framed_bodies_are_joined(self):
        self.assertEqual(chunks(b'5\r\nhello\r\n0\r\n\r\n'), b'hello')
        self.assertEqual(chunks(b'2\r\nab\r\nA\r\n0123456789\r\na\r\nabcdefghij\r\n0\r\n\r\n'),
                         b'ab0123456789abcdefghij')
        self.assertEqual(chunks(b'0\r\n\r\n'), b'')
        self.assertEqual(chunks(b'00000005\r\nhello\r\n0\r\n\r\n'), b'hello')

    def test_valid_trailers_are_skipped(self):
        wire = b'3\r\nabc\r\n0\r\nX-Check: ok\tstill ok\r\nEtag:\r\n\r\n'
        self.assertEqual(chunks(wire), b'abc')

    def test_size_line_that_is_not_plain_hex_is_refused(self):
        for header in (b'000000005', b'g', b'', b'5;ext=1', b' 5', b'-5', b'0x5'):
            with self.subTest(header=header):
                self.refused(header + b'\r\nhello\r\n0\r\n\r\n', 'size')

    def test_body_limit_counts_every_chunk(self):
        self.assertEqual(chunks(b'A\r\n0123456789\r\n0\r\n\r\n', limit=10), b'0123456789')
        self.assertEqual(chunks(b'4\r\nabcd\r\n6\r\nefghij\r\n0\r\n\r\n', limit=10), b'abcdefghij')
        self.refused(b'B\r\n0123456789a\r\n0\r\n\r\n', 'body_limit', limit=10)
        self.refused(b'4\r\nabcd\r\n7\r\nefghijk\r\n0\r\n\r\n', 'body_limit', limit=10)

    def test_bad_trailer_is_refused(self):
        for trailer in (b'no-colon', b'bad name: x', b': empty name', b'X: \x01', b'X: \x7f', b'X: a\x1f'):
            with self.subTest(trailer=trailer):
                self.refused(b'0\r\n' + trailer + b'\r\n\r\n', 'trailer')

    def test_lines_must_end_in_crlf(self):
        self.refused(b'5\nhello\r\n0\r\n\r\n', 'line')
        self.refused(b'0\r\nX: y\n\r\n', 'line')

    def test_line_length_edge(self):
        # A line holds at most 8191 bytes before its CRLF.
        fits = b'X:' + b'a' * 8189
        self.assertEqual(len(fits), 8191)
        self.assertEqual(chunks(b'0\r\n' + fits + b'\r\n\r\n'), b'')
        self.refused(b'0\r\n' + fits + b'a\r\n\r\n', 'line_limit')

    def test_chunk_must_be_followed_by_crlf(self):
        self.refused(b'5\r\nhelloXY0\r\n\r\n', 'separator')
        self.refused(b'5\r\nhello\n\n0\r\n\r\n', 'separator')

    def test_truncated_body_is_refused(self):
        for wire in (b'', b'5\r\nhel', b'5\r\nhello\r\n', b'5\r\nhello\r\n0\r\n', b'5\r\nhello\r'):
            with self.subTest(wire=wire):
                self.refused(wire, 'truncated', error=EOFError)

    def test_small_fetch_reads_at_most_131072_wire_bytes(self):
        def wire(size):
            head = format(size, 'x').encode() + b'\r\n'
            return head + b'z' * size + b'\r\n0\r\n\r\n'
        # Find the chunk size whose whole message is exactly 131072 bytes.
        size = 131_072 - len(wire(0))
        while len(wire(size)) < 131_072:
            size += 1
        while len(wire(size)) > 131_072:
            size -= 1
        self.assertEqual(len(wire(size)), 131_072)
        self.assertEqual(len(chunks(wire(size), limit=200_000)), size)
        self.refused(wire(size + 1), 'wire_limit', limit=200_000)

    def test_full_page_fetch_has_the_larger_wire_bound(self):
        size = 300_000
        wire = format(size, 'x').encode() + b'\r\n' + b'z' * size + b'\r\n0\r\n\r\n'
        self.assertEqual(len(chunks(wire, limit=2_000_000)), size)
        self.refused(wire, 'wire_limit', limit=1_999_999)


class Clock:
    def __init__(self):
        self.now = 100.0

    def monotonic(self):
        return self.now


class Resolver(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        patcher = patch.object(L, 'time', SimpleNamespace(monotonic=self.clock.monotonic))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.asked = []
        self.answers = {}
        self.gates = {}

    def lookup(self, host, port, type=None):
        self.asked.append((host, port, type))
        gate = self.gates.get(host)
        if gate is not None:
            gate.wait(5)
        answer = self.answers.get(host, [('addr', host)])
        if isinstance(answer, Exception):
            raise answer
        return answer

    def resolver(self, **kw):
        return L._HistoryResolver(self.lookup, **kw)

    def resolve(self, r, host='a.example'):
        return r.resolve(host, 443, self.clock.now + 0.75)

    def test_answer_is_returned_and_cached_until_its_ttl(self):
        r = self.resolver(ttl=60)
        self.assertEqual(self.resolve(r), ([('addr', 'a.example')], None))
        self.assertEqual(self.asked, [('a.example', 443, L.socket.SOCK_STREAM)])
        self.clock.now += 59.999
        self.assertEqual(self.resolve(r), ([('addr', 'a.example')], None))
        self.assertEqual(r.calls[('a.example', 443)], 1)
        self.clock.now += 0.001
        self.assertEqual(self.resolve(r), ([('addr', 'a.example')], None))
        self.assertEqual(r.calls[('a.example', 443)], 2)

    def test_failure_is_cached_only_for_the_negative_ttl(self):
        self.answers['a.example'] = OSError('no name')
        r = self.resolver(ttl=60, negative_ttl=1)
        self.assertEqual(self.resolve(r), (None, 'DNS_FAILED'))
        self.clock.now += 0.999
        self.assertEqual(self.resolve(r), (None, 'DNS_FAILED'))
        self.assertEqual(r.calls[('a.example', 443)], 1)
        self.clock.now += 0.001
        self.answers['a.example'] = [('addr', 'back')]
        self.assertEqual(self.resolve(r), ([('addr', 'back')], None))
        self.assertEqual(r.calls[('a.example', 443)], 2)

    def test_pending_lookup_waits_no_longer_than_the_deadline(self):
        self.gates['a.example'] = gate = threading.Event()
        self.addCleanup(gate.set)
        r = self.resolver()
        self.assertEqual(r.resolve('a.example', 443, self.clock.now), (None, 'DNS_PENDING'))
        self.assertEqual(r.resolve('a.example', 443, self.clock.now - 1), (None, 'DNS_PENDING'))
        self.assertEqual(r.calls[('a.example', 443)], 1)

    def test_at_most_two_lookups_are_outstanding(self):
        gates = [threading.Event(), threading.Event()]
        for gate in gates:
            self.addCleanup(gate.set)
        self.gates.update({'a.example': gates[0], 'b.example': gates[1]})
        r = self.resolver()
        now = self.clock.now
        self.assertEqual(r.resolve('a.example', 443, now), (None, 'DNS_PENDING'))
        self.assertEqual(r.resolve('b.example', 443, now), (None, 'DNS_PENDING'))
        self.assertEqual(r.active, 2)
        self.assertEqual(r.resolve('c.example', 443, now), (None, 'DNS_BUSY'))
        self.assertNotIn(('c.example', 443), r.calls)
        gates[0].set()
        for _ in range(500):
            if r.active < 2:
                break
            threading.Event().wait(0.01)
        self.assertEqual(r.active, 1)
        self.assertEqual(self.resolve(r, 'c.example'), ([('addr', 'c.example')], None))

    def test_lookup_stuck_for_five_seconds_is_started_again(self):
        self.gates['a.example'] = gate = threading.Event()
        self.addCleanup(gate.set)
        r = self.resolver()
        self.assertEqual(r.resolve('a.example', 443, self.clock.now), (None, 'DNS_PENDING'))
        self.clock.now += 4.999
        self.assertEqual(r.resolve('a.example', 443, self.clock.now), (None, 'DNS_PENDING'))
        self.assertEqual(r.calls[('a.example', 443)], 1)
        self.clock.now += 0.001
        self.assertEqual(r.resolve('a.example', 443, self.clock.now), (None, 'DNS_PENDING'))
        self.assertEqual(r.calls[('a.example', 443)], 2)

    def test_short_lookup_is_waited_for_within_the_deadline(self):
        self.gates['a.example'] = gate = threading.Event()
        threading.Timer(0.05, gate.set).start()
        r = self.resolver()
        self.assertEqual(self.resolve(r), ([('addr', 'a.example')], None))

    def test_wait_is_capped_at_three_quarters_of_a_second(self):
        self.gates['a.example'] = gate = threading.Event()
        self.addCleanup(gate.set)
        r = self.resolver()
        started = real_time.perf_counter()
        self.assertEqual(r.resolve('a.example', 443, self.clock.now + 30), (None, 'DNS_PENDING'))
        self.assertLess(real_time.perf_counter() - started, 3)

    def test_answer_already_at_its_ttl_is_not_used(self):
        r = self.resolver(ttl=0)
        self.assertEqual(self.resolve(r), (None, 'DNS_EXPIRED'))

    def test_thread_that_cannot_start_is_a_failure_and_frees_its_slot(self):
        r = self.resolver()
        with patch.object(L.threading, 'Thread', side_effect=RuntimeError('no thread')):
            self.assertEqual(self.resolve(r), (None, 'DNS_FAILED'))
        self.assertEqual(r.active, 0)
        self.assertEqual(self.asked, [])


class FakeSocket:
    def __init__(self, data):
        self.data, self.timeouts = data, []

    def settimeout(self, value):
        self.timeouts.append(value)

    def recv_into(self, buf):
        n = min(len(buf), len(self.data))
        buf[:n], self.data = self.data[:n], self.data[n:]
        return n


class DeadlineReader(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        patcher = patch.object(L, 'time', SimpleNamespace(monotonic=self.clock.monotonic))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_each_read_waits_at_most_two_seconds_and_never_past_the_deadline(self):
        sock = FakeSocket(b'abcdef')
        reader = L._HistorySocketAdapter(sock, self.clock.now + 5).makefile('rb')
        self.assertEqual(reader.read1(3), b'abc')
        self.assertEqual(sock.timeouts, [2])
        sock = FakeSocket(b'abc')
        reader = L._HistoryDeadlineReader(sock, self.clock.now + 1.5)
        self.assertEqual(reader.readinto(bytearray(2)), 2)
        self.assertEqual(sock.timeouts, [1.5])

    def test_read_at_or_after_the_deadline_times_out(self):
        for left in (0, -1):
            with self.subTest(left=left):
                sock = FakeSocket(b'abc')
                with self.assertRaises(TimeoutError):
                    L._HistoryDeadlineReader(sock, self.clock.now + left).readinto(bytearray(2))
                self.assertEqual(sock.timeouts, [])


class Wire(FakeSocket):
    def __init__(self, response):
        super().__init__(response)
        self.sent, self.closed = [], False

    def sendall(self, raw):
        self.sent.append(raw)

    def close(self):
        self.closed = True


def http(status, headers, body=b'', version=b'HTTP/1.1'):
    head = version + b' ' + str(status).encode() + b' X\r\n'
    return head + b''.join(k + b': ' + v + b'\r\n' for k, v in headers) + b'\r\n' + body


class PublicFetch(unittest.TestCase):
    page = b'[[1,"2"]]'

    def fetch(self, response, guard=None):
        self.wire = Wire(response)
        return L.ClosedHistoryPrefetch._public_fetch('BTCUSDT', 7, 3, prepared=(self.wire, None), send_guard=guard)

    def refused(self, response, error, why=None):
        with self.assertRaises(error) as caught:
            self.fetch(response)
        if why is not None:
            self.assertEqual(str(caught.exception), why)
        self.assertTrue(self.wire.closed)
        return caught.exception

    def test_one_plain_get_is_sent_and_the_page_is_parsed(self):
        got = self.fetch(http(200, [(b'Content-Length', b'9')], self.page))
        self.assertEqual(got, [[1, '2']])
        self.assertEqual(self.wire.sent, [
            b'GET /fapi/v1/klines?symbol=BTCUSDT&interval=1h&startTime=7&limit=3 HTTP/1.1\r\n'
            b'Host: fapi.binance.com\r\nAccept: application/json\r\nAccept-Encoding: identity\r\n'
            b'User-Agent: quant-fabric-history/1\r\nConnection: close\r\n\r\n'])
        self.assertEqual(self.wire.timeouts[0], 2)
        self.assertTrue(self.wire.closed)

    def test_chunked_page_and_identity_encoding_are_accepted(self):
        chunked = b'4\r\n[[1,\r\n5\r\n"2"]]\r\n0\r\n\r\n'
        self.assertEqual(self.fetch(http(200, [(b'Transfer-Encoding', b'chunked')], chunked)), [[1, '2']])
        self.assertEqual(self.fetch(http(200, [(b'Transfer-Encoding', b'Chunked')], chunked)), [[1, '2']])
        for value in (b'identity', b' IDENTITY '):
            with self.subTest(value=value):
                self.assertEqual(self.fetch(http(200, [(b'Content-Encoding', value),
                                                       (b'Content-Length', b'9')], self.page)), [[1, '2']])

    def test_closed_send_window_sends_nothing(self):
        with self.assertRaises(L._HistoryNotIssued):
            self.fetch(http(200, [(b'Content-Length', b'9')], self.page), guard=lambda: False)
        self.assertEqual(self.wire.sent, [])
        self.assertTrue(self.wire.closed)
        self.assertEqual(self.fetch(http(200, [(b'Content-Length', b'9')], self.page), guard=lambda: True), [[1, '2']])

    def test_rate_statuses_are_raised_with_their_headers(self):
        for status in (403, 418, 429):
            with self.subTest(status=status):
                error = self.refused(http(status, [(b'Retry-After', b'60'), (b'Content-Length', b'2')], b'{}'),
                                     HTTPError)
                self.assertEqual(error.code, status)
                self.assertEqual(error.headers.get('Retry-After'), '60')

    def test_other_status_keeps_only_length_and_retry_after(self):
        error = self.refused(http(500, [(b'Retry-After', b'5'), (b'X-Other', b'y'),
                                        (b'Content-Length', b'4')], b'oops'), Exception)
        self.assertEqual(error.code, 500)
        self.assertEqual(sorted(error.headers.keys()), ['Content-Length', 'Retry-After'])
        self.assertEqual(error.headers['Content-Length'], '4')
        self.assertEqual(error.read(), b'oops')

    def test_other_status_body_is_bounded_at_64_kib(self):
        error = self.refused(http(500, [(b'Content-Length', b'65536')], b'z' * 65536), Exception)
        self.assertEqual(error.code, 500)
        self.refused(http(500, [(b'Content-Length', b'65537')], b'z' * 65537), ValueError, 'history_body_limit')
        self.refused(http(200, [(b'Content-Length', b'2000001')], b''), ValueError, 'history_body_limit')

    def test_any_other_content_encoding_is_refused(self):
        for headers in ([(b'Content-Encoding', b'gzip')],
                        [(b'Content-Encoding', b'identity'), (b'Content-Encoding', b'identity')]):
            with self.subTest(headers=headers):
                self.refused(http(200, headers + [(b'Content-Length', b'9')], self.page),
                             ValueError, 'history_content_encoding')
        # A refusal page is not decoded, so its encoding does not matter.
        error = self.refused(http(500, [(b'Content-Encoding', b'gzip'), (b'Content-Length', b'2')], b'no'),
                             Exception)
        self.assertEqual(error.code, 500)

    def test_unprovable_framing_is_refused(self):
        cases = {
            'chunked and length': [(b'Transfer-Encoding', b'chunked'), (b'Content-Length', b'9')],
            'other transfer': [(b'Transfer-Encoding', b'gzip')],
            'two transfer': [(b'Transfer-Encoding', b'chunked'), (b'Transfer-Encoding', b'chunked')],
            'no length': [],
            'two lengths': [(b'Content-Length', b'9'), (b'Content-Length', b'9')],
            'signed length': [(b'Content-Length', b'+9')],
            'nine digits': [(b'Content-Length', b'000000009')],
        }
        for name, headers in cases.items():
            with self.subTest(name):
                self.refused(http(200, headers, self.page), ValueError, 'history_framing')
        self.assertEqual(self.fetch(http(200, [(b'Content-Length', b'00000009')], self.page)), [[1, '2']])

    def test_chunked_reply_from_http_1_0_is_refused(self):
        chunked = b'9\r\n[[1,"2"]]\r\n0\r\n\r\n'
        self.refused(http(200, [(b'Transfer-Encoding', b'chunked')], chunked, version=b'HTTP/1.0'),
                     ValueError, 'history_framing')

    def test_short_body_is_refused(self):
        self.refused(http(200, [(b'Content-Length', b'12')], self.page), Exception)

    def test_non_finite_number_is_refused(self):
        self.refused(http(200, [(b'Content-Length', b'5')], b'[NaN]'), ValueError, 'nonfinite')

    def test_send_budget_used_up_sends_nothing(self):
        ticks = iter((100.0, 103.0))
        with patch.object(L, 'time', SimpleNamespace(monotonic=lambda: next(ticks))):
            self.refused(http(200, [(b'Content-Length', b'9')], self.page), TimeoutError, 'history_send_deadline')
        self.assertEqual(self.wire.sent, [])

    def test_name_lookup_problem_stops_before_any_connection(self):
        connected = []
        with patch.object(L._HISTORY_RESOLVER, 'resolve', return_value=(None, 'DNS_BUSY')), \
                patch.object(L, '_history_connect', side_effect=lambda *a: connected.append(a)):
            with self.assertRaises(RuntimeError) as caught:
                L.ClosedHistoryPrefetch._public_fetch('BTCUSDT', 7, 3)
        self.assertEqual(str(caught.exception), 'history_dns_DNS_BUSY')
        self.assertEqual(connected, [])

    def test_given_addresses_are_connected_without_a_lookup(self):
        wire = Wire(http(200, [(b'Content-Length', b'9')], self.page))
        with patch.object(L._HISTORY_RESOLVER, 'resolve', side_effect=AssertionError('lookup')), \
                patch.object(L, '_history_connect', return_value=wire) as connect:
            got = L.ClosedHistoryPrefetch._public_fetch('BTCUSDT', 7, 3, addresses=['a'])
        self.assertEqual(got, [[1, '2']])
        self.assertEqual(connect.call_args.args[0], ['a'])
        self.assertTrue(wire.closed)


class ClaimAlreadyUnavailable(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name).resolve()
        self.prefetch = L.ClosedHistoryPrefetch({}, 1, lambda: 0, None, fetch=lambda *a: None, state_dir=self.state)
        self.path = self.state / ('closed_history_attempt_' + h(PAIR) + '.json')

    def write(self, value, mode=0o600):
        raw = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.path.write_bytes(raw)
        os.chmod(self.path, mode)

    def skipped(self, boundary=3 * HOUR):
        # The caller only tests the result for truth, so that is what is pinned.
        return bool(self.prefetch._claim_already_unavailable(PAIR, boundary))

    def test_no_state_directory_or_no_prior_attempt_does_not_skip(self):
        bare = L.ClosedHistoryPrefetch({}, 1, lambda: 0, None, fetch=lambda *a: None)
        self.assertFalse(bare._claim_already_unavailable(PAIR, 3 * HOUR))
        self.assertIs(self.skipped(), False)

    def test_earlier_valid_attempt_does_not_skip(self):
        self.write({'pair': PAIR, 'boundary': 2 * HOUR})
        self.assertIs(self.skipped(), False)
        self.write({'pair': PAIR, 'boundary': HOUR})
        self.assertIs(self.skipped(), False)

    def test_attempt_for_this_or_a_later_boundary_skips(self):
        for boundary in (3 * HOUR, 4 * HOUR):
            with self.subTest(boundary=boundary):
                self.write({'pair': PAIR, 'boundary': boundary})
                self.assertIs(self.skipped(), True)

    def test_malformed_attempt_skips(self):
        cases = {
            'other pair': {'pair': 'ETH/USDT:USDT', 'boundary': HOUR},
            'extra key': {'pair': PAIR, 'boundary': HOUR, 'x': 1},
            'missing key': {'pair': PAIR},
            'text boundary': {'pair': PAIR, 'boundary': str(HOUR)},
            'bool boundary': {'pair': PAIR, 'boundary': True},
            'float boundary': {'pair': PAIR, 'boundary': float(HOUR)},
            'zero': {'pair': PAIR, 'boundary': 0},
            'negative': {'pair': PAIR, 'boundary': -HOUR},
            'not on the hour': {'pair': PAIR, 'boundary': HOUR + 1},
            'list': [PAIR, HOUR],
        }
        for name, value in cases.items():
            with self.subTest(name):
                self.write(value)
                self.assertIs(self.skipped(), True)

    def test_unreadable_attempt_skips(self):
        for name, (raw, mode) in {'bad json': (b'{', 0o600), 'duplicate key': (
                b'{"pair":"BTC/USDT:USDT","boundary":3600000,"boundary":3600000}', 0o600),
                'group writable': (json.dumps({'pair': PAIR, 'boundary': HOUR}).encode(), 0o620)}.items():
            with self.subTest(name):
                self.write(raw, mode)
                self.assertIs(self.skipped(), True)


if __name__ == '__main__':
    unittest.main()
