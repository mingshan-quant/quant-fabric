"""Bounded HTTP representation decoding; raw bytes stay authoritative/private.

No codec guessing. Legacy inference is restricted by the recovery caller to
the already independently reviewed original. Brotli uses installed brotlicffi's
native streaming API with fixed output buffers, not its unbounded decompress().
"""
import hashlib
import zlib

RAW_LIMIT = 2097152
DECODED_LIMIT = 2097152
HEADER_NAMES = ('content-encoding', 'content-type', 'content-length')


def need(ok, why):
    if not ok: raise ValueError('decoded_protocol:' + why)


def safe_headers(headers):
    """Keep only encoding/framing metadata, never arbitrary headers/cookies."""
    result = {}
    for name in HEADER_NAMES:
        values = headers.get_list(name) if hasattr(headers, 'get_list') else ([headers[name]] if name in headers else [])
        need(len(values) <= 1, 'duplicate_header')
        if values:
            value = values[0]
            need(type(value) is str and len(value) <= 128 and all(32 <= ord(c) < 127 for c in value), 'header_bound')
            result[name] = value
    return result


def brotli_bytes(raw, maximum, api=None):
    if api is None:
        from brotlicffi._api import ffi, lib
    else:
        ffi, lib = api  # isolated tests may supply a C-ABI double, never a CLI choice
    state = lib.BrotliDecoderCreateInstance(ffi.NULL, ffi.NULL, ffi.NULL)
    need(state != ffi.NULL, 'brotli_create')
    output = bytearray()
    try:
        source = ffi.new('uint8_t[]', raw)
        available = ffi.new('size_t *', len(raw))
        next_in = ffi.new('uint8_t **', source)
        while True:
            capacity = min(65536, maximum + 1 - len(output))
            need(capacity > 0, 'decoded_bound')
            target = ffi.new('uint8_t[]', capacity)
            remaining = ffi.new('size_t *', capacity)
            next_out = ffi.new('uint8_t **', target)
            before = available[0]
            code = lib.BrotliDecoderDecompressStream(state, available, next_in, remaining, next_out, ffi.NULL)
            produced = capacity - remaining[0]
            output.extend(bytes(ffi.buffer(target, produced)))
            need(len(output) <= maximum, 'decoded_bound')
            if code == 1:  # BROTLI_DECODER_RESULT_SUCCESS
                need(available[0] == 0, 'brotli_trailing_bytes')
                return bytes(output)
            need(code == 3 and (produced > 0 or available[0] < before), 'brotli_incomplete_or_invalid')
    finally:
        lib.BrotliDecoderDestroyInstance(state)


def decode(raw, headers, *, br_api=None):
    need(type(raw) is bytes and len(raw) <= RAW_LIMIT, 'raw_bound')
    need(type(headers) is dict and safe_headers(headers) == headers, 'headers')
    encoding = headers.get('content-encoding', 'identity').strip().lower()
    need(encoding in ('identity', 'gzip', 'br'), 'unsupported_encoding')
    if 'content-length' in headers:
        value = headers['content-length']
        need(value.isascii() and value.isdecimal() and len(value) <= 10 and int(value) == len(raw), 'content_length')
    if encoding == 'identity':
        need(len(raw) <= DECODED_LIMIT, 'decoded_bound'); body = raw
    elif encoding == 'br':
        body = brotli_bytes(raw, DECODED_LIMIT, br_api)
    else:
        decoder = zlib.decompressobj(16 + zlib.MAX_WBITS)
        body = decoder.decompress(raw, DECODED_LIMIT + 1)
        need(len(body) <= DECODED_LIMIT and not decoder.unconsumed_tail, 'decoded_bound')
        need(decoder.eof and not decoder.unused_data, 'gzip_incomplete_or_trailing')
    return body, {'encoding': encoding, 'decoded_bytes': len(body),
        'decoded_sha256': hashlib.sha256(body).hexdigest(), 'frame_complete': True}
