"""Actual loopback TCP recovery on synthetic bytes; no production endpoint."""
import asyncio
import hashlib
import importlib.util
import json
from pathlib import Path
import time

BASE = Path(__file__).resolve().parent

def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    return module

async def exercise(module, scope, silent=False):
    content = bytes(range(256)) * 1051
    handlers = set()
    async def backend(reader, writer):
        try:
            await reader.read()
            if not silent:
                writer.write(content); await writer.drain(); writer.write_eof()
            await asyncio.sleep(0.12 if silent else 0.01)
        finally:
            writer.close(); await writer.wait_closed()
    back = await asyncio.start_server(backend, '127.0.0.1', 0)
    module.HTTP_BACKEND = ('127.0.0.1', back.sockets[0].getsockname()[1])
    module.HALF_CLOSE_IDLE_SECONDS = 0.04
    module.CLOSE_TIMEOUT_SECONDS = 0.04
    async def tracked(reader, writer):
        task = asyncio.current_task(); handlers.add(task)
        try: await module.handle_client(reader, writer)
        finally: handlers.discard(task)
    front = await asyncio.start_server(tracked, '127.0.0.1', 0)
    start = time.monotonic()
    try:
        reader, writer = await asyncio.open_connection('127.0.0.1', front.sockets[0].getsockname()[1])
        writer.write(b'GET /synthetic-fixture\r\n'); await writer.drain(); writer.write_eof()
        got = await asyncio.wait_for(reader.read(), 2)
        if not silent: assert got == content
        else: assert got == b''
        writer.close(); await writer.wait_closed()
        await asyncio.sleep(0.16)
        assert not handlers, 'leaked connection handler'
        return {'scope': scope, 'pass': True, 'bytes': len(got),
                'sha256': hashlib.sha256(got).hexdigest(),
                'elapsed_seconds': round(time.monotonic()-start, 6), 'handler_count_after': len(handlers)}
    finally:
        front.close(); back.close()
        await front.wait_closed(); await back.wait_closed()
        for task in handlers: task.cancel()
        await asyncio.gather(*handlers, return_exceptions=True)

async def main():
    old = load(BASE/'preimage/06_services/cloud-hub-api/worker_transport_mux.py', 'old_mux')
    new = load(BASE/'candidate/06_services/cloud-hub-api/worker_transport_mux.py', 'new_mux')
    results = [await exercise(old, 'PREIMAGE_HALF_CLOSE_FULL_BODY'),
               await exercise(new, 'CANDIDATE_HALF_CLOSE_FULL_BODY'),
               await exercise(new, 'CANDIDATE_HALF_CLOSE_IDLE_RECOVERY', silent=True),
               await exercise(old, 'RESTORED_PREIMAGE_HALF_CLOSE_FULL_BODY')]
    print(json.dumps({'pass': True, 'results': results, 'loopback_only': True,
                      'production_requests': 0, 'tls_or_worker_proof': False}))

if __name__ == '__main__': asyncio.run(main())
