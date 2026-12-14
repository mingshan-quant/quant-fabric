"""The funded process's log redaction (live_credentials_v1.protect_logging).

freqtrade_bootstrap calls protect_logging right after reading the live key and
secret, before the engine loads, and nothing else keeps them out of the engine's
log. No test called it before. Synthetic values only; every global it replaces
is restored.
"""
import io
import logging
import sys
import unittest

from executor.live_credentials_v1 import protect_logging

KEY, SECRET = 'SYNTHETICKEY0123', 'SYNTHETICSECRET4567'


class Redaction(unittest.TestCase):
    def setUp(self):
        factory, formatter, hook = (logging.getLogRecordFactory(), logging.Formatter.formatException,
                                    sys.excepthook)
        def restore():
            logging.setLogRecordFactory(factory)
            logging.Formatter.formatException = formatter
            sys.excepthook = hook
        self.addCleanup(restore)
        protect_logging({'key': KEY, 'secret': SECRET})
        self.stream = io.StringIO()
        handler = logging.StreamHandler(self.stream)
        handler.setFormatter(logging.Formatter('%(levelname)s %(message)s'))
        self.log = logging.getLogger('qf.test.redaction')
        self.log.propagate = False
        self.log.setLevel(logging.DEBUG)
        self.log.addHandler(handler)
        self.addCleanup(self.log.removeHandler, handler)

    def written(self):
        return self.stream.getvalue()

    def assertClean(self, text):
        self.assertNotIn(KEY, text)
        self.assertNotIn(SECRET, text)

    def test_message_and_format_arguments(self):
        self.log.info('using key %s and secret %s', KEY, SECRET)
        self.log.warning('header=' + KEY)
        out = self.written()
        self.assertClean(out)
        self.assertEqual(out.count('[REDACTED]'), 3)

    def test_args_are_folded_into_the_cleaned_message(self):
        record = logging.getLogRecordFactory()('n', logging.INFO, 'p', 1, 'k=%s', (KEY,), None)
        self.assertEqual((record.msg, record.args), ('k=[REDACTED]', ()))

    def test_exception_text_and_traceback(self):
        try:
            raise ValueError('rejected secret ' + SECRET)
        except ValueError:
            self.log.exception('order failed for %s', KEY)
        out = self.written()
        self.assertClean(out)
        self.assertIn('ValueError: rejected secret [REDACTED]', out)
        self.assertNotIn('Traceback', out)  # frames could hold locals' reprs

    def test_signed_request_urls(self):
        self.log.debug('GET https://fapi.example/fapi/v1/order?symbol=X&timestamp=1&signature=abcdef01 400')
        self.log.debug('GET https://api.example/sapi/v1/x?apiKey=zz&recvWindow=5000 done')
        out = self.written()
        self.assertNotIn('signature=abcdef01', out)
        self.assertNotIn('apiKey=zz', out)
        self.assertEqual(out.count('[SIGNED_REQUEST_REDACTED]'), 2)

    def test_uncaught_exception_hook(self):
        stderr = io.StringIO()
        original, sys.stderr = sys.stderr, stderr
        try:
            sys.excepthook(RuntimeError, RuntimeError('boom ' + KEY), None)
        finally:
            sys.stderr = original
        self.assertEqual(stderr.getvalue(), 'RuntimeError: boom [REDACTED]\n')

    def test_formatter_format_exception_is_cleaned(self):
        try:
            raise KeyError(SECRET)
        except KeyError:
            info = sys.exc_info()
        self.assertClean(logging.Formatter().formatException(info))


if __name__ == '__main__':
    unittest.main()
