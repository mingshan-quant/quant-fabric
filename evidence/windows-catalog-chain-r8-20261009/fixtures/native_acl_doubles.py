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
        self.native.advapi = object()
        self.native._sid = self.sid
        self.native.acl = lambda handle, **kwargs: NATIVE_CLASS.acl(self.native, handle, **kwargs)
        self.native._cryptsvc_account = lambda pointer: NATIVE_CLASS._cryptsvc_account(self.native, pointer)
        self.lookup_ok, self.lookup_name, self.lookup_domain = True, 'CryptSvc', 'NT SERVICE'
        self.lookup_count = 0
        self.lookup_override = None
        self.extra_rows = []
        self.api['LookupAccountSidW'] = self.lookup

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
        if condition == 'cryptsvc': rows = [(0, 0, 2032127, g.CRYPTSVC_SID)] + self.extra_rows
        if condition == 'cryptsvc_owner': owner_sid = g.CRYPTSVC_SID; rows = [(0, 0, 2032127, g.CRYPTSVC_SID)]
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

    def lookup(self, system, pointer, name, n, domain, d, use):
        assert system is None and self.sid_values[pointer] == g.CRYPTSVC_SID
        self.lookup_count += 1
        if self.lookup_override is not None:
            return self.lookup_override(system, pointer, name, n, domain, d, use)
        if not self.lookup_ok: return 0
        name.value = self.lookup_name; domain.value = self.lookup_domain
        C.cast(n, C.POINTER(g.U32)).contents.value = len(self.lookup_name)
        C.cast(d, C.POINTER(g.U32)).contents.value = len(self.lookup_domain)
        C.cast(use, C.POINTER(g.U32)).contents.value = 5
        return 1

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
