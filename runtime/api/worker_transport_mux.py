#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Route plaintext bootstrap and TLS worker traffic on one public port."""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import os
import time
import uuid


LISTEN_HOST = os.environ.get("QF_WORKER_MUX_HOST", "0.0.0.0")
LISTEN_PORT = int(os.environ.get("QF_WORKER_MUX_PORT", "18080"))
HTTP_BACKEND = (
    os.environ.get("QF_WORKER_HTTP_BACKEND_HOST", "127.0.0.1"),
    int(os.environ.get("QF_WORKER_HTTP_BACKEND_PORT", "18081")),
)
TLS_BACKEND = (
    os.environ.get("QF_WORKER_TLS_BACKEND_HOST", "127.0.0.1"),
    int(os.environ.get("QF_WORKER_TLS_BACKEND_PORT", "18443")),
)
PROBE_TIMEOUT_SECONDS = float(os.environ.get("QF_WORKER_MUX_PROBE_TIMEOUT", "10"))
BUFFER_BYTES = 64 * 1024
CONNECT_TIMEOUT_SECONDS = 10.0
DRAIN_TIMEOUT_SECONDS = 30.0
CLOSE_TIMEOUT_SECONDS = 30.0
HALF_CLOSE_IDLE_SECONDS = 60.0


logging.basicConfig(
    level=os.environ.get("QF_WORKER_MUX_LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(message)s",
)
LOGGER = logging.getLogger("worker-transport-mux")


def backend_for(first_byte: bytes) -> tuple[str, int]:
    return TLS_BACKEND if first_byte[:1] in {b"\x16", b"\x80"} else HTTP_BACKEND


async def relay(reader: asyncio.StreamReader, writer: asyncio.StreamWriter, progress: dict) -> None:
    while True:
        progress['phase'] = 'read'
        data = await reader.read(BUFFER_BYTES)
        if not data:
            progress['phase'] = 'eof'
            break
        progress['read_bytes'] += len(data)
        progress['last_progress'] = time.monotonic()
        progress['phase'] = 'write'
        writer.write(data)
        progress['queued_bytes'] += len(data)
        progress['phase'] = 'drain'
        await asyncio.wait_for(writer.drain(), DRAIN_TIMEOUT_SECONDS)
        progress['drained_bytes'] += len(data)
        progress['last_progress'] = time.monotonic()
    # A clean input EOF half-closes only this direction; keep the response alive.
    try:
        writer.write_eof()
    except (AttributeError, OSError, RuntimeError):
        pass


def safe_error(exc):
    code = ('timeout' if isinstance(exc, TimeoutError) else
            'connection_error' if isinstance(exc, ConnectionError) else
            'os_error' if isinstance(exc, OSError) else
            'runtime_error' if isinstance(exc, RuntimeError) else 'internal_error')
    number = getattr(exc, 'errno', None)
    return code, number if type(number) is int and 0 <= number <= 4095 else None


def bounded_address(value):
    if (type(value) is not tuple or not 2 <= len(value) <= 4
            or type(value[0]) is not str or len(value[0]) > 64
            or type(value[1]) is not int or not 0 <= value[1] <= 65535):
        return None
    try:
        return str(ipaddress.ip_address(value[0])), value[1]
    except ValueError:
        return None


async def close_writer(writer, connection_id, side):
    if writer is None:
        return 'absent'
    try:
        writer.close()
        await asyncio.wait_for(writer.wait_closed(), CLOSE_TIMEOUT_SECONDS)
        return 'closed'
    except asyncio.CancelledError:
        writer.transport.abort()
        raise
    except (OSError, RuntimeError) as exc:
        writer.transport.abort()
        code, number = safe_error(exc)
        LOGGER.warning('connection_cleanup id=%s side=%s code=%s errno=%s action=abort',
                       connection_id, side, code, number)
        return 'aborted'


async def handle_client(
    client_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter
) -> None:
    backend_writer: asyncio.StreamWriter | None = None
    connection_id = uuid.uuid4().hex
    started = time.monotonic()
    route, phase, outcome = 'unselected', 'probe', 'completed'
    directions = {name: {'phase': 'unstarted', 'read_bytes': 0, 'queued_bytes': 0,
                          'drained_bytes': 0, 'last_progress': started}
                  for name in ('client_to_backend', 'backend_to_client')}
    tasks = []
    peer = bounded_address(client_writer.get_extra_info('peername'))
    backend_sockname = None
    try:
        first_byte = await asyncio.wait_for(
            client_reader.readexactly(1), timeout=PROBE_TIMEOUT_SECONDS
        )
        backend_host, backend_port = backend_for(first_byte)
        route = 'tls' if (backend_host, backend_port) == TLS_BACKEND else 'http'
        phase = 'connect'
        backend_reader, backend_writer = await asyncio.wait_for(
            asyncio.open_connection(backend_host, backend_port), CONNECT_TIMEOUT_SECONDS)
        backend_sockname = bounded_address(backend_writer.get_extra_info('sockname'))
        phase = 'first_byte_drain'
        directions['client_to_backend']['read_bytes'] = 1
        backend_writer.write(first_byte)
        directions['client_to_backend']['queued_bytes'] = 1
        await asyncio.wait_for(backend_writer.drain(), DRAIN_TIMEOUT_SECONDS)
        directions['client_to_backend']['drained_bytes'] = 1
        phase = 'relay'
        tasks = [asyncio.create_task(relay(client_reader, backend_writer, directions['client_to_backend'])),
                 asyncio.create_task(relay(backend_reader, client_writer, directions['backend_to_client']))]
        done, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        await asyncio.gather(*done)
        # A peer may half-close its request before the response completes. Bound
        # only lack of progress in the remaining direction, not total transfer age.
        phase = 'half_close_idle'
        half_closed_at = time.monotonic()
        while pending:
            latest = max(half_closed_at, *(directions[name]['last_progress']
                         for name, task in zip(directions, tasks) if task in pending))
            remaining = HALF_CLOSE_IDLE_SECONDS - (time.monotonic() - latest)
            if remaining <= 0:
                raise TimeoutError()
            done, pending = await asyncio.wait(pending, timeout=remaining,
                                               return_when=asyncio.FIRST_COMPLETED)
            await asyncio.gather(*done)
    except asyncio.IncompleteReadError:
        outcome = 'incomplete_probe'
    except asyncio.CancelledError:
        outcome = 'cancelled'
        raise
    except Exception as exc:
        outcome = 'failed'
        code, number = safe_error(exc)
        LOGGER.warning('connection_failed id=%s peer=%s backend_sockname=%s route=%s phase=%s code=%s errno=%s',
                       connection_id, peer, backend_sockname, route, phase, code, number)
    finally:
        for task in tasks:
            if not task.done():
                task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        closed = await asyncio.gather(close_writer(backend_writer, connection_id, 'backend'),
                                      close_writer(client_writer, connection_id, 'client'))
        if 'aborted' in closed and outcome == 'completed':
            outcome = 'relay_completed_cleanup_failed'
        LOGGER.info('connection_end id=%s peer=%s backend_sockname=%s route=%s outcome=%s elapsed=%.3f '
                    'close=%s '
                    'client_to_backend=%s backend_to_client=%s '
                    'byte_scope=opaque_transport_not_artifact_or_peer_ack',
                    connection_id, peer, backend_sockname, route, outcome, time.monotonic() - started, closed,
                    directions['client_to_backend'], directions['backend_to_client'])


async def serve() -> None:
    server = await asyncio.start_server(handle_client, LISTEN_HOST, LISTEN_PORT)
    sockets = ",".join(str(sock.getsockname()) for sock in server.sockets or [])
    LOGGER.info(
        "listening=%s http_backend=%s:%s tls_backend=%s:%s",
        sockets,
        *HTTP_BACKEND,
        *TLS_BACKEND,
    )
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    try:
        asyncio.run(serve())
    except KeyboardInterrupt:
        pass
