#!/opt/quant-fabric/06_services/cloud-hub-api/venv/bin/python
"""Route plaintext bootstrap and TLS worker traffic on one public port."""

from __future__ import annotations

import asyncio
import logging
import os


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


logging.basicConfig(
    level=os.environ.get("QF_WORKER_MUX_LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(message)s",
)
LOGGER = logging.getLogger("worker-transport-mux")


def backend_for(first_byte: bytes) -> tuple[str, int]:
    return TLS_BACKEND if first_byte[:1] in {b"\x16", b"\x80"} else HTTP_BACKEND


async def relay(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(BUFFER_BYTES):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, asyncio.CancelledError):
        pass
    except OSError as exc:
        LOGGER.warning("relay_failed type=%s errno=%s", type(exc).__name__, exc.errno)
    finally:
        try:
            writer.write_eof()
        except (AttributeError, OSError, RuntimeError):
            pass


async def handle_client(
    client_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter
) -> None:
    backend_writer: asyncio.StreamWriter | None = None
    try:
        first_byte = await asyncio.wait_for(
            client_reader.readexactly(1), timeout=PROBE_TIMEOUT_SECONDS
        )
        backend_host, backend_port = backend_for(first_byte)
        backend_reader, backend_writer = await asyncio.open_connection(
            backend_host, backend_port
        )
        backend_writer.write(first_byte)
        await backend_writer.drain()
        upstream = asyncio.create_task(relay(client_reader, backend_writer))
        try:
            await relay(backend_reader, client_writer)
        finally:
            # Backend EOF is final; do not retain clients that never send FIN.
            upstream.cancel()
            await asyncio.gather(upstream, return_exceptions=True)
    except asyncio.IncompleteReadError:
        pass
    except Exception as exc:
        peer = client_writer.get_extra_info("peername")
        LOGGER.warning("connection_failed peer=%s error=%s", peer, exc)
    finally:
        if backend_writer is not None:
            backend_writer.close()
            try:
                await backend_writer.wait_closed()
            except (ConnectionError, RuntimeError):
                pass
            except OSError as exc:
                LOGGER.warning("close_failed endpoint=backend type=%s errno=%s",
                               type(exc).__name__, exc.errno)
        client_writer.close()
        try:
            await client_writer.wait_closed()
        except (ConnectionError, RuntimeError):
            pass
        except OSError as exc:
            LOGGER.warning("close_failed endpoint=client type=%s errno=%s",
                           type(exc).__name__, exc.errno)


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
