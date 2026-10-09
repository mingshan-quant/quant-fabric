"""Real Native.acl parser with synthetic native API buffers; no Windows DLL."""
import ctypes as C
import struct
import catalog_helpers_r3 as original

g = original.g
NATIVE_CLASS = g.Native


class ACLHarness(original.Harness):
    def __init__(self):
        super().__init__()
        self.native.signature_evidence = None
        self.fail_path = original.CAT
        self.fail_recheck = False
        self.failure = None
        self.acl_reads, self.acl_handles, self.freed = {}, [], []
        self.buffers, self.sid_values = [], {}
        self.native.security = self.security
        self.native.ace = self.get_ace
        self.native.free = self.free
        self.native._sid = self.sid
        self.native.acl = lambda handle: NATIVE_CLASS.acl(self.native, handle)

    def security(self, handle, kind, flags, owner, group, dacl, sacl, descriptor):
        assert (kind, flags, group, sacl) == (1, 5, None, None)
        self.acl_handles.append(handle)
        self.acl_reads[handle] = self.acl_reads.get(handle, 0) + 1
        path = self.handles[handle][0]
        fail = path.casefold() == self.fail_path.casefold() and (not self.fail_recheck or self.acl_reads[handle] > 1)
        condition = self.failure if fail else None
        if condition == 'security': return 5
        rows = [(0, 0, 0x10000000, 'S-1-5-18')]
        owner_sid = 'S-1-5-18'
        if condition == 'policy': rows = [(0, 0x10, 2, 'S-1-1-0')]
        if condition == 'owner': owner_sid = 'S-1-1-0'
        if condition == 'kind': rows = [(2, 0, 2, 'S-1-1-0')]
        if condition == 'length': rows = [(0, 0, 2, 'S-1-1-0')]
        if condition == 'inherit_only': rows = [(0, 8, 2, 'S-1-1-0')]
        if condition == 'deny': rows = [(1, 0, 2, 'S-1-1-0')]
        if condition == 'readonly': rows = [(0, 0, 0x00020000, 'S-1-1-0')]
        if condition == 'max_count': rows *= 128
        count = 129 if condition == 'count' else len(rows)
        header = C.create_string_buffer(struct.pack('<BBHHH', 2, 0, 8+24*count, count, 0))
        self.buffers.append(header)
        C.cast(owner, C.POINTER(g.PTR)).contents.value = 12345
        self.sid_values[12345] = owner_sid
        C.cast(dacl, C.POINTER(g.PTR)).contents.value = None if condition == 'null_dacl' else C.addressof(header)
        C.cast(descriptor, C.POINTER(g.PTR)).contents.value = 99999
        self.ace_buffers = []
        for kind, flags, mask, sid in rows:
            raw = struct.pack('<BBHI', kind, flags, 8 if condition == 'length' else 24, mask)+b'\0'*16
            ace = C.create_string_buffer(raw); self.buffers.append(ace); self.ace_buffers.append(ace)
            self.sid_values[C.addressof(ace)+8] = sid
        self.condition = condition
        return 0

    def get_ace(self, acl, index, result):
        if self.condition == 'get_ace': return 0
        C.cast(result, C.POINTER(g.PTR)).contents.value = C.addressof(self.ace_buffers[index])
        return 1

    def sid(self, pointer):
        if self.condition == 'sid' and isinstance(pointer, int):
            g.need(False, 'sid_unavailable')
        value = pointer.value if isinstance(pointer, g.PTR) else pointer
        return self.sid_values[value]

    def free(self, pointer):
        self.freed.append(pointer.value if isinstance(pointer, g.PTR) else pointer)
        return None
