"""Offline evaluation of received fixed BPF. Never installs a filter or launches SDK.

This is a feasibility diagnostic, not an alternative sandbox or qualification.
The external original is referenced, not exported again.
"""
import hashlib
import json
from pathlib import Path
import struct
import sys

SOURCE_SHA = '29bd25e340bea6ed56f86be2f2add318416f98f68e7fd64dafef3f33a5c933f8'
FILTER_SHA = '2d54aeca439d5e534b9de08adead5270e7c26cc7f6ed12fb54737def82c14734'
ALLOW, DENY, KILL = 0x7fff0000, 0x5000d, 0x80000000


def evaluate(ops, syscall, args=(), arch=0xc000003e):
    """Interpret only the instructions present in this fixed source.

    seccomp_data: int nr, u32 arch, u64 instruction_pointer, u64 args[6].
    Unsupported instructions and out-of-bounds evaluation fail explicitly.
    """
    if len(args) > 6:
        raise ValueError('too_many_arguments')
    data = struct.pack('<iIQ6Q', syscall, arch, 0, *(tuple(args) + (0,) * (6-len(args))))
    pc, acc = 0, 0
    for _ in range(len(ops) + 1):
        if not 0 <= pc < len(ops):
            raise ValueError('instruction_outside_fixed_program')
        code, jt, jf, k = ops[pc]
        if code == 0x20:
            if k + 4 > len(data):
                raise ValueError('load_outside_seccomp_data')
            acc = struct.unpack_from('<I', data, k)[0]
        elif code == 0x54:
            acc &= k
        elif code == 0x15:
            pc += jt if acc == k else jf
        elif code == 0x35:
            pc += jt if acc >= k else jf
        elif code == 0x06:
            return k
        else:
            raise ValueError('unsupported_fixed_instruction')
        pc += 1
    raise ValueError('program_did_not_return')


def probe(path):
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA:
        raise ValueError('original_source_drift')
    doc = json.loads(raw)
    ops = doc['instructions']
    encoded = b''.join(struct.pack('<HBBI', *op) for op in ops)
    if len(ops) != 147 or hashlib.sha256(encoded).hexdigest() != FILTER_SHA:
        raise ValueError('fixed_filter_drift')
    # Explicit Linux x86_64 ABI arguments. No real syscalls are performed.
    cases = [
        ('read_only_open', 257, (0, 0, 0), ALLOW),
        ('temporary_output_create', 257, (0, 0, 64|1), DENY),
        ('output_fd3_write', 1, (3,), DENY),
        ('stdout_write', 1, (1,), ALLOW),
        ('thread_clone', 56, (), DENY),
        ('clone3', 435, (), DENY),
        ('execve', 59, (), DENY),
        ('socket_ipv4', 41, (2, 1, 0), ALLOW),
        ('socket_unix', 41, (1, 1, 0), ALLOW),
        ('connect', 42, (), DENY),
        ('shared_mmap', 9, (0, 4096, 1, 1), DENY),
        ('private_mmap', 9, (0, 4096, 1, 2), ALLOW),
    ]
    observed = []
    for name, nr, args, expected in cases:
        actual = evaluate(ops, nr, args)
        if actual != expected:
            raise AssertionError(name)
        observed.append({'case': name, 'syscall_number': nr, 'args': list(args),
                         'observed_action': hex(actual), 'expected_match': True})
    assert evaluate(ops, 1, (1,), arch=0x40000003) == KILL
    assert evaluate(ops, 0x40000001, (1,)) == KILL
    return {'schema': 'quant-fabric/isolation-feasibility/1',
            'source_sha256': SOURCE_SHA, 'filter_sha256': FILTER_SHA,
            'instruction_count': 147, 'cases': observed, 'abi_negative_cases': 2,
            'assessment': 'NOT_A_DROP_IN_SDK_OR_ALL_SOCKET_DENY_PROFILE',
            'actual_host_syscalls_executed': False, 'sdk_started': False,
            'provider_calls': 0, 'qualification': 'NOT_RUN',
            'landlock_requirement': 'UNKNOWN_PENDING_ORIGINAL_LAUNCHER'}


if __name__ == '__main__':
    print(json.dumps(probe(sys.argv[1]), sort_keys=True, indent=2))
