"""Two small native supervisor helpers with no prior test: _request_replaced, which reads the directory watch's
event buffer and only reports a rename onto the entry mailbox, and _public_ip, which accepts only an exact,
global, non-multicast address. Pure functions; no watch, socket or venue."""
import ipaddress
import struct
import unittest

from executor import freqtrade_native_supervisor as N
from producer.contract_v1 import ContractError

MOVED_TO, CREATE, ISDIR = 0x80, 0x100, 0x40000000
NAME = b'account_request.json'
# struct inotify_event: int wd; uint32_t mask, cookie, len; then the name. Packed here on its own, so the
# fixtures do not depend on the header definition of the code under test.
HEADER = struct.Struct('=iIII')


def event(mask, name=b'', size=None, wd=1, cookie=7):
    if size is None:
        size = 0 if not name else (len(name) // 16 + 1) * 16
    return HEADER.pack(wd, mask, cookie, size) + name.ljust(size, b'\0')[:size]


class RequestReplaced(unittest.TestCase):
    def test_the_event_layout_is_the_kernel_one(self):
        self.assertEqual(N._INOTIFY_EVENT.size, 16)
        self.assertEqual(HEADER.size, 16)
        self.assertEqual(N._INOTIFY_EVENT.pack(-1, MOVED_TO, 7, 32), HEADER.pack(-1, MOVED_TO, 7, 32))
        self.assertEqual((N._IN_MOVED_TO, N._ENTRY_REQUEST), (MOVED_TO, NAME.decode()))

    def test_only_a_rename_onto_the_mailbox_counts(self):
        self.assertTrue(N._request_replaced(event(MOVED_TO, NAME)))
        self.assertTrue(N._request_replaced(event(MOVED_TO | ISDIR, NAME)))
        for mask in (CREATE, 0x40, 0x2, 0x8):
            with self.subTest(mask=mask):
                self.assertFalse(N._request_replaced(event(mask, NAME)))
        for name in (b'account_request.json.tmp', b'account_request.jso', b'Account_request.json',
                     b'x' + NAME, b'entry_attempts.sqlite3'):
            with self.subTest(name=name):
                self.assertFalse(N._request_replaced(event(MOVED_TO, name)))

    def test_the_name_ends_at_its_first_nul(self):
        self.assertTrue(N._request_replaced(event(MOVED_TO, NAME + b'\0junk', size=32)))
        self.assertTrue(N._request_replaced(event(MOVED_TO, NAME, size=len(NAME))))
        self.assertFalse(N._request_replaced(event(MOVED_TO, b'\0' + NAME, size=32)))
        self.assertTrue(N._request_replaced(event(MOVED_TO, NAME, size=len(NAME)) + event(CREATE, b'other')))
        self.assertFalse(N._request_replaced(event(MOVED_TO, NAME[:-5], size=len(NAME) - 5) + b'.json'))

    def test_every_event_in_the_buffer_is_read_in_order(self):
        buffer = event(CREATE, b'other') + event(MOVED_TO, b'') + event(MOVED_TO, b'other.json') + event(MOVED_TO, NAME)
        self.assertTrue(N._request_replaced(buffer))
        self.assertFalse(N._request_replaced(buffer[:-len(event(MOVED_TO, NAME))]))

    def test_a_name_field_is_skipped_not_read_as_a_header(self):
        hidden = event(MOVED_TO, NAME)
        self.assertEqual(len(hidden), 48)
        self.assertFalse(N._request_replaced(event(CREATE, hidden, size=48)))
        self.assertTrue(N._request_replaced(event(CREATE, hidden, size=48) + hidden))

    def test_a_short_or_empty_buffer_is_no_wake(self):
        whole = event(MOVED_TO, NAME)
        self.assertFalse(N._request_replaced(b''))
        for cut in range(1, 16):
            with self.subTest(cut=cut):
                self.assertFalse(N._request_replaced(whole[:cut]))
        self.assertFalse(N._request_replaced(event(CREATE, b'other') + whole[:15]))
        for cut in (17, 20, 31):
            with self.subTest(name_cut=cut):
                self.assertFalse(N._request_replaced(event(CREATE, b'other')[:cut]))
                self.assertFalse(N._request_replaced(event(MOVED_TO, NAME)[:cut]))


class PublicIp(unittest.TestCase):
    def test_an_exact_global_unicast_address_is_returned(self):
        for value in ('8.8.8.8', '1.1.1.1', '2606:4700:4700::1111'):
            with self.subTest(value=value):
                address = N._public_ip(value)
                self.assertEqual(address, ipaddress.ip_address(value))
                self.assertEqual(str(address), value)
        self.assertEqual(N._public_ip('8.8.8.8').version, 4)
        self.assertEqual(N._public_ip('2606:4700:4700::1111').version, 6)

    def test_any_non_global_address_is_refused(self):
        for value in ('10.0.0.1', '172.16.0.1', '192.168.1.1', '127.0.0.1', '169.254.1.1', '100.64.0.1',
                      '192.0.2.1', '0.0.0.0', '255.255.255.255', '::1', 'fe80::1', 'fc00::1', '2001:db8::1'):
            with self.subTest(value=value):
                with self.assertRaises(ContractError) as caught:
                    N._public_ip(value)
                self.assertEqual(str(caught.exception), 'native_public_exact_ip_required')

    def test_a_global_multicast_address_is_refused(self):
        for value in ('224.0.1.1', 'ff0e::1'):
            with self.subTest(value=value):
                self.assertTrue(ipaddress.ip_address(value).is_global)
                with self.assertRaises(ContractError) as caught:
                    N._public_ip(value)
                self.assertEqual(str(caught.exception), 'native_public_exact_ip_required')

    def test_a_non_canonical_spelling_is_refused(self):
        for value in ('2606:4700:4700:0:0:0:0:1111', '2606:4700:4700:0::1111', '2A00:1450::1'):
            with self.subTest(value=value):
                with self.assertRaises(ContractError) as caught:
                    N._public_ip(value)
                self.assertEqual(str(caught.exception), 'native_public_exact_ip_required')

    def test_text_that_is_no_address_is_not_accepted(self):
        for value in ('008.8.8.8', ' 8.8.8.8', '8.8.8.8 ', 'example.com', ''):
            with self.subTest(value=value):
                with self.assertRaises(ValueError) as caught:
                    N._public_ip(value)
                self.assertIs(type(caught.exception), ValueError)
                self.assertNotIsInstance(caught.exception, ContractError)


if __name__ == '__main__':
    unittest.main()
